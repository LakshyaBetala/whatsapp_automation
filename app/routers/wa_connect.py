"""Connect a shop's WhatsApp to the official Cloud API (Meta Embedded Signup v4).

  GET  /connect/whatsapp/{token}            the page the owner opens (signed, 72-hour link)
  POST /connect/whatsapp/{token}/complete   the page posts Meta's code + ids here
  GET  /connect/whatsapp-link?business_id=  operator only: make a link for a shop

The owner keeps their number in the WhatsApp Business app (coexistence), which
Meta switches on only when launched with featureType whatsapp_business_app_onboarding.
Off unless settings.meta_signup_enabled - see app/config.py for why.
"""
from __future__ import annotations

import html
import json
import logging
import uuid as _uuid

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.config import settings
from app.db import get_client
from app.routers.ops import _authed
from app.services import meta_signup

log = logging.getLogger(__name__)
router = APIRouter(tags=["wa-connect"])

_STYLE = """body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;background:#f9f8f5;color:#0c1a10;
margin:0;padding:32px 18px;line-height:1.55}.c{max-width:560px;margin:0 auto;background:#fff;
border:2px solid #0c1a10;border-radius:14px;padding:26px}h1{font-size:1.5rem;margin:0 0 6px}
ul{padding-left:20px}li{margin:6px 0}button{background:#16a34a;color:#fff;border:0;border-radius:10px;
padding:14px 22px;font-size:1rem;font-weight:700;cursor:pointer;margin-top:10px}
button:disabled{opacity:.5}#s{margin-top:16px;font-weight:600}.m{color:#37473c;font-size:.92rem}"""


def _page(title: str, body: str, script: str = "") -> HTMLResponse:
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<title>{html.escape(title)}</title><style>{_STYLE}</style></head>
<body><div class="c">{body}</div>{script}</body></html>""")


def _off_reason() -> str | None:
    if not settings.meta_signup_enabled:
        return "Connecting through WhatsApp's official system is not switched on yet. ASVA will message you when it is."
    if not meta_signup.configured():
        return "This server is not set up for WhatsApp's official system yet."
    return None


def _shop_name(business_id: str) -> str:
    db = get_client()
    if db is None:
        return "your shop"
    try:
        rows = (db.table("businesses").select("business_name, owner_name")
                .eq("id", business_id).limit(1).execute()).data or []
        return (rows[0].get("business_name") or rows[0].get("owner_name") or "your shop") if rows else "your shop"
    except Exception:
        return "your shop"


@router.get("/connect/whatsapp/{token}", response_class=HTMLResponse)
def connect_page(token: str):
    business_id = meta_signup.parse_connect_token(token)
    if not business_id:
        return _page("Link expired", "<h1>This link has expired</h1><p>Ask ASVA on WhatsApp for a new one.</p>")
    off = _off_reason()
    if off:
        return _page("Not available yet", f"<h1>Not available yet</h1><p>{html.escape(off)}</p>")

    cfg = json.dumps({"appId": settings.meta_app_id, "configId": settings.meta_config_id,
                      "version": settings.meta_graph_version,
                      "completeUrl": f"/connect/whatsapp/{token}/complete"})
    body = f"""<h1>Connect your WhatsApp to ASVA</h1>
<p class="m">For {html.escape(_shop_name(business_id))}</p>
<p>Your reminders will go out from your own number through WhatsApp's official system. You keep using
the WhatsApp Business app on your phone exactly as today.</p>
<p><b>Before you start</b></p>
<ul>
 <li>Your number must be on the <b>WhatsApp Business</b> app, not personal WhatsApp, and the app should be up to date.</li>
 <li>Keep that phone with you. Meta will show a code on it.</li>
 <li>WhatsApp on Windows and other linked devices will be logged out once. Your chats stay on the phone.</li>
 <li>Open the WhatsApp Business app at least once every 13 days so it stays connected.</li>
</ul>
<button id="go" disabled>Connect WhatsApp</button>
<div id="s" class="m">Loading...</div>"""
    script = f"""<script>
