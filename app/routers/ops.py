"""ASVA Command Center - the operator's central health + subscription cockpit.

One page to see every business at a glance: online/offline, subscription state,
days to expiry, messages this month, agent version, failed sends today - and to
RENEW or SUSPEND with one click. Gated behind ADMIN_API_KEY (the operator only).

Designed to stay cheap at scale: the data endpoint runs a fixed THREE batch
queries (businesses, this-month usage, today's failed sends) no matter how many
businesses there are - never a per-business loop over the network.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import hmac
import json
import logging
import secrets
import time as _time
from collections import Counter

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from app.config import settings
from app.db import require_db
from app.models import REFILLS, PLAN_LABELS, PLAN_LIMITS, Plan
from app.services import alerts, monitoring, whatsapp
from app.services import subscription as subs

log = logging.getLogger(__name__)
router = APIRouter(prefix="/ops", tags=["ops"])

ONLINE_MIN = 5          # last_seen within 5 min = online (watcher stamps ~60s)
IST = _dt.timezone(_dt.timedelta(hours=5, minutes=30))


def _key_ok(key: str | None) -> bool:
    configured = (settings.admin_api_key or "").strip()
    return bool(configured) and bool(key) and secrets.compare_digest(key, configured)


# ── Signing in, once per device ─────────────────────────────────────────
# The cookie carries a value derived from the key, never the key itself, so a
# stolen cookie cannot be pasted into the admin_key field of a write endpoint.
COOKIE = "asva_ops"
COOKIE_DAYS = 30
_FAILS: dict = {}            # caller address -> [count, first attempt]
_MAX_FAILS = 6
_LOCKOUT_S = 300


def _cookie_value() -> str:
    key = (settings.admin_api_key or "").strip()
    return hmac.new(key.encode(), b"asva-ops-session", hashlib.sha256).hexdigest()


def _cookie_ok(request: Request) -> bool:
    if not (settings.admin_api_key or "").strip():
        return False
    got = request.cookies.get(COOKIE) or ""
    return bool(got) and secrets.compare_digest(got, _cookie_value())


def _authed(request: Request, key: str = "") -> bool:
    """Signed in on this device, or carrying the key (an old bookmark)."""
    return _cookie_ok(request) or _key_ok(key)


def _caller(request: Request) -> str:
    # Behind the tunnel the socket is always localhost, so trust Cloudflare's
    # header for throttling. It is not used for access, only for counting.
    return (request.headers.get("cf-connecting-ip")
            or (request.client.host if request.client else "?"))


def _locked_out(request: Request) -> bool:
    n, first = _FAILS.get(_caller(request), (0, 0.0))
    if n < _MAX_FAILS:
        return False
    if _time.monotonic() - first > _LOCKOUT_S:
        _FAILS.pop(_caller(request), None)
        return False
    return True


def _note_fail(request: Request) -> None:
    who = _caller(request)
    n, first = _FAILS.get(who, (0, _time.monotonic()))
    if _time.monotonic() - first > _LOCKOUT_S:
        n, first = 0, _time.monotonic()
    _FAILS[who] = (n + 1, first)
    log.warning("Command Center: wrong key from %s (attempt %d)", who, n + 1)


def _sign_in(response, request: Request):
    response.set_cookie(
        COOKIE, _cookie_value(), max_age=COOKIE_DAYS * 86400,
        httponly=True, samesite="strict", path="/ops",
        secure=request.url.scheme == "https",   # http on the box must still work
    )
    _FAILS.pop(_caller(request), None)
    return response


class LoginPayload(BaseModel):
    key: str


@router.post("/login")
def ops_login(payload: LoginPayload, request: Request):
    """Swap the operator key for a cookie, so it never rides in a URL."""
    if _locked_out(request):
        raise HTTPException(status_code=429, detail="Too many attempts. Wait five minutes.")
    if not _key_ok(payload.key):
        _note_fail(request)
        raise HTTPException(status_code=401, detail="Wrong key")
    log.info("Command Center: signed in from %s", _caller(request))
    return _sign_in(JSONResponse({"ok": True}), request)


@router.post("/logout")
def ops_logout():
    """Sign this device out - what you want when a phone goes missing."""
    r = JSONResponse({"ok": True})
    r.delete_cookie(COOKIE, path="/ops")
    return r


def _plan(biz: dict) -> Plan:
    try:
        return Plan(biz.get("plan") or "starter")
    except ValueError:
        return Plan.starter


def _paged(query_fn, size: int = 1000) -> list:
    rows, start = [], 0
    while True:
        batch = query_fn().range(start, start + size - 1).execute().data or []
        rows.extend(batch)
        if len(batch) < size:
            return rows
        start += size


def _fmt_ago(dt: _dt.datetime | None, now: _dt.datetime) -> tuple[str, int]:
    """(human label, minutes_ago). minutes_ago = 10**9 when never seen."""
    if not dt:
        return "never", 10 ** 9
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dt.timezone.utc)
    mins = int((now - dt).total_seconds() // 60)
    if mins < 1:
        return "just now", 0
    if mins < 60:
        return f"{mins} min ago", mins
    hrs = mins // 60
    if hrs < 24:
        return f"{hrs} h ago", mins
    return f"{hrs // 24} d ago", mins


def build_ops_data(db) -> dict:
    now = _dt.datetime.now(_dt.timezone.utc)
    today_ist = _dt.datetime.now(IST).date()
    month_start = today_ist.replace(day=1).isoformat()
    day_start_utc = _dt.datetime.combine(today_ist, _dt.time.min, tzinfo=IST).astimezone(
        _dt.timezone.utc).isoformat()

    # (1) all businesses
    bizes = _paged(lambda: db.table("businesses").select(
        "id, business_name, plan, plan_expires_on, license_key, last_seen, "
        "agent_version, whatsapp_number, setup_problem, subscription_status"))
    # (2) this-month usage, one query -> dict
    used_by: dict = {}
    for r in _paged(lambda: db.table("usage").select("business_id, message_count")
                    .eq("period_month", month_start)):
        used_by[r["business_id"]] = int(r.get("message_count") or 0)
    # (3) today's failed sends, one query -> count per business
    failed_by: Counter = Counter()
    for r in _paged(lambda: db.table("messages").select("business_id")
                    .eq("delivery_status", "failed").gte("created_at", day_start_utc)):
        if r.get("business_id"):
            failed_by[r["business_id"]] += 1

    latest_ver, _mand = _latest_release(db)

    min_ver = settings.app_min_version

    rows = []
    tot = {"businesses": 0, "online": 0, "active": 0, "grace": 0, "suspended": 0,
           "messages_month": 0, "failed_today": 0, "outdated": 0, "needs_reinstall": 0,
           # The three numbers that answer "how is the business doing, and what
           # do I have to chase this week?" without opening a spreadsheet.
           "mrr": 0, "renew_7": 0, "trials": 0}
    for b in bizes:
        plan = _plan(b)
        limits = PLAN_LIMITS[plan]
        exp = b.get("plan_expires_on")
        status = subs.effective_status(exp, today_ist)
        dleft = subs.days_left(exp, today_ist)
        ls = _parse_ts(b.get("last_seen"))
        label, mins = _fmt_ago(ls, now)
        online = mins <= ONLINE_MIN
        used = used_by.get(b["id"], 0)
        failed = failed_by.get(b["id"], 0)
        ver = b.get("agent_version") or "-"
        version_ok = (ver == latest_ver) or ver == "-"
        # Below the fleet floor = too old to self-update, needs a manual reinstall.
        # Distinct from merely "outdated" (a build that will auto-update itself).
        needs_reinstall = (ver != "-") and _vparts(ver) < _vparts(min_ver)
        # A trial shop is live but pays nothing, so it must not count as revenue.
        on_trial = (b.get("subscription_status") == "trial") and status != "suspended"

        tot["businesses"] += 1
        tot["online"] += 1 if online else 0
        tot[status] = tot.get(status, 0) + 1
        tot["messages_month"] += used
        tot["failed_today"] += failed
        tot["outdated"] += 0 if version_ok else 1
        tot["needs_reinstall"] += 1 if needs_reinstall else 0
        if on_trial:
            tot["trials"] += 1
        elif status in ("active", "grace"):
            tot["mrr"] += int(limits.get("price", 0))
            if dleft is not None and 0 <= dleft <= 7:
                tot["renew_7"] += 1

        rows.append({
            "id": b["id"],
            "name": b.get("business_name") or "(unnamed)",
            "license_key": b.get("license_key") or "-",
            "plan": plan.value,
            "plan_label": PLAN_LABELS.get(plan, plan.value.title()),
            "price": int(limits.get("price", 0)),
            "status": status,
            "on_trial": on_trial,
            "expiry": str(exp)[:10] if exp else None,
            "days_left": dleft,
            "online": online,
            "last_seen_label": label,
            "minutes_ago": mins,
            "version": ver,
            "version_ok": version_ok,
            "needs_reinstall": needs_reinstall,
            "messages_used": used,
            "messages_limit": int(limits["messages"]),
            "failed_today": failed,
            # Online + syncing but importing nothing (e.g. the customer group is
            # not called Sundry Debtors). Looks perfectly healthy without this.
            "setup_problem": (b.get("setup_problem") or "").strip() or None,
        })

    # sort: problems first (suspended, then grace, then most days-left), online last
    order = {"suspended": 0, "grace": 1, "active": 2}
    rows.sort(key=lambda r: (order.get(r["status"], 3),
                             r["days_left"] if r["days_left"] is not None else 10 ** 9))
    # Open issues (bot WhatsApp down, scheduler stalled, a shop's WhatsApp down,
    # agent offline, stuck queue) so the page can show a banner on every tab.
    try:
        open_alerts = [{"title": a.get("title") or a.get("kind") or "Issue",
                        "severity": a.get("severity") or "warn",
                        "body": a.get("body") or ""} for a in alerts.list_open(db)]
    except Exception:
        open_alerts = []
    return {
        "server_time": now.isoformat(),
        "server_version": settings.app_version,
        "latest_version": latest_ver,
        "public_url": settings.public_base_url,
        "free_pilot_until": (settings.free_pilot_until or "") if subs.free_pilot_active() else "",
        "totals": tot,
        "open_alerts": open_alerts,
        "businesses": rows,
    }


def _parse_ts(raw):
    if not raw:
        return None
    try:
        return _dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _vparts(v) -> tuple:
    """Dotted version -> comparable int tuple. Junk sorts lowest ((0,))."""
    try:
        return tuple(int(x) for x in str(v or "0").strip().split("."))
    except ValueError:
        return (0,)


def _latest_release(db) -> tuple[str, bool]:
    try:
        r = (db.table("app_releases").select("version, mandatory")
             .order("created_at", desc=True).limit(1).execute()).data
        if r:
            return str(r[0]["version"]), bool(r[0].get("mandatory"))
    except Exception:
        pass
    return settings.app_version, False


@router.get("/data")
def ops_data(request: Request, key: str = Query("")):
    if not _authed(request, key):
        raise HTTPException(status_code=401, detail="Invalid or missing admin key")
    return JSONResponse(build_ops_data(require_db()))


@router.get("/support")
def ops_support(request: Request, key: str = Query("")):
    """Every TEAM/support request an owner sent, so the operator can see who asked
    what, and when - and mark each resolved."""
    if not _authed(request, key):
        raise HTTPException(status_code=401, detail="Invalid or missing admin key")
    from app.services import support
    return JSONResponse({"requests": support.list_recent(require_db(), 100)})


@router.get("/assistant")
def ops_assistant(request: Request, key: str = Query("")):
    """The marketing/bot assistant switch + recent leads (founder-only)."""
    if not _authed(request, key):
        raise HTTPException(status_code=401, detail="Invalid or missing admin key")
    from app.services import assistant
    db = require_db()
    return JSONResponse({"enabled": assistant.assistant_enabled(db),
                         "leads": assistant.recent_leads(db, 30)})


class AssistantTogglePayload(BaseModel):
    admin_key: str
    enabled: bool


class WaServerPayload(BaseModel):
    admin_key: str = ""
    business_id: str


@router.post("/wa-server")
def ops_wa_server(payload: WaServerPayload, request: Request):
    """Move one shop's WhatsApp onto ASVA's server, from the operator's side.

    The shop app has had this setting for months and not one owner found it:
    every shop ran on laptop transport, which only delivers while that computer
    is awake and linked, and queues expired unsent. Starting it here means the
    operator can reserve the port on a phone call and the owner only has to
    scan the code already waiting in their ASVA WhatsApp page.

    Reserving a port does NOT redirect sending. wa_transport flips to "server"
    only when the scan completes (wa_server.mark_connected), so a shop that
    never scans keeps sending exactly as it does today.
    """
    if not _authed(request, payload.admin_key):
        raise HTTPException(status_code=401, detail="Invalid admin key")
    from app.services import wa_server
    db = require_db()
    rows = (db.table("businesses").select("id, business_name")
            .eq("id", payload.business_id).limit(1).execute()).data or []
    if not rows:
        raise HTTPException(status_code=404, detail="No such shop")
    port = wa_server.request_server(db, payload.business_id)
    log.info("Command Center: server WhatsApp reserved for %s (port %s)",
             payload.business_id, port)
    return {"ok": True, "port": port,
            "name": rows[0].get("business_name") or "",
            "next": "Ask the owner to open ASVA and scan the WhatsApp code now waiting there."}


@router.post("/assistant/toggle")
def ops_assistant_toggle(payload: AssistantTogglePayload):
    """Founder flips the global auto-pitch switch. Owner commands are unaffected."""
    if not _key_ok(payload.admin_key):
        raise HTTPException(status_code=401, detail="Invalid admin key")
    from app.services import assistant
    assistant.set_assistant_enabled(require_db(), bool(payload.enabled))
    return {"ok": True, "enabled": bool(payload.enabled)}


class LeadResumePayload(BaseModel):
    admin_key: str
    from_number: str


@router.post("/assistant/resume")
def ops_assistant_resume(payload: LeadResumePayload):
    """Clear a lead's hand-over so the assistant handles it again from here."""
    if not _key_ok(payload.admin_key):
        raise HTTPException(status_code=401, detail="Invalid admin key")
    from app.services import assistant
    assistant.clear_handover(require_db(), payload.from_number)
    return {"ok": True}


