"""FastAPI entry point.

Boots the app, starts the in-process scheduler on startup, and wires routers.
The app boots even without Supabase/AiSensy keys so you can iterate locally;
DB-backed endpoints will report the missing configuration clearly.
"""
from __future__ import annotations

import logging
import time as _time
from collections import deque
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import scheduler
from app.config import settings
from app import site
from app.routers import (admin, buy, internal, bills, businesses, clients, downloads, eod,
                         health, license, mailbox, mobile, ops, pay, plan, tally, signup, start, team, voice, wa_connect, webhooks)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    log.info("Starting ASVA (env=%s)", settings.app_env)
    if not settings.supabase_configured:
        log.warning("Supabase not configured - running in degraded/local mode.")
    if not settings.aisensy_configured:
        log.warning("AiSensy not configured - WhatsApp sends will be logged, not sent.")
    # Central error capture: swallowed exceptions land in alert_log (+ Sentry if
    # SENTRY_DSN is set), so a silent failure is still visible in the ops center.
    try:
        from app.services import errorlog
        errorlog.install()
    except Exception:
        log.warning("error capture not installed", exc_info=True)
    scheduler.start()
    try:
        yield
    finally:
        scheduler.shutdown()
        log.info("Shutdown complete.")


# In production, hide the interactive API docs + schema. They reveal the full
# endpoint surface (e.g. the inbound webhook, ops/admin routes) to anyone on the
# internet; there is no reason a shop or a stranger needs them. Left ON in dev.
_docs = None if settings.is_production else "/docs"
_redoc = None if settings.is_production else "/redoc"
_openapi = None if settings.is_production else "/openapi.json"

app = FastAPI(
    title="ASVA",
    version=settings.app_version,
    summary="Automatic WhatsApp bills, reminders and EOD digest from TallyPrime.",
    lifespan=lifespan,
    docs_url=_docs,
    redoc_url=_redoc,
    openapi_url=_openapi,
)

# Router order matters for /docs readability
app.include_router(health.router)
app.include_router(businesses.router, prefix="/businesses")
app.include_router(clients.router, prefix="/clients")
app.include_router(bills.router, prefix="/bills")
app.include_router(tally.router)          # already has prefix="/tally"
app.include_router(webhooks.router)       # already has prefix="/webhooks"
app.include_router(eod.router, prefix="/eod")
app.include_router(admin.router)              # /admin tick-box page (LAN)
app.include_router(license.router)            # /license/heartbeat - server-authoritative subscription
app.include_router(ops.router)                # /ops - operator command center (health + subscriptions)
app.include_router(mobile.router)             # /m - read-only mobile companion (PWA)
app.include_router(voice.router)              # /m/api/voice - Tally Voice's turns, for the phone's Today card
app.include_router(pay.router)                # /pay/<token> - the customer's payment page
app.include_router(plan.router)               # /admin/plan - what is used this month, and refills
app.include_router(buy.router)                # /api/prices + /buy - buying a plan from tryasva.com/pricing
app.include_router(wa_connect.router)         # /connect/whatsapp/<token> - Meta Embedded Signup v4
app.include_router(downloads.router)          # /download - public software download page
app.include_router(signup.router)             # /start - a shop signs itself up and gets its code
app.include_router(start.router)              # /admin/start - quick setup, each step checked live
app.include_router(team.router)               # /admin/team + /s/<link> - salesmen
app.include_router(mailbox.router)            # /admin/mailbox - reminders from the shop's own e-mail
app.include_router(internal.router)            # /internal/* - localhost-only (WhatsApp manager)
app.include_router(site.router)               # public marketing site: / , /how-it-works, /features, /pricing, /use-cases, sitemap, robots


