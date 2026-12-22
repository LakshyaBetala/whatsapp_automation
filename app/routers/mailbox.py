"""The shop's own e-mail for reminders (23 Dec 2026): /admin/mailbox?token= (app=1 from the phone app).

The owner gives their address and an app password once; ASVA checks it by logging in, sends them a test mail, and
keeps the password encrypted (mailer.seal, migration 078). Reminders then go from their address (mailer.box_of)."""
from __future__ import annotations

import asyncio
import json
import time
from html import escape
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.config import settings
from app.db import require_db
from app.routers import admin
from app.routers.plan import _CSS
from app.routers.skin import FONT, TEAM_SKIN, THEME_JS
from app.services import mailer, names

router = APIRouter()
_tries: dict = {}                    # token -> recent check times; shortcut: this process only, one worker today
TRIES_AN_HOUR = 5                    # never a way to guess someone's mail password through ASVA

_FORM_CSS = """
 .box{padding:18px}.box label{display:block;font-weight:620;margin:14px 0 6px}.box label:first-child{margin-top:0}
 .box input{width:100%;box-sizing:border-box;font:inherit;padding:13px 14px;border-radius:12px;border:1px solid var(--line);
  background:var(--card,transparent);color:inherit;min-height:46px}
 .box input:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
 .box button{margin-top:18px;width:100%;font:inherit;font-weight:620;border:0;border-radius:14px;padding:14px 18px;
  min-height:48px;cursor:pointer;background:var(--gold);color:var(--gold-ink)}
 .box button.quiet{background:transparent;color:inherit;border:1px solid var(--line)}
 .box ol{margin:0;padding-left:20px;line-height:1.6}.box p{color:var(--dim);line-height:1.5;margin:10px 0 0}
 .note{padding:14px 18px;border-radius:14px;margin:0 0 14px;line-height:1.5}.note.ok{background:var(--fill)}
 .note.bad{background:var(--fill);border-left:4px solid #c0392b}
"""


def _row(db, bid: str) -> dict:
    try:
        return (db.table("businesses").select("business_name, mailbox_user").eq("id", bid).limit(1)
                .execute().data or [{}])[0]
    except Exception:                                    # before migration 078
        return {}


