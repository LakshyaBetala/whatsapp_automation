"""Start free: a shop signs itself up and gets its setup code, with nobody from ASVA in the middle.

GET  /start        shop, name, mobile
POST /start/new    makes the shop on the free trial, then sends the browser to
GET  /start/ready  the setup code (kept in this browser's cookie, never in a link) and what to install.

The same code works in the ASVA installer and the Tally Voice installer. A mobile that already has a shop
never gets a code here: a code opens that shop's books. No message is sent to the number, which nobody has
checked yet. What still works after the trial is decided in mobile._voice_plan and plans.feature.
"""
from __future__ import annotations

import datetime as _dt
import logging
from html import escape
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, Cookie, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.config import settings
from app.db import require_db
from app.routers import admin, mobile
from app.routers.buy import _mobile
from app.routers.skin import FONT, TEAM_SKIN, THEME_JS
from app.services import license as lic
from app.services import pairing

log = logging.getLogger(__name__)
router = APIRouter()

CODE_HOURS = 72
SIGNUPS_PER_DAY = 40        # a stop for a flood of made-up shops; the per-IP limit is in main._RL_RULES
HELP = "https://wa.me/919344110272?text=" + quote("I need help starting ASVA")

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
    n = mobile.VOICE_BILLS_A_DAY["free"]
    return ("<ul><li>Ask by voice for any party, bill, ledger, balance or stock</li>"
            f"<li>Make {n} bills a day by voice</li>"
            "<li>See your parties and dues on your phone</li></ul>"
            "<p class=\"sub\">Bills and reminders to customers, salesmen and the rest of voice need a plan.</p>")


def _form(problem: str = "", f: dict | None = None, status: int = 200) -> HTMLResponse:
    f = f or {}
    v = lambda k: escape(f.get(k, ""), quote=True)
    return _page("Start free", "For shops on TallyPrime", (
        f'<div class="card"><div class="hero">{settings.trial_days} days free, everything included</div>'
        '<p class="sub">Tell us your shop and you get a setup code here, right away. No card, nothing to pay now.</p>'
        '<form method="post" action="/start/new">'
        + (f'<p class="bad" role="alert">{problem}</p>' if problem else "") +
        f'<label for="b">Shop name</label><input id="b" name="business_name" maxlength="80" required autocomplete="organization" value="{v("business_name")}">'
        f'<label for="o">Your name</label><input id="o" name="owner_name" maxlength="60" required autocomplete="name" value="{v("owner_name")}">'
        f'<label for="p">Your WhatsApp number</label><input id="p" name="whatsapp_number" type="tel" inputmode="numeric" maxlength="16" required autocomplete="tel" value="{v("whatsapp_number")}">'
        '<p class="sub">Check it once more: your evening summary goes to this number.</p>'
        '<div class="trap" aria-hidden="true"><input name="website" tabindex="-1" autocomplete="off"></div>'
        '<button class="go">Get my setup code</button></form>'
        '<p class="sub">By starting you agree to the <a href="https://tryasva.com/terms">terms</a> and the '
        '<a href="https://tryasva.com/privacy">privacy policy</a>, which say what is kept when you use voice.</p></div>'
        f'<h2>After the {settings.trial_days} days</h2><div class="card"><b>You keep these free</b>{after_trial()}</div>'), status)


@router.get("/start", response_class=HTMLResponse)
def start_free():
    return _form()


@router.post("/start/new")
async def start_new(request: Request):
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
    phone = _mobile(f.get("whatsapp_number", ""))
    if not phone:
        return _form("Write your 10-digit mobile number.", f, 400)
    db = require_db()
    if (db.table("businesses").select("id").eq("whatsapp_number", phone).limit(1).execute()).data:
        return _form(f'This number already has ASVA. Open ASVA on your Tally computer, or <a href="{HELP}">ask us for a new code</a>.', f, 409)
    day = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=1)).isoformat()
    if len((db.table("businesses").select("id").gte("created_at", day).limit(SIGNUPS_PER_DAY).execute()).data or []) >= SIGNUPS_PER_DAY:
        log.warning("self sign-up: daily limit reached")
        return _form(f'We have many new shops today. <a href="{HELP}">Message us</a> and we will start yours.', f, 503)
    try:
        biz = lic.create_business(db, owner_name=f["owner_name"], whatsapp_number=phone,
                                  business_name=f["business_name"], months=0, reserve_wa=False)
        code = pairing.mint(db, biz["id"], ttl_hours=CODE_HOURS, note="self-signup")["code"]
    except Exception:
        log.exception("self sign-up failed")
        return _form(f'That did not go through. Try once more, or <a href="{HELP}">message us</a>.', f, 503)
    log.info("Self sign-up: business %s", biz["id"])
    resp = RedirectResponse("/start/ready", status_code=303)
    resp.set_cookie("asva_code", code, max_age=CODE_HOURS * 3600, path="/start", httponly=True, samesite="lax",
                    secure=settings.is_production)
    return resp


@router.get("/start/ready", response_class=HTMLResponse)
def start_ready(asva_code: str = Cookie("")):
    code = pairing.normalize_code(asva_code)
    if len(code) != 8:
        return RedirectResponse("/start", status_code=303)
    show = pairing.format_code(code)
    cmd = ("powershell -ep bypass -c \"$env:TV_CODE='" + code + "'; irm "
           "https://app.tryasva.com/download/TallyVoice-beta-install.ps1 | iex\"")
    send = "https://wa.me/?text=" + quote(f"ASVA setup code: {show}\nOn the shop computer open tryasva.com/download, install ASVA and type this code.")
    return _page("Your setup code", "Good for 3 days, one computer", (
        f'<div class="card"><div class="code">{show}</div><p class="sub" style="text-align:center">Keep it private: it opens your shop in ASVA.</p>'
        f'<a class="go q" href="{send}">Send it to myself on WhatsApp</a></div>'
        '<h2>On the shop computer, with Tally open</h2>'
        '<div class="card"><h3>1. Install ASVA</h3><p class="sub">Type the code when it asks, pick your company, and scan WhatsApp. '
        'Quick setup inside ASVA then shows what is left.</p><a class="go" href="/download/latest">Download ASVA for Windows</a></div>'
        '<div class="card"><h3>2. Add voice</h3><p class="sub">On the same computer it links to ASVA by itself. Press Windows and R together, paste, press Enter.</p>'
        f'<button class="go q" onclick="navigator.clipboard.writeText(this.dataset.c);this.textContent=\'Copied. Now Windows + R, paste, Enter\'" data-c="{escape(cmd, quote=True)}">Copy the voice install line</button>'
        '<p class="sub">Only want voice? Do just this step: the code is already in the line. Voice is a beta.</p></div>'
        f'<p class="sub">Stuck? <a href="{HELP}">Message us</a> and we will do it with you.</p>'))