class AddonPayload(BaseModel):
    admin_key: str
    business_id: str
    packs: int = 1
    item: str = "messages"           # a refill (models.REFILLS), or "salesman": packs = how many extra in all


@router.post("/addon")
def ops_addon(payload: AddonPayload):
    """After an owner pays: add a refill (spent only after the month's own number, good for a year), or set how
    many salesmen they bought beyond the plan's."""
    if not _key_ok(payload.admin_key):
        raise HTTPException(status_code=401, detail="Invalid admin key")
    if not (0 if payload.item == "salesman" else 1) <= payload.packs <= 20:
        raise HTTPException(status_code=400, detail="packs must be between 1 and 20")
    try:
        import uuid as _uuid
        business_id = str(_uuid.UUID(payload.business_id))
    except ValueError:
        raise HTTPException(status_code=400, detail="business_id must be a UUID")
    db = require_db()
    if payload.item == "salesman":
        if not db.table("businesses").update({"extra_salesmen": payload.packs}).eq("id", business_id).execute().data:
            raise HTTPException(status_code=404, detail="Business not found")
        return {"ok": True, "extra_salesmen": payload.packs}
    if payload.item not in REFILLS:
        raise HTTPException(status_code=400, detail="unknown item")
    n = payload.packs * REFILLS[payload.item]["count"]
    data = (db.rpc("add_voice_addon", {"p_business_id": business_id, "p_count": n}) if payload.item == "voice" else
            db.rpc("add_message_addon", {"p_business_id": business_id, "p_messages": n})).execute().data
    from app.routers import mobile
    mobile._voice_talk.pop(business_id, None)                # the shop can speak again at once
    row = (data[0] if isinstance(data, list) and data else data) or {}
    if not row:
        raise HTTPException(status_code=404, detail="Business not found")
    return {"ok": True, **row}


class SupportResolvePayload(BaseModel):
    admin_key: str
    id: str
    status: str = "resolved"     # resolved | open (reopen)


@router.post("/support/resolve")
def ops_support_resolve(payload: SupportResolvePayload):
    if not _key_ok(payload.admin_key):
        raise HTTPException(status_code=401, detail="Invalid or missing admin key")
    from app.services import support
    ok = support.resolve(require_db(), payload.id,
                         "open" if payload.status == "open" else "resolved")
    if not ok:
        raise HTTPException(status_code=404, detail="Request not found")
    return {"ok": True}


class DeleteBusinessPayload(BaseModel):
    admin_key: str
    business_id: str
    confirm_name: str            # must match the business_name - guards against a mis-click


# Every table that holds a business's data, wiped on a DPDP delete-on-request.
# Children first, the business row last. Best-effort per table so one hiccup never
# leaves the erase half-done.
_BUSINESS_DATA_TABLES = (
    "wa_outbox", "pending_receipts", "payment_promises", "inbound_messages",
    "tally_receipts", "manual_payments", "photo_bills", "messages", "bills",
    "clients", "support_requests", "pairing_codes", "tally_syncs", "usage",
    "alert_log",
)


@router.post("/delete-business")
def ops_delete_business(payload: DeleteBusinessPayload):
    """DPDP delete-on-request: erase a business and ALL its data (its customers'
    numbers, bills, messages, receipts). Admin-gated + name-confirmed so it can
    never fire by accident. Irreversible - the shop's data is gone."""
    if not _key_ok(payload.admin_key):
        raise HTTPException(status_code=401, detail="Invalid or missing admin key")
    db = require_db()
    row = (db.table("businesses").select("id, business_name")
           .eq("id", payload.business_id).limit(1).execute()).data
    if not row:
        raise HTTPException(status_code=404, detail="Business not found")
    name = row[0].get("business_name") or ""
    if (payload.confirm_name or "").strip() != name.strip():
        raise HTTPException(status_code=400,
                            detail="confirm_name must exactly match the business name")
    wiped = {}
    for tbl in _BUSINESS_DATA_TABLES:
        try:
            r = db.table(tbl).delete().eq("business_id", payload.business_id).execute()
            wiped[tbl] = len(r.data or [])
        except Exception:
            log.warning("delete-business: %s wipe failed for %s (continuing)",
                        tbl, payload.business_id, exc_info=True)
    try:
        db.table("businesses").delete().eq("id", payload.business_id).execute()
    except Exception:
        log.exception("delete-business: business row delete failed for %s", payload.business_id)
        raise HTTPException(status_code=500, detail="Data wiped but the business row could not be removed - retry.")
    log.info("delete-business: erased %s (%s) rows=%s", payload.business_id, name, wiped)
    return {"ok": True, "deleted": name, "rows": wiped}


def _bot_wa_base() -> str:
    base = (settings.platform_wa_url or "").strip()
    if not base:
        raise HTTPException(status_code=503,
                            detail="PLATFORM_WA_URL is not set on this host.")
    return base.rstrip("/")


@router.get("/wa-qr")
async def ops_wa_qr(request: Request, key: str = Query(default="")):
    """Bot WhatsApp link state + the pairing QR, behind the operator key.

    wa_service is bound to localhost and needs its own WA_API_KEY, so its /qr
    page is no longer reachable from a browser. Proxying it here means the
    operator re-links with the ONE credential they already use for the Command
    Center, instead of keeping a second secret to hand."""
    if not _authed(request, key):
        raise HTTPException(status_code=401, detail="Invalid admin key")
    try:
        async with httpx.AsyncClient(timeout=8) as h:
            r = await h.get(_bot_wa_base() + "/api/wa/status",
                            headers=whatsapp.wa_auth_headers())
            r.raise_for_status()
            d = r.json()
    except HTTPException:
        raise
    except Exception as exc:
        log.warning("bot WhatsApp status unreachable: %s", exc)
        return JSONResponse({"reachable": False, "error": str(exc)[:200]})
    return JSONResponse({"reachable": True, "ready": bool(d.get("ready")),
                         "qr": d.get("qr"), "registered": bool(d.get("registered"))})