def _page(token: str, app: int, shop: str, user: str, note: str = "", bad: bool = False) -> HTMLResponse:
    t = escape(token)
    msg = f'<div class="note {"bad" if bad else "ok"}" role="status">{escape(note)}</div>' if note else ""
    if user:
        body = (f'{msg}<div class="card l"><div class="box"><b class="big">Reminders go from {escape(user)}</b>'
                "<p>Your customers see your address, and their replies come to you. Your password is kept locked "
                "and used only to send your reminders.</p>"
                f'<form method="post" action="/admin/mailbox/remove"><input type="hidden" name="token" value="{t}">'
                f'<input type="hidden" name="app" value="{app}"><button class="quiet">Stop using this e-mail</button>'
                "</form></div></div>")
    else:
        body = (f'{msg}<div class="card l"><div class="box"><b class="big">Send reminders from your own e-mail</b>'
                "<p>Customers with an e-mail in Tally get their reminder from your address, free. They see your "
                "shop, not ASVA, and their replies come to you.</p></div></div>"
                '<h2>For Gmail</h2><div class="card l"><div class="box"><ol>'
                "<li>Turn on 2-Step Verification in your Google account.</li>"
                '<li>Open <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noopener noreferrer">'
                "myaccount.google.com/apppasswords</a> and make one named ASVA.</li>"
                "<li>Copy the 16 letters it shows and paste them below.</li></ol>"
                "<p>This is not your Gmail password. You can delete it in Google any time, and reminders by e-mail "
                "stop at once.</p></div></div>"
                f'<h2>Connect</h2><div class="card l"><form class="box" method="post" action="/admin/mailbox">'
                f'<input type="hidden" name="token" value="{t}"><input type="hidden" name="app" value="{app}">'
                '<label for="u">Your e-mail</label><input id="u" name="user" type="email" autocomplete="email" required '
                'placeholder="yourshop@gmail.com">'
                '<label for="p">App password</label><input id="p" name="password" type="password" '
                'autocomplete="new-password" required>'
                # Asked only for an address ASVA cannot place (mailer.HOSTS); the server still checks it.
                '<div id="hostrow" hidden><label for="h">Mail server</label>'
                '<input id="h" name="host" placeholder="smtp.yourdomain.com" autocomplete="off"></div>'
                "<button>Check and connect</button>"
                "<p>We log in once to check it and send you a test mail. The password is kept locked (encrypted) "
                "and used only to send your reminders.</p></form></div>"
                f"<script>(function(){{var known={json.dumps(sorted(mailer.HOSTS))},u=document.getElementById('u'),"
                "r=document.getElementById('hostrow');function f(){var d=(u.value.split('@')[1]||'').trim().toLowerCase();"
                "r.hidden=!(d.indexOf('.')>0&&known.indexOf(d)<0);}u.addEventListener('input',f);f();})()</script>")
    back = '<a href="/m" aria-label="Back to ASVA"><svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg></a>' if app else ""
    return HTMLResponse(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><title>Reminders by e-mail - ASVA</title>{FONT}{THEME_JS}'
        f'{admin._FAVICON}<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        f'<style>{admin._CSS}{TEAM_SKIN}{_CSS}{_FORM_CSS}</style><header>{back}<div><b>Reminders by e-mail</b>'
        f'<small>{escape(shop)}</small></div><img src="/logo.png" alt=""></header><div class="wrap">{body}</div></html>',
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.get("/admin/mailbox", response_class=HTMLResponse)
def mailbox_page(token: str, app: int = 0):
    biz = admin._biz_by_token(token)
    row = _row(require_db(), biz["id"])
    return _page(token, app, names.clean_business(biz.get("business_name") or ""), row.get("mailbox_user") or "")


async def _form(request: Request) -> dict:
    raw = (await request.body()).decode("utf-8", "replace")
    return {k: v[0].strip() for k, v in parse_qs(raw, max_num_fields=8).items()}


@router.post("/admin/mailbox", response_class=HTMLResponse)
async def mailbox_connect(request: Request):
    f = await _form(request)
    token, app = f.get("token", ""), 1 if f.get("app") == "1" else 0
    biz = admin._biz_by_token(token)
    shop = names.clean_business(biz.get("business_name") or "")
    user, password = f.get("user", "").lower(), f.get("password", "").replace(" ", "")   # Google shows it in fours
    host = (f.get("host", "") or mailer.host_for(user)).lower()
    if not mailer.valid(user) or not password:
        return _page(token, app, shop, "", "Write your e-mail and the app password.", True)
    if not host or not all(c.isalnum() or c in ".-" for c in host):
        return _page(token, app, shop, "", "Write your mail server, like smtp.yourdomain.com.", True)
    if not settings.mailbox_key:
        return _page(token, app, shop, "", "This is not switched on yet. Please message us on WhatsApp.", True)
    now = time.monotonic()
    recent = [t for t in _tries.get(token, []) if now - t < 3600]
    if len(recent) >= TRIES_AN_HOUR:
        return _page(token, app, shop, "", "Too many tries. Please try again in an hour.", True)
    _tries[token] = recent + [now]
    problem = await asyncio.to_thread(mailer.check_box, user, password, host, 587)
    if problem:
        return _page(token, app, shop, "", problem, True)
    db = require_db()
    try:
        db.table("businesses").update({"mailbox_user": user, "mailbox_pass": mailer.seal(password),
                                       "mailbox_host": host, "mailbox_port": 587}).eq("id", biz["id"]).execute()
    except Exception:
        return _page(token, app, shop, "", "Could not save it just now. Please try again.", True)
    box = {"user": user, "password": password, "host": host, "port": 587}
    sent = await asyncio.to_thread(
        mailer.send, user, "ASVA is connected to your e-mail",
        f"Your payment reminders will now go to your customers from {user}.\n\nASVA",
        f"<p>Your payment reminders will now go to your customers from <b>{escape(user)}</b>.</p><p>ASVA</p>",
        shop or "ASVA", "", None, box)
    return _page(token, app, shop, user, "Connected. " + ("We sent you a test mail." if sent else
                                                         "The test mail did not go; reminders will still try."))


@router.post("/admin/mailbox/remove", response_class=HTMLResponse)
async def mailbox_remove(request: Request):
    f = await _form(request)
    token, app = f.get("token", ""), 1 if f.get("app") == "1" else 0
    biz = admin._biz_by_token(token)
    require_db().table("businesses").update({"mailbox_user": None, "mailbox_pass": None, "mailbox_host": None,
                                             "mailbox_port": None}).eq("id", biz["id"]).execute()
    return _page(token, app, names.clean_business(biz.get("business_name") or ""), "",
                 "Removed. Delete the app password in your Google account too.")