# ── Per-IP rate limit for the PUBLIC, unauthenticated endpoints ────────────
# Only the inbound webhook and the allow-list are reachable without a credential,
# so only they need a brute-force / spam brake. In-process sliding window (fine:
# the app runs a single worker). Cloudflare sits in front, so the real client is
# CF-Connecting-IP. Generous limits - a busy shop's genuine traffic never trips.
_RL_RULES = {"/webhooks/aisensy": (120, 60), "/webhooks/allowlist": (30, 60),
             "/start/new": (8, 3600), "/buy": (5, 3600)}          # pricing-page orders: 5 an hour per IP
_rl_hits: dict[str, deque] = {}


def _client_ip(request: Request) -> str:
    return (request.headers.get("cf-connecting-ip")
            or request.headers.get("x-forwarded-for", "").split(",")[0].strip()
            or (request.client.host if request.client else "?"))


@app.middleware("http")
async def _guard(request: Request, call_next):
    path = request.url.path
    rule = _RL_RULES.get(path)
    if rule:
        limit, window = rule
        key = f"{path}|{_client_ip(request)}"
        now = _time.monotonic()
        q = _rl_hits.setdefault(key, deque())
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            # 200 for the webhook (a non-200 makes the BSP retry = worse); 429 else.
            if path == "/webhooks/aisensy":
                return JSONResponse({"ok": True, "throttled": True})
            return JSONResponse({"error": "rate limited"}, status_code=429)
        q.append(now)
        if len(_rl_hits) > 5000:                      # cheap unbounded-growth guard
            for k in [k for k, v in _rl_hits.items() if not v or now - v[-1] > 300]:
                _rl_hits.pop(k, None)
    resp = await call_next(request)
    # Security headers on every response. no-referrer matters most: tokens ride in
    # some URLs (?token=, ?key=), and this stops them leaking via the Referer header
    # when an admin page links out.
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    if settings.is_production:
        resp.headers.setdefault("Strict-Transport-Security",
                                "max-age=31536000; includeSubDomains")
    return resp


