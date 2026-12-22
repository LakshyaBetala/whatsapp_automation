"""Start free: a shop signs itself up and gets its setup code, with nobody from ASVA in the middle.

GET  /start         shop and name
POST /start/new     keeps them for 30 minutes and gives this browser a one-time word
GET  /start/verify  one button: send the word to ASVA from the shop's WhatsApp (services/signups.py makes the shop)
GET  /start/ready   the setup code (in this browser's cookie, never in a link) and what to install

The same code works in the ASVA installer and the Tally Voice installer. What still works after the trial is decided
in mobile._voice_plan and plans.feature.
"""
from __future__ import annotations

import logging
from html import escape
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, Cookie, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.config import settings
from app.routers import admin
from app.routers.skin import FONT, TEAM_SKIN, THEME_JS
from app.services import pairing, signups, upi

log = logging.getLogger(__name__)
router = APIRouter()

ASVA_WA = "919344110272"        # ASVA's own number, the one bot.handle(channel="bot") answers
HELP = f"https://wa.me/{ASVA_WA}?text=" + quote("I need help starting ASVA")

_CSS = """
 .hero{font-size:1.75rem;line-height:1.15;letter-spacing:-.03em;font-weight:750;margin:4px 0 8px}.wrap p{line-height:1.5}
 .wrap form label{display:block;margin:16px 0 6px}.wrap form input{width:100%;box-sizing:border-box;font-size:1.08rem;padding:0 14px}
 .go{display:block;width:100%;box-sizing:border-box;text-align:center;text-decoration:none;margin:20px 0 0;background:var(--gold)!important;
  color:var(--gold-ink)!important;border-radius:15px;font-weight:650;font-size:1.06rem;padding:15px;border:0;cursor:pointer}
 .go.q{background:var(--fill)!important;color:var(--ink)!important;margin-top:10px}
 .go:focus-visible,input:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
 .code{font-size:clamp(2rem,11vw,3rem);font-weight:750;letter-spacing:.06em;text-align:center;margin:14px 0 6px;font-variant-numeric:tabular-nums;user-select:all}
 .wrap h2{font-size:1.16rem;letter-spacing:-.02em;margin:28px 0 10px}.wrap h3{font-size:1.08rem;margin:0 0 4px}
 .wrap ul{margin:8px 0 0;padding-left:20px;line-height:1.6}.bad{background:var(--late-bg);color:var(--late);border-radius:14px;padding:13px 15px;margin:0 0 14px}
 .sub a{color:var(--accent)}.wrap .card+.card{margin-top:12px}
 .qr{display:block;width:190px;height:190px;margin:16px auto 0;border-radius:14px;background:#fff}.phone{display:none}
 @media(pointer:coarse){.pc{display:none}.phone{display:block}}
 .trap{position:absolute;left:-9999px}
"""