@router.post("/wa-relink")
async def ops_wa_relink(request: Request, key: str = Query(default="")):
    """Log the bot number out and produce a fresh QR (the escape hatch when
    linking is stuck). Destructive on purpose: the UI confirms first."""
    if not _authed(request, key):
        raise HTTPException(status_code=401, detail="Invalid admin key")
    async with httpx.AsyncClient(timeout=20) as h:
        r = await h.post(_bot_wa_base() + "/api/wa/relink",
                         headers=whatsapp.wa_auth_headers())
        r.raise_for_status()
    log.info("bot WhatsApp relink requested from the Command Center")
    return JSONResponse({"ok": True})


class SendCodePayload(BaseModel):
    admin_key: str
    business_id: str


@router.post("/send-code")
async def ops_send_code(payload: SendCodePayload):
    """Send the shop owner their setup/pairing code + the drafted welcome message
    on WhatsApp (from the bot number), so the operator does not have to read it out
    over the phone. Reuses the SAME message as onboarding (license._send_welcome)
    and the SAME idempotent code as 'Get code', so pressing it twice sends the same
    code, never a new pile."""
    if not _key_ok(payload.admin_key):
        raise HTTPException(status_code=401, detail="Invalid or missing admin key")
    db = require_db()
    r = (db.table("businesses")
         .select("id, business_name, owner_name, whatsapp_number")
         .eq("id", payload.business_id).limit(1).execute()).data
    if not r:
        raise HTTPException(status_code=404, detail="Business not found")
    biz = r[0]
    num = "".join(ch for ch in str(biz.get("whatsapp_number") or "") if ch.isdigit())
    if len(num) < 10:
        raise HTTPException(status_code=400,
                            detail="This shop has no WhatsApp number on file - add one, then send the code.")
    from app.services import pairing
    from app.routers.license import _send_welcome
    out = (pairing.active_code(db, payload.business_id)
           or pairing.mint(db, payload.business_id, ttl_hours=24, note="ops send-code"))
    code_disp = out.get("code_display") or out.get("code") or ""
    try:
        await _send_welcome(payload.business_id, biz.get("owner_name"), code_disp)
    except Exception:
        log.exception("ops send-code: welcome send failed for %s", payload.business_id)
        raise HTTPException(status_code=502,
                            detail="Could not send on WhatsApp - is the bot number connected? Try again.")
    return {"ok": True, "sent_to": "..." + num[-4:], "code_display": code_disp}


@router.get("/health")
async def ops_health(request: Request, key: str = Query("")):
    """The health center snapshot: system state, per-shop health, 14-day traffic,
    drops, scheduler job heartbeats, and open/recent alerts."""
    if not _authed(request, key):
        raise HTTPException(status_code=401, detail="Invalid or missing admin key")
    db = require_db()
    health = monitoring.build_health(db)

    base = (settings.platform_wa_url or "").strip()
    bot_ok = None
    if base:
        try:
            async with httpx.AsyncClient(timeout=6) as h:
                r = await h.get(base.rstrip("/") + "/api/wa/status",
                                headers=whatsapp.wa_auth_headers())
                bot_ok = bool(r.json().get("ready"))
        except Exception:
            bot_ok = False
    health["system"] = {
        "server_ok": True,
        "db_ok": True,
        "bot_wa": {"ok": bot_ok, "configured": bool(base)},
        "email": alerts.email_configured(),
    }
    health["alerts"] = {"open": alerts.list_open(db), "recent": alerts.list_recent(db, 30)}
    return JSONResponse(health)


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
async def ops_page(request: Request, key: str = Query("")):
    if not (settings.admin_api_key or "").strip():
        return HTMLResponse(_DISABLED_HTML, status_code=503)
    # An old ?key= bookmark still works: it is swapped for the cookie and the
    # URL is cleaned, so that bookmark stops leaking the key from now on.
    if key and _key_ok(key):
        return _sign_in(RedirectResponse("/ops", status_code=303), request)
    if not _cookie_ok(request):
        return HTMLResponse(_LOGIN_HTML)
    # The page is only ever served to a signed-in device, so it can carry the
    # key for its write calls (which send it in a POST body, not a URL).
    return HTMLResponse(_PAGE_HTML.replace(
        "__ASVA_OPS_KEY__", json.dumps((settings.admin_api_key or "").strip())))


# ── HTML ──────────────────────────────────────────────────────────────────
_DISABLED_HTML = """<!doctype html><meta charset="utf-8"><title>ASVA Command Center</title>
<body style="font-family:system-ui;max-width:560px;margin:60px auto;color:#2F3437">
<h2>Command Center is off</h2>
<p>Set <code>ADMIN_API_KEY</code> in the server's <code>.env</code> and restart to enable it.</p>
</body>"""

_LOGIN_HTML = """<!doctype html><meta charset="utf-8"><title>ASVA Command Center</title>
<body style="font-family:'SF Pro Display',system-ui;max-width:360px;margin:80px auto;color:#2F3437">
<h2 style="letter-spacing:-.02em">ASVA Command Center</h2>
<p style="color:#787774">Enter the operator key.</p>
<input id="k" type="password" placeholder="Admin key" autofocus
 style="width:100%;padding:11px 12px;border:1px solid #EAEAEA;border-radius:8px;box-sizing:border-box;font:inherit">
<button onclick="go()" style="margin-top:12px;width:100%;padding:11px;border:0;border-radius:8px;background:#0a7d33;color:#fff;font:inherit;cursor:pointer">Open</button>
<div id="e" style="color:#c0392b;margin-top:10px;font-size:.9rem"></div>
<script>
// Posted, never put in the URL: a key in a query string ends up in history,
// in screenshots and in the server's log. The reply sets the cookie.
async function go(){
  var k=document.getElementById('k').value.trim(); if(!k) return;
  var e=document.getElementById('e'); e.textContent='';
  try{
    var r=await fetch('/ops/login',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({key:k})});
    if(r.ok){ location.href='/ops'; return; }
    var d=await r.json().catch(function(){return {};});
    e.textContent = r.status===429 ? (d.detail||'Too many attempts.') : 'Wrong key.';
  }catch(err){ e.textContent='Could not reach the server.'; }
}
document.getElementById('k').addEventListener('keydown',function(e){if(e.key==='Enter')go();});
</script></body>"""