@app.get("/api")
def api_root():
    return {
        "service": "asva",
        "version": app.version,
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/pay")
def pay_page(plan: str = "pro", v: str = "", ref: str = ""):
    """A tappable renewal-pay page. The renewal WhatsApp notice links here with an
    https URL (which WhatsApp DOES make clickable, unlike a raw upi:// scheme).
    Tapping opens this page, which then opens the owner's UPI app with ASVA's UPI
    id and the exact amount prefilled - so 'renew' really does start a UPI payment.
    The UPI id is also shown as copyable text for anyone whose phone doesn't hand
    off automatically."""
    from html import escape
    from urllib.parse import quote
    from fastapi.responses import HTMLResponse
    from app.config import settings
    from app.models import PLAN_LABELS, REFILLS, is_yearly, messages_included
    from app.services.subscription import _plan_price

    from app.routers.buy import REF, plus_gst, yearly_price
    from app.services import upi as upi_svc

    _plan, price = _plan_price(plan, v)          # v = price list; yearly if "2026-11"
    yearly = is_yearly(v)
    label = PLAN_LABELS.get(_plan, _plan.value)
    period = '1 year' if yearly else '1 month'
    what = f"{label} plan, {period}"
    refill = REFILLS.get(plan)                   # from /admin/plan: its own price, bought once
    if refill:
        label, period, what = refill["label"], "once", refill["label"]
    ref = ref.strip().upper() if REF.match(ref.strip().upper()) else ""
    upi = (settings.operator_upi_id or "").strip()
    payee = (settings.operator_upi_name or "ASVA").strip()
    if not upi:
        return HTMLResponse("<p style='font-family:sans-serif;padding:24px'>"
                            "Payment is not set up yet. Please reply to us on WhatsApp to renew.</p>")
    # Price, GST and total for a + GST list: the same numbers the pricing page shows.
    lines = ""
    if refill or messages_included(v):
        base, gst, total = plus_gst(refill["price"]) if refill else yearly_price(_plan, v)
        price = total
        gst_row = (f"<tr><td>GST {settings.gst_rate_pct}%</td><td>&#8377;{gst:,}</td></tr>" if gst else
                   "<tr><td colspan=2 class='n'>No GST is charged yet: Almmatix's GST "
                   "registration is in progress.</td></tr>")
        lines = (f"<table class='sum'><tr><td>{escape(label)}, {period}</td><td>&#8377;{base:,}</td></tr>"
                 f"{gst_row}<tr class='t'><td>Total</td><td>&#8377;{total:,}</td></tr></table>")
    note = f"ASVA {'refill' if refill else label} {ref}" if ref else f"ASVA renewal ({_plan.value})"
    # Keep the VPA's @ and . raw - UPI apps expect the literal id in pa=.
    link = (f"upi://pay?pa={quote(upi, safe='@._-')}&pn={quote(payee)}"
            f"&am={price}&cu=INR&tn={quote(note)}")
    esc_upi, esc_link = escape(upi), escape(link, quote=True)
    qr = upi_svc.qr_png_base64(link)
    qr_html = (f"<img class='qr' alt='UPI QR code for &#8377;{price:,}' "
               f"src='data:image/png;base64,{qr}'><div class='upi'>Scan with any UPI app</div>") if qr else ""
    after = ""
    if ref:
        wa = quote(f"Paid for ASVA {label}, order {ref}")
        after = (f"<div class='after'><b>Order {ref}</b><br>Paid? Send the screenshot on WhatsApp with "
                 f"this order number and we {'add it' if refill else 'switch your plan on'} the same working day.<br>"
                 f"<a href='https://wa.me/919344110272?text={wa}'>Send it on WhatsApp</a></div>")
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pay for ASVA</title><style>
 body{{font-family:'SF Pro Display','Helvetica Neue',system-ui,sans-serif;background:#F7F6F3;color:#2F3437;margin:0;
  display:flex;min-height:100vh;align-items:center;justify-content:center;padding:20px}}
 .card{{background:#fff;border:1px solid #EAEAEA;border-radius:16px;padding:28px 24px;max-width:360px;width:100%;text-align:center}}
 .amt{{font-size:2rem;font-weight:800;letter-spacing:-.02em;margin:6px 0 2px}}
 .sub{{color:#787774;font-size:.9rem;margin-bottom:20px}}
 .pay{{display:block;background:#0a7d33;color:#fff;font-weight:700;font-size:1.05rem;
  padding:14px;border-radius:12px;text-decoration:none}}
 .pay:active{{background:#086b2b}}
 .upi{{margin-top:16px;font-size:.86rem;color:#5a6b60}}
 .upi b{{user-select:all}}
 .sum{{width:100%;border-collapse:collapse;margin:0 0 18px;font-size:.92rem;text-align:left}}
 .sum td{{padding:6px 0;border-bottom:1px solid #EFEDE8}} .sum td+td{{text-align:right}}
 .sum .t td{{font-weight:800;border-bottom:0}} .sum .n{{color:#787774;font-size:.8rem}}
 .qr{{width:180px;height:180px;margin:18px auto 0;display:block}}
 .after{{margin-top:18px;padding-top:16px;border-top:1px solid #EFEDE8;font-size:.86rem;color:#5a6b60;line-height:1.55}}
 .after a{{color:#0a7d33;font-weight:700}}
</style></head><body>
 <div class="card">
   <div class="sub">Pay for ASVA</div>
   <div class="amt">&#8377;{price:,}</div>
   <div class="sub">{escape(what)}</div>
   {lines}
   <a class="pay" id="pay" href="{esc_link}">Pay with any UPI app</a>
   {qr_html}
   <div class="upi">Or pay this UPI id in your app:<br><b>{esc_upi}</b></div>
   {after}
 </div>
 <script>
   // Phones only: open the UPI app straight away (the button is the fallback).
   // On a computer a upi:// link does nothing, so the QR is the way to pay.
   if (/Android|iPhone|iPad/i.test(navigator.userAgent))
     setTimeout(function(){{ try{{ window.location.href={link!r}; }}catch(e){{}} }}, 350);
 </script>
</body></html>"""
    return HTMLResponse(html)