def _page(title: str, small: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{title} - ASVA</title>{FONT}{THEME_JS}{admin._FAVICON}'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        f'<style>{admin._CSS}{TEAM_SKIN}{_CSS}</style><header><div><b>{title}</b><small>{small}</small></div>'
        f'<img src="/logo.png" alt=""></header><div class="wrap">{body}</div></html>',
        status_code=status, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


def after_trial() -> str:
    """What a shop keeps for nothing when the trial ends, in the words every page uses."""
    return ("<ul><li>Ask by voice for any party, bill, ledger, balance or stock</li>"
            "<li>See your parties and dues on your phone</li></ul>"
            "<p class=\"sub\">Making bills by voice, bills and reminders to customers, and salesmen need a plan.</p>")


def _form(problem: str = "", f: dict | None = None, status: int = 200) -> HTMLResponse:
    f = f or {}
    v = lambda k: escape(f.get(k, ""), quote=True)
    return _page("Start free", "For shops on TallyPrime", (
        f'<div class="card"><div class="hero">{settings.trial_days} days free, everything included</div>'
        '<p class="sub">Two lines here, one WhatsApp message from your phone, and you have your setup code. No card.</p>'
        '<form method="post" action="/start/new">'
        + (f'<p class="bad" role="alert">{problem}</p>' if problem else "") +
        f'<label for="b">Shop name</label><input id="b" name="business_name" maxlength="80" required autocomplete="organization" value="{v("business_name")}">'
        f'<label for="o">Your name</label><input id="o" name="owner_name" maxlength="60" required autocomplete="name" value="{v("owner_name")}">'
        '<div class="trap" aria-hidden="true"><input name="website" tabindex="-1" autocomplete="off"></div>'
        '<button class="go">Next</button></form>'
        '<p class="sub">By starting you agree to the <a href="https://tryasva.com/terms">terms</a> and the '
        '<a href="https://tryasva.com/privacy">privacy policy</a>, which say what is kept when you use voice.</p></div>'
        f'<h2>After the {settings.trial_days} days</h2><div class="card"><b>You keep these free</b>{after_trial()}</div>'), status)


def _cookie(resp, name: str, value: str, age: int):
    resp.set_cookie(name, value, max_age=age, path="/start", httponly=True, samesite="lax", secure=settings.is_production)
    return resp


@router.get("/start", response_class=HTMLResponse)
def start_free(ref: str = ""):
    """?ref=<shop id>: came from that shop's reminder (pay page). Kept 30 days in a cookie for /start/new."""
    resp = _form()
    return _cookie(resp, "asva_ref", ref[:36], 30 * 86400) if signups._UUID.match(ref or "") else resp


@router.post("/start/new")
async def start_new(request: Request, asva_ref: str = Cookie("")):
    try:
        raw = parse_qs((await request.body())[:4000].decode("utf-8", "replace"), max_num_fields=10)
    except ValueError:
        raw = {}
    f = {k: " ".join(v[0].split()) for k, v in raw.items()}
    f["business_name"], f["owner_name"] = f.get("business_name", "")[:80], f.get("owner_name", "")[:60]
    if f.get("website"):                                  # a field people never see; only robots fill it
        return _form()
    if len(f["business_name"]) < 2 or len(f["owner_name"]) < 2:
        return _form("Write your shop's name and your name.", f, 400)
    try:
        key = signups.begin(f["business_name"], f["owner_name"], asva_ref)
    except RuntimeError:
        return _form(f'We have many new shops right now. <a href="{HELP}">Message us</a> and we will start yours.', f, 503)
    return _cookie(RedirectResponse("/start/verify", status_code=303), "asva_start", key, signups.WAIT_S)


@router.get("/start/verify", response_class=HTMLResponse)
def start_verify(asva_start: str = Cookie("")):
    w = signups.get(asva_start)
    if not w:
        return RedirectResponse("/start", status_code=303)
    if w["code"]:
        return RedirectResponse("/start/ready", status_code=303)
    say = f"START ASVA {w['word']}"
    link = f"https://wa.me/{ASVA_WA}?text={quote(say)}"
    return _page("Confirm your number", escape(w["shop"]), (
        '<div class="card"><div class="hero">Send us one WhatsApp</div>'
        '<p class="sub">Send it from the number your shop uses. That number gets your evening summary, and it is how we know it is you.</p>'
        f'<div class="pc"><img class="qr" alt="Code that opens WhatsApp with the message written" src="data:image/png;base64,{upi.qr_png_base64(link)}">'
        '<p class="sub" style="text-align:center">Scan with your phone and press send.</p></div>'
        f'<a class="go" href="{link}" target="_blank" rel="noopener"><span class="phone">Open WhatsApp and press send</span><span class="pc">Or use WhatsApp on this computer</span></a>'
        f'<p class="sub" id="s" role="status">Waiting for your message. It says: <b>{say}</b></p></div>'
        f'<p class="sub">WhatsApp did not open? Send <b>{say}</b> to +91 93441 10272.</p>'
        "<script>setInterval(function(){if(document.hidden)return;fetch('/start/state').then(function(r){return r.json()}).then(function(d){"
        "if(d.next)location.href=d.next;if(d.has)document.getElementById('s').textContent="
        "'This number already has ASVA. We sent its setup code to you on WhatsApp.'}).catch(function(){})},2500)</script>"))


@router.get("/start/state")
def start_state(asva_start: str = Cookie("")):
    w = signups.get(asva_start)
    return JSONResponse({"next": "/start" if not w else "/start/ready" if w["code"] else "", "has": bool(w and w["has"])},
                        headers={"Cache-Control": "no-store"})


@router.get("/start/ready", response_class=HTMLResponse)
def start_ready(asva_code: str = Cookie(""), asva_start: str = Cookie("")):
    w = signups.get(asva_start)
    code = pairing.normalize_code((w or {}).get("code") or asva_code)
    if len(code) != 8:
        return RedirectResponse("/start", status_code=303)
    show = pairing.format_code(code)
    cmd = ("powershell -ep bypass -c \"$env:TV_CODE='" + code + "'; irm "
           "https://app.tryasva.com/download/TallyVoice-beta-install.ps1 | iex\"")
    send = "https://wa.me/?text=" + quote(f"ASVA setup code: {show}\nOn the shop computer open tryasva.com/download, install ASVA and type this code.")
    page = _page("Your setup code", "Good for 3 days, one computer", (
        f'<div class="card"><div class="code">{show}</div><p class="sub" style="text-align:center">Keep it private: it opens your shop in ASVA.</p>'
        f'<a class="go q" href="{send}">Send it to myself on WhatsApp</a></div>'
        '<h2>On the shop computer, with Tally open</h2>'
        '<div class="card"><h3>1. Install ASVA</h3><p class="sub">Type the code when it asks, pick your company, and scan WhatsApp. '
        'Quick setup inside ASVA then shows what is left.</p><a class="go" href="/download/latest">Download ASVA for Windows</a></div>'
        '<div class="card"><h3>2. Add voice</h3><p class="sub">On the same computer it links to ASVA by itself. Press Windows and R together, paste, press Enter.</p>'
        f'<button class="go q" onclick="navigator.clipboard.writeText(this.dataset.c);this.textContent=\'Copied. Now Windows + R, paste, Enter\'" data-c="{escape(cmd, quote=True)}">Copy the voice install line</button>'
        '<p class="sub">Only want voice? Do just this step: the code is already in the line. Voice is a beta.</p></div>'
        f'<p class="sub">Stuck? <a href="{HELP}">Message us</a> and we will do it with you.</p>'))
    return _cookie(page, "asva_code", code, signups.CODE_HOURS * 3600)