_PAGE_HTML = r"""<!doctype html><html><head><meta charset="utf-8">
<title>ASVA Command Center</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 body{font-family:'SF Pro Display','Helvetica Neue',system-ui,sans-serif;margin:0;background:#0f1713;color:#e8efe9}
 .top{display:flex;align-items:center;justify-content:space-between;padding:16px 22px;background:#17211b;border-bottom:1px solid #24332a}
 .top h1{font-size:1.15rem;margin:0;letter-spacing:.02em;font-weight:800}
 .top .meta{color:#8fae9c;font-size:.82rem}
 .wrap{padding:18px 22px;max-width:1500px;margin:0 auto}
 .billcell{white-space:nowrap}
 .billcell .btn{margin:1px 2px 1px 0}
 .billcell .btn.yr{border-color:#2c5c42;color:#9ae6b4}
 .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:18px}
 .kpi{background:#17211b;border:1px solid #24332a;border-radius:12px;padding:14px 16px}
 .kpi .n{font-size:1.7rem;font-weight:700;font-variant-numeric:tabular-nums}
 .kpi .l{color:#8fae9c;font-size:.72rem;text-transform:uppercase;letter-spacing:.06em;margin-top:4px}
 .kpi.warn .n{color:#f0b849}.kpi.bad .n{color:#e2574c}.kpi.good .n{color:#46d67e}
 .tablewrap{overflow-x:auto;background:#17211b;border:1px solid #24332a;border-radius:12px}
 table{width:100%;border-collapse:collapse;min-width:1050px}
 th,td{padding:11px 13px;text-align:left;border-bottom:1px solid #223029;font-size:.9rem;white-space:nowrap}
 th{color:#8fae9c;font-size:.7rem;text-transform:uppercase;letter-spacing:.05em}
 tr:last-child td{border-bottom:0}
 tbody tr:hover td{background:#1c281f}
 .num{text-align:right;font-variant-numeric:tabular-nums}
 .dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}
 .dot.on{background:#46d67e}.dot.off{background:#556}
 .pill{display:inline-block;font-size:.72rem;font-weight:700;padding:2px 9px;border-radius:9999px;text-transform:uppercase;letter-spacing:.04em}
 .pill.active{background:#123524;color:#46d67e}.pill.grace{background:#3a2f10;color:#f0b849}.pill.suspended{background:#3a1613;color:#ff6a5c}
 .lk{font-family:'SF Mono',Consolas,monospace;font-size:.8rem;color:#9db8a8}
 .btn{font:inherit;font-size:.82rem;border:1px solid #2c5c42;background:#123524;color:#cfe6d8;border-radius:6px;padding:5px 10px;cursor:pointer}
 .btn:hover{background:#173f2a}.btn.sus{border-color:#5c2c2c;background:#341613;color:#f2b8b0}.btn.sus:hover{background:#4a1e19}
 .btn.del{border-color:#7a2018;background:#4a1210;color:#ff9a90}.btn.del:hover{background:#6b1a15;color:#ffd0ca}
 .warnv{color:#f0b849}
 .rin{color:#e2574c;font-size:11px;font-weight:700;border:1px solid #e2574c;border-radius:5px;padding:0 5px;margin-left:6px}
 .muted{color:#7c9787;font-size:.82rem}
 select.pl{font:inherit;font-size:.82rem;background:#0f1713;color:#cfe6d8;border:1px solid #2c5c42;border-radius:6px;padding:5px}
 #msg{color:#46d67e;font-size:.85rem;min-height:18px;margin:8px 0}
 .add{font:inherit;font-size:.85rem;font-weight:700;border:0;background:#0a7d33;color:#fff;border-radius:7px;padding:8px 14px;cursor:pointer}
 .add:hover{background:#0c8f3b}.add:active{transform:scale(.97)}
 .modal{position:fixed;inset:0;background:rgba(0,0,0,.6);display:none;align-items:flex-start;justify-content:center;z-index:50;overflow:auto}
 .modal.show{display:flex}
 .card{background:#17211b;border:1px solid #24332a;border-radius:14px;padding:24px;margin:60px 16px;width:100%;max-width:440px}
 .card h3{margin:0 0 4px;font-size:1.1rem}.card p.sub{margin:0 0 16px;color:#8fae9c;font-size:.85rem}
 .fld{margin-bottom:13px}.fld label{display:block;font-size:.75rem;color:#8fae9c;text-transform:uppercase;letter-spacing:.05em;margin-bottom:5px}
 .fld input,.fld select{width:100%;box-sizing:border-box;font:inherit;background:#0f1713;color:#e8efe9;border:1px solid #2c5c42;border-radius:8px;padding:9px 11px}
 .row2{display:flex;gap:10px}.row2>*{flex:1}
 .modal .go{width:100%;margin-top:6px;font:inherit;font-weight:700;border:0;border-radius:8px;background:#0a7d33;color:#fff;padding:11px;cursor:pointer}
 .modal .go:active{transform:scale(.98)}
 .modal .x{float:right;color:#8fae9c;cursor:pointer;font-size:1.3rem;line-height:1;background:none;border:0}
 .err{color:#ff6a5c;font-size:.85rem;min-height:16px;margin-top:4px}
 .result .kv{margin:9px 0}.result .kv .l{font-size:.72rem;color:#8fae9c;text-transform:uppercase;letter-spacing:.05em}
 .result .kv .v{font-family:'SF Mono',Consolas,monospace;font-size:.9rem;color:#cfe6d8;word-break:break-all;background:#0f1713;border:1px solid #24332a;border-radius:7px;padding:8px 10px;margin-top:3px;display:flex;justify-content:space-between;gap:8px;align-items:center}
 .copy{font:inherit;font-size:.72rem;border:1px solid #2c5c42;background:#123524;color:#cfe6d8;border-radius:5px;padding:3px 8px;cursor:pointer;flex:none}
 .warnbox{background:#3a2f10;color:#f0d79a;border-radius:8px;padding:9px 11px;font-size:.8rem;margin:12px 0}
 .tabs{display:flex;gap:8px;margin:4px 0 16px}
 .tab{font:inherit;font-size:.9rem;font-weight:700;border:1px solid #24332a;background:#17211b;color:#8fae9c;border-radius:8px;padding:8px 16px;cursor:pointer}
 .tab.on{background:#123524;color:#46d67e;border-color:#2c5c42}
 .opsbanner{border-radius:12px;padding:12px 16px;margin-bottom:14px;font-size:.92rem;line-height:1.5}
 .opsbanner a{font-weight:800;text-decoration:none;white-space:nowrap}
 .opsbanner.down{background:#3a1613;color:#ff9b8f;border:1px solid #6b2a22}
 .opsbanner.down a{color:#ffd0c8}
 .opsbanner.warn{background:#3a2f10;color:#f0c04a;border:1px solid #5c4a1a}
 .opsbanner.warn a{color:#ffe08a}
 .reqbadge{display:inline-block;background:#ff6a5c;color:#2a0f0c;font-size:.7rem;font-weight:800;border-radius:9999px;padding:0 7px;margin-left:7px;vertical-align:middle}
 .reqcard{background:#17211b;border:1px solid #24332a;border-radius:12px;padding:14px 16px;margin-bottom:10px}
 .reqcard.done{opacity:.55}
 .reqhead{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:baseline}
 .reqhead b{color:#eaf3ee;font-size:.98rem}
 .reqnum{color:#8fae9c;font-size:.85rem;font-variant-numeric:tabular-nums}
 .reqtime{color:#6f8a7b;font-size:.78rem;margin-left:auto}
 .reqmsg{color:#cfe0d5;font-size:.95rem;line-height:1.5;margin:8px 0 12px;white-space:pre-wrap}
 .reqacts{display:flex;gap:10px;align-items:center}
 .reqok{color:#46d67e;font-weight:700;font-size:.85rem}
 .sys{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-bottom:14px}
 .sys .c{background:#17211b;border:1px solid #24332a;border-radius:12px;padding:14px 16px;display:flex;align-items:center;gap:11px}
 .sys .c .big{font-size:1.5rem;line-height:1}
 .sys .c .l{font-size:.7rem;color:#8fae9c;text-transform:uppercase;letter-spacing:.05em}
 .sys .c .s{font-weight:700;font-size:.95rem}
 .ok{color:#46d67e}.down{color:#e2574c}.unk{color:#8fae9c}
 .jobs{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px}
 .job{font-size:.78rem;background:#17211b;border:1px solid #24332a;border-radius:9999px;padding:4px 11px;color:#9db8a8}
 .job.stale{border-color:#5c2c2c;color:#ff6a5c}
 .job.off{opacity:.55}
 .traf{display:flex;align-items:flex-end;gap:3px;height:96px;background:#17211b;border:1px solid #24332a;border-radius:12px;padding:12px}
 .bar{flex:1;display:flex;flex-direction:column-reverse;min-width:6px}
 .bar .s{background:#2f8f52}.bar .f{background:#e2574c}
 .alertbox{background:#17211b;border:1px solid #24332a;border-radius:12px;margin-bottom:16px;overflow:hidden}
 .al{display:flex;gap:10px;align-items:flex-start;padding:10px 13px;border-bottom:1px solid #223029}
 .al:last-child{border-bottom:0}
 .al .sev{font-size:.64rem;font-weight:700;padding:2px 8px;border-radius:9999px;text-transform:uppercase;flex:none;margin-top:1px}
 .al .sev.critical{background:#3a1613;color:#ff6a5c}.al .sev.warn{background:#3a2f10;color:#f0b849}.al .sev.info{background:#123049;color:#5fb0e6}
 .al .t{font-weight:600}.al .b{color:#8fae9c;font-size:.85rem;margin-top:2px}
 .al .age{color:#7c9787;font-size:.78rem;margin-left:auto;flex:none}
 .allclear{color:#46d67e;padding:18px;text-align:center;font-weight:600}
 .sect{font-size:.74rem;color:#8fae9c;text-transform:uppercase;letter-spacing:.06em;margin:6px 2px 8px}
 /* Pairing code - the hero of onboarding. Big enough to read aloud over a phone. */
 .code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:2.3rem;letter-spacing:.16em;
   font-weight:700;color:#8ef0b0;background:#0f1a13;border:1px solid #2f8f52;border-radius:14px;
   padding:18px 10px;text-align:center;margin:12px 0 6px;user-select:all}
 .codehint{color:#8fae9c;font-size:.82rem;text-align:center;margin-bottom:14px}
 .steps{background:#17211b;border:1px solid #24332a;border-radius:12px;padding:14px 16px;margin-bottom:14px}
 .steps ol{margin:0;padding-left:20px} .steps li{margin:5px 0;color:#cfe3d6}
 details.adv{margin-top:6px;border-top:1px solid #223029;padding-top:10px}
 details.adv summary{cursor:pointer;color:#8fae9c;font-size:.82rem}
 .statuspill{margin-left:12px;font-size:.7rem;font-weight:800;padding:3px 11px;border-radius:9999px;text-transform:uppercase;letter-spacing:.05em;vertical-align:middle;cursor:pointer}
 .statuspill.ok{background:#123524;color:#46d67e}
 .statuspill.warn{background:#3a2f10;color:#f0b849}
 .statuspill.bad{background:#3a1613;color:#ff6a5c}
 .tbar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:0 0 10px}
 .tf{font:inherit;font-size:.86rem;background:#0f1713;color:#e8efe9;border:1px solid #2c5c42;border-radius:8px;padding:7px 11px;min-width:220px;flex:1;max-width:340px}
 .tf::placeholder{color:#6f8a7b}
 .tfck{display:inline-flex;align-items:center;gap:6px;color:#8fae9c;font-size:.84rem;cursor:pointer;user-select:none}
 .tfck input{accent-color:#2f8f52}
 .tfcount{color:#6f8a7b;font-size:.8rem;margin-left:auto}
</style></head><body>
<div id="walink" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,.45);align-items:center;justify-content:center;z-index:50">
  <div style="background:#fff;border:1px solid #EAEAEA;border-radius:12px;padding:26px;max-width:380px;text-align:center">
    <h3 style="margin:0 0 4px;letter-spacing:-.02em">Bot WhatsApp</h3>
    <div class="muted" style="margin-bottom:12px">The ASVA number that sends owner digests and replies.</div>
    <div id="wabody"><p class="muted">Loading&hellip;</p></div>
    <div style="margin-top:16px;display:flex;gap:8px;justify-content:center">
      <button id="warelink" onclick="doWaRelink()">Re-link (fresh QR)</button>
      <button onclick="closeWaLink()">Close</button>
    </div>
  </div>
</div>
<div class="top">
  <h1>ASVA Command Center<span id="statuspill" class="statuspill ok" onclick="showTab('health')" title="Jump to Health">checking...</span></h1>
  <div class="meta"><button class="add" onclick="openAdd()">+ Add business</button>
   <button class="add" style="background:transparent;border:1px solid #2c5c42;color:#9ab" onclick="signOut()">Sign out</button>
    &nbsp;&nbsp;<span id="clock"></span> &middot; server v<span id="sv"></span></div>
</div>
<div id="opsbanner" class="opsbanner" style="display:none"></div>
<div id="pilotbar" style="display:none;background:#123524;color:#8fe0af;border:1px solid #1e5a3a;border-radius:10px;padding:10px 14px;margin-bottom:14px;font-size:.9rem"></div>

<div id="asstbar" style="display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;background:#0f1512;border:1px solid #2c4536;border-radius:10px;padding:11px 14px;margin-bottom:14px;font-size:.9rem">
  <div>
    <b style="color:#dfe8e2">ASVA assistant</b>
    <span id="asststate" style="margin-left:8px;color:#9fb7a6">loading...</span>
    <div style="color:#7d9488;font-size:.8rem;margin-top:2px">Auto-reply to new leads on the bot number. Owner commands (LIST, BILL...) always work. Pitches once, then hands over on YES for 12h.</div>
  </div>
  <div style="display:flex;gap:8px;align-items:center">
    <span id="asstleads" style="color:#7d9488;font-size:.82rem"></span>
    <button id="assttgl" onclick="toggleAssistant()" style="background:#0a7d33;color:#fff;border:0;border-radius:8px;padding:8px 16px;cursor:pointer;font:inherit">...</button>
  </div>
</div>

<div class="modal" id="addModal">
 <div class="card" id="addCard">
  <button class="x" onclick="closeAdd()">&times;</button>
  <h3>Onboard a shop</h3>
  <p class="sub">Creates the business, its licence key and a private agent token.</p>
  <div class="fld"><label>Shop / business name</label><input id="f_biz" placeholder="Business name"></div>
  <div class="fld"><label>Owner name</label><input id="f_owner" placeholder="Owner"></div>
  <div class="fld"><label>WhatsApp number (10-digit)</label><input id="f_wa" inputmode="numeric" placeholder="9876543210"></div>
  <div class="row2">
   <div class="fld"><label>Plan</label><select id="f_plan"></select></div>
   <div class="fld"><label>Paid months (0 = free trial)</label><input id="f_months" type="number" min="0" max="60" value="0"></div>
  </div>
  <div class="err" id="addErr"></div>
  <button class="go" id="addGo" onclick="doAdd()">Create business</button>
 </div>
 <div class="card result" id="addResult" style="display:none">
  <button class="x" onclick="closeAdd()">&times;</button>
  <h3>Shop created</h3>
  <p class="sub" id="r_name"></p>
  <div class="code" id="r_code"></div>
  <div class="codehint">Read this code to the shop over the phone. Valid <span id="r_codeexp">24 hours</span>, one use only.</div>
  <div class="steps"><ol>
    <li>They open <b>tryasva.com</b> and click <b>Download</b>.</li>
    <li>They run the installer and type this code.</li>
    <li>They pick their Tally company and scan their own WhatsApp.</li>
  </ol></div>
  <div class="kv"><div class="l">Licence key (for support)</div><div class="v"><span id="r_lk"></span><button class="copy" onclick="cp('r_lk')">Copy</button></div></div>
  <details class="adv"><summary>Advanced: manual setup (old flow)</summary>
    <div class="kv"><div class="l">Agent token (secret)</div><div class="v"><span id="r_tok"></span><button class="copy" onclick="cp('r_tok')">Copy</button></div></div>
    <div class="kv"><div class="l">Shop config.json</div><div class="v"><span id="r_cfg"></span><button class="copy" onclick="cp('r_cfg')">Copy</button></div></div>
  </details>
  <div id="a_sendmsg" style="color:#7fe0a6;font-size:.85rem;min-height:16px;margin:6px 0 8px">Sent to the owner on WhatsApp automatically. Use the button to re-send.</div>
  <button class="go" style="background:#123524;border:1px solid #2c5c42;color:#cfe6d8;margin-bottom:8px" onclick="sendCodeWA(ADD_BID,'a_sendmsg')">Re-send code to owner on WhatsApp</button>
  <button class="go" onclick="closeAdd()">Done</button>
 </div>
</div>

<div class="modal" id="pairModal">
 <div class="card">
  <button class="x" onclick="closePair()">&times;</button>
  <h3>Pairing code</h3>
  <p class="sub" id="p_name"></p>
  <div class="code" id="p_code"></div>
  <div class="codehint">Valid 24 hours, one use only.</div>
  <div class="steps"><ol>
    <li>Install ASVA on that shop's laptop (or reinstall over the old one).</li>
    <li>Type this code when it asks.</li>
    <li>It reconnects to <b>this same business</b>, so every reminder and setting is kept.</li>
  </ol></div>
  <div id="p_sendmsg" style="color:#7fe0a6;font-size:.85rem;min-height:16px;margin:2px 0 8px"></div>
  <button class="go" style="background:#123524;border:1px solid #2c5c42;color:#cfe6d8;margin-bottom:8px" onclick="sendCodeWA(PAIR_BID,'p_sendmsg')">Send code to owner on WhatsApp</button>
  <button class="go" onclick="closePair()">Done</button>
 </div>
</div>
<div class="wrap">
  <div id="msg"></div>
  <div class="tabs">
    <button class="tab on" id="tabH" onclick="showTab('health')">Health</button>
    <button class="tab" id="tabS" onclick="showTab('subs')">Subscriptions</button>
    <button class="tab" id="tabR" onclick="showTab('requests')">Requests<span id="reqbadge" class="reqbadge" style="display:none"></span></button>
  </div>

  <div id="tab_health">
    <div class="sys" id="sys"></div>
    <div class="jobs" id="jobs"></div>
    <div class="kpis" id="hkpis"></div>
    <div class="sect">Needs attention</div>
    <div class="alertbox" id="alerts"></div>
    <details class="help" style="margin:8px 0 4px;font-size:.86rem">
      <summary style="cursor:pointer;color:#8fb7a0;user-select:none">What do these mean, and how do I fix them?</summary>
      <ul style="margin:8px 0 0;padding-left:18px;line-height:1.7;color:#a8b3ad">
        <li><b>Agent offline</b> &mdash; that shop's laptop is off or has no internet. Nothing sends until it is back on. Ask them to open ASVA and check WiFi.</li>
        <li><b>WhatsApp disconnected</b> &mdash; the shop's WhatsApp lost its link. They re-scan the QR in ASVA (WhatsApp Setup) on the shop laptop.</li>
        <li><b>Messages stuck in queue</b> &mdash; sends are waiting because that shop's WhatsApp or laptop is down; they go out on their own once it is back.</li>
        <li><b>Scheduler job stopped</b> &mdash; a background job on THIS host has not run in a while (usually right after a restart). If it stays red for long, restart the backend on the host (<code>sudo systemctl restart asva-backend</code>).</li>
        <li><b>Version older than server</b> &mdash; that shop is on an older app build; it updates itself the next time they open ASVA. Nothing to do.</li>
      </ul>
    </details>
    <div class="sect">Traffic - 14 days (green sent / red failed)</div>
    <div class="traf" id="traf"></div>
    <div class="sect" style="margin-top:16px">Per shop, today</div>
    <div class="tbar">
      <input id="hfilter" class="tf" placeholder="Search shop by name..." oninput="applyHFilter()">
      <label class="tfck"><input type="checkbox" id="hprob" onchange="applyHFilter()"> Problems only</label>
      <span class="tfcount" id="hcount"></span>
    </div>
    <div class="tablewrap"><table>
      <thead><tr><th>Shop</th><th>Status</th><th>Agent</th><th>Version</th><th>WhatsApp</th><th>Runs on</th>
        <th class="num">Sent</th><th class="num">Failed</th><th class="num">Blocked</th>
        <th class="num">Queued</th><th>Last seen</th></tr></thead>
      <tbody id="hrows"></tbody>
    </table></div>
    <div class="muted" style="margin-top:10px">Refreshes every 30s. The watchdog also emails you the moment something critical drops.</div>
  </div>

  <div id="tab_subs" style="display:none">
  <div class="kpis" id="kpis"></div>
  <div class="tbar">
    <input id="sfilter" class="tf" placeholder="Search business by name..." oninput="applySFilter()">
    <label class="tfck"><input type="checkbox" id="sprob" onchange="applySFilter()"> Problems only</label>
    <span class="tfcount" id="scount"></span>
  </div>
  <div class="tablewrap"><table>
   <thead><tr>
     <th>Business</th><th>Status</th><th>Plan</th><th>Expiry</th><th class="num">Days</th>
     <th>Last seen</th><th>Version</th><th class="num">Msgs (mo)</th><th class="num">Fail (today)</th>
     <th>Billing</th><th>Cut off</th><th>Pair</th><th>Delete</th>
   </tr></thead>
   <tbody id="rows"></tbody>
  </table></div>
  <div class="muted" style="margin-top:10px">Auto-refreshes every 30s. "Days" is time to expiry (negative = past). Online = agent seen in the last 5 min.</div>
  </div>

  <div id="tab_requests" style="display:none">
    <div class="sect">Owner requests (sent via TEAM on WhatsApp)</div>
    <div id="reqlist"><div class="muted">Loading...</div></div>
    <div class="muted" style="margin-top:10px">Every message an owner sends with TEAM/SUPPORT lands here. Reply to them on WhatsApp, then mark it resolved.</div>
  </div>
</div>
<script>
const KEY = __ASVA_OPS_KEY__;   // served only to a signed-in device
const inr = n => (n||0).toLocaleString('en-IN');
function esc(s){return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;');}
const PLANS=['starter','growth','pro','max'], PLABEL={starter:'Lite',growth:'Collect',pro:'Recover',max:'Custom'};
let PUBLIC_URL='';
let PAIR_BID='', ADD_BID='';
// Send the drafted welcome + setup code to the owner on WhatsApp (bot number).
async function sendCodeWA(bid, msgId){
  const m=msgId&&document.getElementById(msgId);
  if(!bid){ if(m)m.textContent='No shop selected.'; return; }
  if(m)m.textContent='Sending on WhatsApp...';
  const x=await post('/ops/send-code',{admin_key:KEY,business_id:bid});
  if(m)m.textContent = x.ok
    ? ('Sent to '+(x.j.sent_to||'the owner')+' on WhatsApp.')
    : ('Could not send: '+((x.j&&x.j.detail)||'is the bot connected? try again'));
}

// A failed data/health fetch is one of two things. A 401/403 means the operator key
// went stale (a redeploy rotates it), so bounce to the key screen where a single
// re-entry fixes it - not the old dead-end "reload with the key" that just kept
// failing. Anything else is a transient blip the 30s auto-refresh clears on its own.
function fetchFailed(r,label){
  if(r.status===401||r.status===403){ location.href='/ops'; return; }
  document.getElementById('msg').textContent=(label||'Data')+' is slow right now. Retrying...';
}

async function load(){
  try{
    const r = await fetch('/ops/data');
    if(!r.ok){ fetchFailed(r,'Command Center'); return; }
    const d = await r.json();
    PUBLIC_URL = d.public_url || '';
    document.getElementById('sv').textContent = d.server_version;
    const pilot = document.getElementById('pilotbar');
    if(d.free_pilot_until){ pilot.style.display='block';
      pilot.textContent='Free pilot is ON - every business is Pro and active until '+d.free_pilot_until+' (no suspension, no limits, no renewal nagging). Change it with FREE_PILOT_UNTIL in the server config.'; }
    else { pilot.style.display='none'; }
    const t = d.totals;
    // State-aware colours: a number only turns green/amber/red when that is the
    // TRUTH (0 online is red, not a reassuring green).
    const shops=t.businesses||0, on=t.online||0;
    const onlineCls = shops===0?'':(on===0?'bad':(on<shops?'warn':'good'));
    const K=[['businesses','Businesses',''],['online','Online',onlineCls],
      ['active','Active','good'],['grace','Grace',t.grace?'warn':''],['suspended','Suspended',t.suspended?'bad':''],
      ['messages_month','Messages (mo)',''],['failed_today','Failed (today)', t.failed_today?'bad':''],
      ['outdated','Outdated',t.outdated?'warn':''],
      ['needs_reinstall','Reinstall', t.needs_reinstall?'bad':'']];
    // Money first: what is coming in, what has to be collected this week, and
    // how many shops are still on the house.
    const MONEY='<div class="kpi good"><div class="n">&#8377;'+inr(t.mrr)+'</div><div class="l">Monthly, paying</div></div>'
      +'<div class="kpi '+(t.renew_7?'warn':'')+'"><div class="n">'+inr(t.renew_7)+'</div><div class="l">Renew in 7 days</div></div>'
      +'<div class="kpi"><div class="n">'+inr(t.trials)+'</div><div class="l">On free trial</div></div>';
    document.getElementById('kpis').innerHTML = MONEY + K.map(k=>
      '<div class="kpi '+(k[2])+'"><div class="n">'+inr(t[k[0]])+'</div><div class="l">'+k[1]+'</div></div>').join('');
    document.getElementById('rows').innerHTML = d.businesses.map(rowHtml).join('') ||
      '<tr><td colspan="13" class="muted" style="padding:22px">No businesses yet.</td></tr>';
    applySFilter();
    renderIssues(d.open_alerts||[]);
  }catch(e){
    // A thrown fetch = the ASVA server is unreachable (backend down / restarting).
    showBanner('down','Cannot reach the ASVA server. The backend may be down or restarting. It retries automatically.');
    document.getElementById('msg').textContent='Could not load. Retrying...';
  }
}
// Top banner: the one place the operator sees "something is wrong" on any tab.
function showBanner(kind, html){
  const b=document.getElementById('opsbanner'); if(!b)return;
  b.className='opsbanner '+kind; b.innerHTML=html; b.style.display='block';
}
function hideBanner(){const b=document.getElementById('opsbanner'); if(b)b.style.display='none';}
function setStatusPill(nc,nw){
  const p=document.getElementById('statuspill'); if(!p)return;
  if(nc){ p.className='statuspill bad'; p.textContent=nc+' problem'+(nc>1?'s':''); }
  else if(nw){ p.className='statuspill warn'; p.textContent=nw+' to check'; }
  else { p.className='statuspill ok'; p.textContent='All normal'; }
}
// Filter a per-shop table by name + a "problems only" toggle. Re-applied after
// every 30s re-render so the operator's focus is never lost. Rows carry
// data-name / data-prob; the empty-state row (no data-name) is left untouched.
function _filterTable(rowsSel, inputId, ckId, countId){
  const qi=document.getElementById(inputId), ci=document.getElementById(ckId);
  if(!qi)return;
  const q=(qi.value||'').toLowerCase().trim(), prob=ci&&ci.checked;
  let shown=0,total=0;
  document.querySelectorAll(rowsSel+' tr').forEach(function(tr){
    if(!tr.hasAttribute('data-name'))return;
    total++;
    const name=tr.getAttribute('data-name')||'';
    const isprob=tr.getAttribute('data-prob')==='1';
    const show=(!q||name.indexOf(q)>-1)&&(!prob||isprob);
    tr.style.display=show?'':'none'; if(show)shown++;
  });
  const c=document.getElementById(countId);
  if(c)c.textContent=(q||prob)?(shown+' of '+total+' shown'):'';
}
function applyHFilter(){ _filterTable('#hrows','hfilter','hprob','hcount'); }

async function toServer(id,name){
  if(!confirm('Move "'+name+'" WhatsApp onto the ASVA server?\n\nA session starts here within a minute. Nothing changes for them until the owner scans the code in their ASVA WhatsApp page - sending keeps working as it does now until then.'))return;
  const x=await post('/ops/wa-server',{business_id:id});
  flash(x.ok?('Port '+x.j.port+' reserved. '+x.j.next):(x.j.detail||'Could not reserve'));
  loadHealth();
}
function applySFilter(){ _filterTable('#rows','sfilter','sprob','scount'); }
function renderIssues(alerts){
  const crit=alerts.filter(a=>a.severity==='critical');
  const warn=alerts.filter(a=>a.severity!=='critical');
  setStatusPill(crit.length, warn.length);
  if(!alerts.length){ hideBanner(); return; }
  const titles=alerts.slice(0,4).map(a=>esc(a.title)).join(' &middot; ');
  const more=alerts.length>4?(' +'+(alerts.length-4)+' more'):'';
  const head=crit.length?('&#9888; '+crit.length+' problem'+(crit.length>1?'s':'')+' need attention')
                        :(warn.length+' thing'+(warn.length>1?'s':'')+' to check');
  showBanner(crit.length?'down':'warn',
    '<b>'+head+':</b> '+titles+more+' <a href="#" onclick="showTab(\'health\');return false">See Health &#8594;</a>');
}
function rowHtml(b){
  const days = (b.days_left==null)?'-':b.days_left;
  const verCls = b.needs_reinstall?'':(b.version_ok?'':'warnv');
  const verExtra = b.needs_reinstall?'<span class="rin" title="Too old to update itself - reinstall the latest from tryasva.com/download">reinstall</span>':'';
  const plopts = PLANS.map(p=>'<option value="'+p+'"'+(p===b.plan?' selected':'')+'>'+PLABEL[p]+'</option>').join('');
  const prob = (b.status!=='active') || (b.failed_today>0) || b.needs_reinstall || !b.online;
  return '<tr data-name="'+esc(b.name).toLowerCase()+'" data-prob="'+(prob?'1':'0')+'">'+
    '<td><div><span class="dot '+(b.online?'on':'off')+'"></span>'+esc(b.name)+'</div>'+
      '<div class="lk">'+esc(b.license_key)+'</div></td>'+
    '<td><span class="pill '+b.status+'">'+(b.on_trial?'trial':b.status)+'</span></td>'+
    '<td><select class="pl" onchange="setPlan(\''+b.id+'\',this.value)">'+plopts+'</select>'+
      '<div class="muted">&#8377;'+inr(b.price)+'</div></td>'+
    '<td>'+(b.expiry||'-')+'</td>'+
    '<td class="num">'+days+'</td>'+
    '<td>'+esc(b.last_seen_label)+'</td>'+
    '<td class="'+verCls+'">'+esc(b.version)+verExtra+'</td>'+
    '<td class="num">'+inr(b.messages_used)+' / '+inr(b.messages_limit)+'</td>'+
    '<td class="num">'+(b.failed_today||0)+'</td>'+
    '<td class="billcell">'+
      '<button class="btn" onclick="startTrial(\''+b.id+'\',\''+esc(b.name).replace(/\\/g,'')+'\')" title="Free trial on the full product, from today">Trial</button>'+
      '<button class="btn" onclick="renew(\''+b.id+'\',1)" title="Paid: add one month">+1 mo</button>'+
      '<button class="btn yr" onclick="renewYear(\''+b.id+'\',\''+esc(b.name).replace(/\\/g,'')+'\')" title="Paid: add twelve months">+1 yr</button>'+
      '<button class="btn" onclick="renewUntil(\''+b.id+'\')" title="Access until an exact date">Date</button>'+
      '<button class="btn" onclick="refill(\''+b.id+'\',\''+esc(b.name).replace(/\\/g,'')+'\')" title="Paid: voice commands, messages or extra salesmen">Refill</button></td>'+
    '<td><button class="btn sus" onclick="suspend(\''+b.id+'\',\''+esc(b.name).replace(/\\/g,'')+'\')">Suspend</button></td>'+
    '<td><button class="btn" onclick="pairCode(\''+b.id+'\',\''+esc(b.name).replace(/\\/g,'')+'\')">Get code</button></td>'+
    '<td><button class="btn del" onclick="delBiz(\''+b.id+'\',\''+esc(b.name).replace(/\\/g,'')+'\')" title="Erase this shop and ALL its data - irreversible">Delete</button></td>'+
  '</tr>';
}
async function signOut(){
  if(!confirm('Sign this device out of the Command Center?'))return;
  try{ await fetch('/ops/logout',{method:'POST'}); }catch(e){}
  location.href='/ops';
}
function flash(t){var m=document.getElementById('msg');m.textContent=t;setTimeout(()=>{if(m.textContent===t)m.textContent='';},4000);}
async function post(url,body){
  const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const j=await r.json().catch(()=>({})); return {ok:r.ok,j:j};
}
async function startTrial(id,name){
  if(!confirm('Start the free trial for "'+name+'" from today?\\n\\nThey get the full product (Recover) for 14 days, and the trial-end notice goes out on day 12 and day 14.'))return;
  const x=await post('/license/trial',{admin_key:KEY,business_id:id});
  flash(x.ok?('Trial running until '+x.j.until):(x.j.detail||'Could not start the trial')); load();
}
async function refill(id,name){
  const w=(prompt('What did "'+name+'" pay for?\\n\\nvoice = 2,500 voice commands\\nmessages = 1,000 WhatsApp messages\\nsalesman = salesmen beyond the plan','voice')||'').trim().toLowerCase();
  if(!w)return;
  const n=parseInt(prompt(w==='salesman'?'How many extra salesmen in all? (0 takes them away)':'How many packs?','1'),10);
  if(isNaN(n))return;
  const x=await post('/ops/addon',{admin_key:KEY,business_id:id,item:w,packs:n});
  flash(x.ok?('Added for '+name):(x.j.detail||'Could not add it')); load();
}
async function renewYear(id,name){
  if(!confirm('Renew "'+name+'" for a full year?\\n\\nTwelve months are added on top of whatever is left.'))return;
  const x=await post('/license/renew',{admin_key:KEY,business_id:id,months:12});
  flash(x.ok?('Renewed until '+x.j.renewed_until):(x.j.detail||'Renew failed')); load();
}
async function renew(id,months){
  const x=await post('/license/renew',{admin_key:KEY,business_id:id,months:months});
  flash(x.ok?('Renewed until '+x.j.renewed_until):(x.j.detail||'Renew failed')); load();
}
async function renewUntil(id){
  const d=prompt('Give this shop access until which date? (YYYY-MM-DD)','2026-09-30');
  if(!d)return;
  const pro=confirm('Also set them to the Pro tier? (OK = Pro, Cancel = keep current plan)');
  const body={admin_key:KEY,business_id:id,until:d.trim()}; if(pro)body.plan='pro';
  const x=await post('/license/renew-until',body);
  flash(x.ok?('Access set until '+x.j.until+(x.j.plan?(' ('+x.j.plan+')'):'')):(x.j.detail||'Failed')); load();
}
async function setPlan(id,plan){
  const x=await post('/license/set-plan',{admin_key:KEY,business_id:id,plan:plan});
  flash(x.ok?('Plan set to '+plan):(x.j.detail||'Plan change failed')); load();
}
async function suspend(id,name){
  if(!confirm('Suspend "'+name+'" now? Their sends stop immediately. Reversible with Renew.'))return;
  const x=await post('/license/suspend',{admin_key:KEY,business_id:id});
  flash(x.ok?'Suspended':(x.j.detail||'Suspend failed')); load();
}
// ── Delete a business entirely (DPDP delete-on-request) ────────────────────
// Wipes the shop and ALL its data - customers, bills, messages, receipts,
// usage, pairing codes. Irreversible. Two barriers: a warning, then the
// operator must retype the exact shop name (which the backend re-checks).
async function delBiz(id,name){
  if(!confirm('DELETE "'+name+'" and ERASE all its data?\n\nThis removes every customer, bill, message, receipt and setting for this shop. It cannot be undone. Suspend instead if you only want to pause them.'))return;
  const typed=prompt('This is permanent. To confirm, type the shop name exactly:\n\n'+name);
  if(typed==null)return;
  if(typed.trim()!==name.trim()){flash('Name did not match - nothing deleted.');return;}
  const x=await post('/ops/delete-business',{admin_key:KEY,business_id:id,confirm_name:typed.trim()});
  flash(x.ok?('Deleted "'+(x.j.deleted||name)+'" and all its data'):(x.j.detail||'Delete failed')); load();
}
// ── Pairing codes ─────────────────────────────────────────────────────────
// Re-pair an EXISTING shop onto a fresh install. The code binds to the same
// business_id, so its reminders and settings (which live in the DB) carry over
// untouched - this is the safe way to move a shop off an older install.
async function pairCode(id,name){
  const x=await post('/license/mint-code',{admin_key:KEY,business_id:id,ttl_hours:24});
  if(!x.ok){flash(x.j.detail||'Could not create a code');return;}
  PAIR_BID=id;
  document.getElementById('p_name').textContent=name;
  document.getElementById('p_code').textContent=x.j.code_display||x.j.code;
  document.getElementById('p_sendmsg').textContent='';
  document.getElementById('pairModal').classList.add('show');
}
function closePair(){document.getElementById('pairModal').classList.remove('show');}

// ── Add business ──────────────────────────────────────────────────────────
function openAdd(){
  document.getElementById('f_plan').innerHTML =
    PLANS.map(p=>'<option value="'+p+'">'+PLABEL[p]+'</option>').join('');
  document.getElementById('addErr').textContent='';
  ['f_biz','f_owner','f_wa'].forEach(id=>document.getElementById(id).value='');
  document.getElementById('f_months').value='0';
  document.getElementById('addCard').style.display='';
  document.getElementById('addResult').style.display='none';
  document.getElementById('addModal').classList.add('show');
  document.getElementById('f_biz').focus();
}
function closeAdd(){document.getElementById('addModal').classList.remove('show');}
async function doAdd(){
  const wa=document.getElementById('f_wa').value.replace(/\D/g,'');
  const body={admin_key:KEY,
    owner_name:document.getElementById('f_owner').value.trim(),
    business_name:document.getElementById('f_biz').value.trim(),
    whatsapp_number:wa,
    plan:document.getElementById('f_plan').value,
    months:(v=>Number.isFinite(v)&&v>=0?v:0)(parseFloat(document.getElementById('f_months').value))};
  if(!body.business_name){document.getElementById('addErr').textContent='Enter a shop name.';return;}
  if(wa.length<10){document.getElementById('addErr').textContent='Enter a 10-digit WhatsApp number.';return;}
  const btn=document.getElementById('addGo');btn.disabled=true;btn.textContent='Creating...';
  const x=await post('/license/create-business',body);
  btn.disabled=false;btn.textContent='Create business';
  if(!x.ok){document.getElementById('addErr').textContent=x.j.detail||'Could not create.';return;}
  ADD_BID=x.j.business_id||'';
  const cfg=JSON.stringify({
    backend_url:PUBLIC_URL||'https://tryasva.com',
    business_id:x.j.business_id,
    agent_token:x.j.agent_token,
    company_name:'YOUR TALLY COMPANY NAME',
    tally_host:'localhost',
    tally_port:9000,
    watch_interval_seconds:300,
    folder_poll_seconds:8,
    bill_pdf_dir:'C:\\ASVA\\bills'
  },null,2);
  document.getElementById('r_name').textContent=x.j.business_name+' - '+PLABEL[x.j.plan]+', paid till '+x.j.plan_expires_on;
  document.getElementById('r_code').textContent=x.j.pairing_code_display||x.j.pairing_code||'(code unavailable)';
  document.getElementById('r_lk').textContent=x.j.license_key;
  document.getElementById('r_tok').textContent=x.j.agent_token;
  document.getElementById('r_cfg').textContent=cfg;
  document.getElementById('addCard').style.display='none';
  document.getElementById('addResult').style.display='';
  load();
}
function cp(id){
  const t=document.getElementById(id).textContent;
  navigator.clipboard.writeText(t).then(()=>flash('Copied'),()=>flash('Copy failed - select manually'));
}
document.getElementById('addModal').addEventListener('click',function(e){if(e.target===this)closeAdd();});

// ── Health center ─────────────────────────────────────────────────────────
let TAB='health';
function showTab(t){TAB=t;
  document.getElementById('tab_health').style.display=(t==='health')?'':'none';
  document.getElementById('tab_subs').style.display=(t==='subs')?'':'none';
  document.getElementById('tab_requests').style.display=(t==='requests')?'':'none';
  document.getElementById('tabH').classList.toggle('on',t==='health');
  document.getElementById('tabS').classList.toggle('on',t==='subs');
  document.getElementById('tabR').classList.toggle('on',t==='requests');
  if(t==='health')loadHealth(); else if(t==='requests')loadSupport(); else load();
}
function fmtWhen(iso){try{var d=new Date(iso);return d.toLocaleString();}catch(e){return iso||'';}}
async function loadSupport(){
  var box=document.getElementById('reqlist');
  try{
    var r=await fetch('/ops/support');
    if(!r.ok){ fetchFailed(r,'Requests'); return; }
    var reqs=(await r.json()).requests||[];
    var open=reqs.filter(function(x){return x.status==='open';}).length;
    var badge=document.getElementById('reqbadge');
    if(open){ badge.style.display='inline-block'; badge.textContent=open; }
    else { badge.style.display='none'; }
    if(!reqs.length){ box.innerHTML='<div class="muted">No requests yet. When an owner sends TEAM &lt;message&gt; on WhatsApp, it shows here.</div>'; return; }
    box.innerHTML=reqs.map(function(q){
      var done=q.status==='resolved';
      return '<div class="reqcard'+(done?' done':'')+'">'+
        '<div class="reqhead"><b>'+esc(q.business_name||'Unknown shop')+'</b>'+
          '<span class="reqnum">'+esc(q.from_number||'')+'</span>'+
          '<span class="reqtime">'+esc(fmtWhen(q.created_at))+'</span></div>'+
        '<div class="reqmsg">'+esc(q.message||'')+'</div>'+
        '<div class="reqacts">'+
          (done ? '<span class="reqok">Resolved</span><button class="btn" onclick="reopenReq(\''+q.id+'\')">Reopen</button>'
                : '<button class="btn" onclick="resolveReq(\''+q.id+'\')">Mark resolved</button>')+
        '</div></div>';
    }).join('');
  }catch(e){ box.innerHTML='<div class="muted">Could not load requests.</div>'; }
}
async function resolveReq(id){
  await post('/ops/support/resolve',{admin_key:KEY,id:id,status:'resolved'}); loadSupport();
}
async function reopenReq(id){
  await post('/ops/support/resolve',{admin_key:KEY,id:id,status:'open'}); loadSupport();
}
function ago(m){if(m==null)return '-';if(m>=1e8)return 'never';if(m<1)return 'now';if(m<60)return m+'m';var h=Math.floor(m/60);if(h<24)return h+'h';return Math.floor(h/24)+'d';}
function minsSince(iso){try{return Math.floor((Date.now()-new Date(iso).getTime())/60000);}catch(e){return null;}}
function sysCard(icon,label,state,cls){return '<div class="c"><div class="big '+cls+'">'+icon+'</div><div><div class="l">'+label+'</div><div class="s '+cls+'">'+esc(state)+'</div></div></div>';}
async function loadHealth(){
  try{
    const r=await fetch('/ops/health');
    if(!r.ok){ fetchFailed(r,'Health'); return; }
    const d=await r.json();
    const sy=d.system||{}, bw=sy.bot_wa||{};
    const bot = !bw.configured ? ['not set','unk'] : (bw.ok ? ['Connected','ok'] : ['DOWN','down']);
    const em = sy.email ? ['On','ok'] : ['Off','unk'];
    document.getElementById('sys').innerHTML =
      sysCard('●','Server','Up','ok')+
      sysCard('●','Database','Up','ok')+
      sysCard('●','Bot WhatsApp',bot[0],bot[1])+
      sysCard('✉','Email alerts',em[0],em[1]);
    document.getElementById('jobs').innerHTML=(d.jobs||[]).map(j=>{
      var off = (j.enabled===false);
      var cls = j.stale?' stale':(off?' off':'');
      var tail = j.stale?' (stalled)':(off?' (off here)':'');
      return '<span class="job'+cls+'">'+esc(j.name)+' · '+ago(j.mins_ago)+tail+'</span>';
    }).join('')
      || '<span class="muted">No job runs recorded yet.</span>';
    const t=d.totals||{};
    const shops=t.businesses||0, on=t.online||0;
    const onlineCls = shops===0?'':(on===0?'bad':(on<shops?'warn':'good'));
    const K=[['businesses','Shops',''],['online','Online',onlineCls],
      ['sent_today','Sent today',''],['failed_today','Failed today',t.failed_today?'bad':'good'],
      ['blocked_today','Blocked',t.blocked_today?'warn':''],['queued_now','Queued now',t.queued_now?'warn':'']];
    const open=(d.alerts&&d.alerts.open)||[];
    renderIssues(open);   // keep the top banner fresh on the Health tab too
    // Bot WhatsApp down is a critical, host-level outage - surface it explicitly
    // (bw is the bot_wa status already read above in this function).
    if(bw && bw.configured && bw.ok===false){ showBanner('down','<b>&#9888; ASVA bot WhatsApp is disconnected.</b> Owner digests, alerts and replies are down. <a href="#" onclick="openWaLink();return false"><b>Re-link now &#8594;</b></a> <a href="#" onclick="showTab(\'health\');return false">See Health &#8594;</a>'); }
    let kpi=K.map(k=>'<div class="kpi '+k[2]+'"><div class="n">'+inr(t[k[0]]||0)+'</div><div class="l">'+k[1]+'</div></div>').join('');
    kpi+='<div class="kpi '+((t.wa_down||0)?'bad':'good')+'"><div class="n">'+inr(t.wa_down||0)+'</div><div class="l">WhatsApp down</div></div>';
    kpi+='<div class="kpi '+(open.length?'bad':'good')+'"><div class="n">'+open.length+'</div><div class="l">Open alerts</div></div>';
    document.getElementById('hkpis').innerHTML=kpi;
    document.getElementById('alerts').innerHTML = open.length ? open.map(a=>
      '<div class="al"><span class="sev '+esc(a.severity)+'">'+esc(a.severity)+'</span>'+
      '<div><div class="t">'+esc(a.title)+'</div>'+(a.body?'<div class="b">'+esc(a.body)+'</div>':'')+'</div>'+
      '<span class="age">'+ago(minsSince(a.created_at))+'</span></div>').join('')
      : '<div class="allclear">All clear. Nothing needs attention.</div>';
    const tr=d.traffic||[]; const mx=Math.max(1,...tr.map(x=>x.sent+x.failed));
    document.getElementById('traf').innerHTML=tr.map(x=>
      '<div class="bar" title="'+x.date+': '+x.sent+' sent, '+x.failed+' failed">'+
      '<div class="s" style="height:'+Math.round(72*x.sent/mx)+'px"></div>'+
      '<div class="f" style="height:'+Math.round(72*x.failed/mx)+'px"></div></div>').join('');
    document.getElementById('hrows').innerHTML=(d.businesses||[]).map(b=>{
      const wa=(b.wa_ready===true)?'<span class="dot on"></span>on'
        :(b.wa_ready===false)?'<span class="dot" style="background:#e2574c;display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px"></span>down'
        :'<span class="dot off"></span>?';
      const vcur=(b.version&&b.version!=='-'&&b.version===d.server_version);
      const vcell=(!b.version||b.version==='-')?'<span class="muted">not reported</span>'
        :('<span'+(vcur?'':' class="warnv" title="Older than the server build - the shop will update when it next opens ASVA"')+'>'+esc(b.version)+'</span>');
      // Laptop transport only delivers while the shop's own computer is awake
      // and linked. It is the reason the first twelve shops' queues expired, so
      // it is shown as a problem with a one-click fix, not as a neutral fact.
      const onServer = b.wa_transport==='server';
      const trans = onServer ? '<span class="muted">server</span>'
        : '<span class="warnv" title="Only sends while the shop computer is on and linked">laptop</span>'
          +' <button class="btn" style="padding:2px 7px;font-size:.82em" onclick="toServer(\''+b.id+'\',\''+esc(b.name).replace(/\\/g,'')+'\')">Move</button>';
      const prob = !b.online || b.wa_ready===false || (b.failed_today>0) || (b.queued>0) || (b.status && b.status!=='active') || !!b.setup_problem || !onServer;
      // A shop can be online, current and sending, yet importing ZERO customers.
      // Flag it on the NAME so it cannot be mistaken for a healthy row.
      const setup = b.setup_problem
        ? '<div class="warnv" style="font-size:.85em;margin-top:2px" title="'+esc(b.setup_problem)+'">&#9888; no customers importing</div>' : '';
      return '<tr data-name="'+esc(b.name).toLowerCase()+'" data-prob="'+(prob?'1':'0')+'"><td>'+esc(b.name)+setup+'</td>'+
        '<td><span class="pill '+b.status+'">'+b.status+'</span></td>'+
        '<td><span class="dot '+(b.online?'on':'off')+'"></span>'+(b.online?'online':'offline')+'</td>'+
        '<td>'+vcell+'</td>'+
        '<td>'+wa+'</td>'+
        '<td>'+trans+'</td>'+
        '<td class="num">'+inr(b.sent_today)+'</td>'+
        '<td class="num '+(b.failed_today?'warnv':'')+'">'+inr(b.failed_today)+'</td>'+
        '<td class="num">'+inr(b.blocked_today)+'</td>'+
        '<td class="num '+(b.queued?'warnv':'')+'">'+inr(b.queued)+'</td>'+
        '<td>'+ago(b.last_seen_min)+'</td></tr>';
    }).join('') || '<tr><td colspan="11" class="muted" style="padding:22px">No shops yet.</td></tr>';
    applyHFilter();
  }catch(e){
    showBanner('down','Cannot reach the ASVA server. The backend may be down or restarting. It retries automatically.');
    document.getElementById('msg').textContent='Could not load health. Retrying...';
  }
}

let ASST_ON = true;
async function loadAssistant(){
  try{
    const r = await fetch('/ops/assistant');
    if(!r.ok) return;
    const d = await r.json();
    ASST_ON = !!d.enabled;
    const now = Date.now();
    const active = (d.leads||[]).filter(l=>l.handover_until && new Date(l.handover_until).getTime()>now).length;
    document.getElementById('asststate').innerHTML = ASST_ON
      ? '<span style="color:#7fe0a6">ON</span> - auto-replying to new leads'
      : '<span style="color:#e0a06a">OFF</span> - you are handling leads by hand';
    document.getElementById('asstleads').textContent =
      (d.leads||[]).length + ' leads' + (active? (' - '+active+' in hand-over'):'');
    const b=document.getElementById('assttgl');
    b.textContent = ASST_ON ? 'Turn OFF' : 'Turn ON';
    b.style.background = ASST_ON ? '#7a3a2a' : '#0a7d33';
  }catch(e){}
}
async function toggleAssistant(){
  const b=document.getElementById('assttgl'); b.disabled=true;
  try{ await post('/ops/assistant/toggle',{admin_key:KEY,enabled:!ASST_ON}); }catch(e){}
  b.disabled=false; loadAssistant();
}

setInterval(()=>{document.getElementById('clock').textContent=new Date().toLocaleTimeString();},1000);
showTab('health');
loadAssistant();
setInterval(loadAssistant, 30000);
loadSupport();   // populate the Requests badge on boot, whatever tab is open
setInterval(()=>{ if(TAB==='health') loadHealth(); else if(TAB==='requests') loadSupport(); else load(); }, 30000);
setInterval(loadSupport, 60000);   // keep the pending-requests badge fresh on any tab

// -- Bot WhatsApp re-link ------------------------------------------------
// wa_service is localhost-only and key-protected now, so its /qr page cannot
// be opened in a browser. Re-link here with the operator key this page
// already holds - no second secret to look up when the bot drops.
let WA_POLL = null;
function openWaLink(){
  document.getElementById('walink').style.display='flex';
  pollWa(); WA_POLL = setInterval(pollWa, 4000);
}
function closeWaLink(){
  document.getElementById('walink').style.display='none';
  if(WA_POLL){ clearInterval(WA_POLL); WA_POLL=null; }
}
async function pollWa(){
  const box = document.getElementById('wabody');
  try{
    const r = await fetch('/ops/wa-qr');
    if(!r.ok) throw new Error('http '+r.status);
    const d = await r.json();
    if(!d.reachable){
      box.innerHTML = '<p class="bad">The bot WhatsApp service is not reachable on this host.</p>'
        + '<p class="muted">Check that asva-bot is running, then try again.</p>';
    } else if(d.ready){
      box.innerHTML = '<p class="good" style="font-size:1.1em"><b>Connected.</b></p>'
        + '<p class="muted">Owner digests, alerts and replies are working.</p>';
    } else if(d.qr){
      box.innerHTML = '<p>Scan with the phone holding the ASVA number '
        + '(WhatsApp &rarr; Linked devices &rarr; Link a device):</p>'
        + '<img src="'+d.qr+'" width="260" height="260" alt="Pairing QR">'
        + '<p class="muted">The code refreshes itself. This box updates on its own.</p>';
    } else {
      box.innerHTML = '<p class="muted">Waiting for a fresh QR&hellip;</p>';
    }
  }catch(e){
    box.innerHTML = '<p class="bad">Could not read the link state.</p>';
  }
}
async function doWaRelink(){
  if(!confirm('Log the ASVA number out and start a fresh link?')) return;
  const b = document.getElementById('warelink');
  b.disabled = true; b.textContent = 'Working...';
  try{
    const r = await fetch('/ops/wa-relink', {method:'POST'});
    if(!r.ok) throw new Error('http '+r.status);
    document.getElementById('wabody').innerHTML = '<p class="muted">Logged out. A fresh QR is coming&hellip;</p>';
  }catch(e){ alert('Could not re-link. Check that asva-bot is running.'); }
  b.disabled = false; b.textContent = 'Re-link (fresh QR)';
}
</script></body></html>"""