var CFG = {cfg}, session = null;
function show(t) {{ document.getElementById('s').textContent = t; }}
window.fbAsyncInit = function () {{
  FB.init({{appId: CFG.appId, autoLogAppEvents: true, xfbml: true, version: CFG.version}});
  var b = document.getElementById('go'); b.disabled = false; show('');
  b.onclick = launch;
}};
window.addEventListener('message', function (event) {{
  if (!event.origin.endsWith('facebook.com')) return;
  try {{
    var d = JSON.parse(event.data);
    if (d.type !== 'WA_EMBEDDED_SIGNUP') return;
    if (d.event === 'CANCEL') show('You closed the window before finishing. Press Connect WhatsApp to try again.');
    else if (d.event === 'ERROR') show('Meta reported a problem: ' + ((d.data && d.data.error_message) || 'unknown'));
    else session = {{event: d.event, waba_id: d.data.waba_id, phone_number_id: d.data.phone_number_id}};
  }} catch (e) {{}}
}});
function launch() {{
  FB.login(function (resp) {{
    if (resp.authResponse && resp.authResponse.code) send(resp.authResponse.code, 0);
    else show('Not finished. Press Finish at the end of the Meta window to connect.');
  }}, {{config_id: CFG.configId, response_type: 'code', override_default_response_type: true,
       extras: {{setup: {{}}, featureType: 'whatsapp_business_app_onboarding'}}}});
}}
function send(code, tries) {{
  // Meta's code lasts 30 seconds; the account details arrive as a separate message.
  if (!session) {{
    if (tries < 20) return setTimeout(function () {{ send(code, tries + 1); }}, 250);
    return show('Meta did not say which number you connected. Please try again.');
  }}
  show('Connecting...');
  fetch(CFG.completeUrl, {{method: 'POST', headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{code: code, event: session.event, waba_id: session.waba_id,
                           phone_number_id: session.phone_number_id}})}})
    .then(function (r) {{ return r.json(); }})
    .then(function (j) {{ show(j.ok ? 'Connected. You can close this page.' : (j.error || 'Something went wrong.')); }})
    .catch(function () {{ show('Could not reach ASVA. Please check your internet and try again.'); }});
}}
</script>
<script async defer crossorigin="anonymous" src="https://connect.facebook.net/en_US/sdk.js"></script>"""
    return _page("Connect your WhatsApp", body, script)


@router.post("/connect/whatsapp/{token}/complete")
async def connect_complete(token: str, request: Request):
    business_id = meta_signup.parse_connect_token(token)
    if not business_id:
        return JSONResponse({"ok": False, "error": "This link has expired. Ask ASVA for a new one."}, status_code=403)
    off = _off_reason()
    if off:
        return JSONResponse({"ok": False, "error": off}, status_code=403)
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "Bad request."}, status_code=400)
    db = get_client()
    if db is None:
        return JSONResponse({"ok": False, "error": "ASVA is busy. Please try again in a minute."}, status_code=503)
    try:
        result = await meta_signup.complete_signup(
            db, business_id, code=str(data.get("code") or ""), waba_id=str(data.get("waba_id") or ""),
            phone_number_id=str(data.get("phone_number_id") or ""), event=str(data.get("event") or ""))
    except meta_signup.SignupError as e:
        log.warning("Meta signup failed for %s: %s", business_id, e)
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)
    except Exception:
        log.exception("Meta signup crashed for %s", business_id)
        return JSONResponse({"ok": False, "error": "Something went wrong on our side. Please try again."},
                            status_code=500)
    return JSONResponse(result)


@router.get("/connect/whatsapp-link")
def connect_link(request: Request, business_id: str = Query(default=""), key: str = Query(default="")):
    if not _authed(request, key):
        return JSONResponse({"ok": False, "error": "forbidden"}, status_code=403)
    try:
        business_id = str(_uuid.UUID(business_id))
    except ValueError:
        return JSONResponse({"ok": False, "error": "business_id must be a UUID"}, status_code=400)
    return JSONResponse({"ok": True, "url": meta_signup.connect_url(business_id),
                         "expires_hours": meta_signup.LINK_HOURS})
