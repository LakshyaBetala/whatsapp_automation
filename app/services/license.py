"""License + heartbeat - the server-authoritative subscription answer.

The installed client (Tally agent + desktop app) is a thin pipe. It calls
``POST /license/heartbeat`` periodically and OBEYS whatever the server returns:
plan, expiry, remaining messages, debtor cap, feature flags, and update info.
The real enforcement still lives server-side (whatsapp.send_message blocks a
suspended business's sends) - the heartbeat just lets the client show the right
state and stop wasting effort. Never trust the client.

``build_heartbeat`` is the single place that assembles that answer, so the
dashboard, the agent, and any future ops view all agree on one truth.
"""
from __future__ import annotations

import datetime as _dt
import logging
import secrets
from typing import Optional

from app.config import settings
from app.models import PLAN_LABELS, PLAN_LIMITS, PRICE_MONTHLY, Plan, plan_limits, recommend_plan
from app.services import festivals, i18n, plans
from app.services import subscription as subs

log = logging.getLogger(__name__)


def generate_license_key() -> str:
    """A short, human-readable licence identity, e.g. 'ASVA-3B6A-CA12-9F0E'.
    Shown to the owner and used for support; NOT a secret (agent_token is)."""
    raw = secrets.token_hex(6).upper()  # 12 hex chars
    return "ASVA-" + "-".join(raw[i:i + 4] for i in range(0, 12, 4))


def generate_agent_token() -> str:
    """The per-shop SECRET the thin client uses to authenticate to the server
    (heartbeat + Tally push). Unlike the licence key, this must stay private -
    it lives only in the shop's config.json, never in a browser."""
    return secrets.token_urlsafe(24)


def normalize_wa_number(raw: str) -> str:
    """A 10-digit Indian mobile -> E.164-without-plus (91XXXXXXXXXX), the shape
    the businesses table stores. Tolerates +, spaces, a leading 0 or 91."""
    digits = "".join(c for c in str(raw or "") if c.isdigit())
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        digits = "91" + digits
    return digits


def create_business(db, *, owner_name: str, whatsapp_number: str,
                    business_name: Optional[str] = None, plan: str = "starter",
                    months: float = 1, today: Optional[_dt.date] = None,
                    reserve_wa: bool = True) -> dict:
    """Onboard a new shop from the Command Center: insert the business row and
    mint its agent_token + licence key + first cycle. months=0 is the free
    trial: full features (Recover) for settings.trial_days; the trial-end
    notice then names the plan the shop's debtor count needs. months=N>0 is
    N paid 30-day cycles on `plan`. Returns the created row (including the
    secret agent_token, shown ONCE to the operator so it can be dropped into the
    new shop's config.json).

    Raises ValueError for bad input; lets a DB unique-violation propagate so the
    caller can turn a duplicate WhatsApp number into a clean 409."""
    today = today or _dt.date.today()
    wa = normalize_wa_number(whatsapp_number)
    if len(wa) != 12 or not wa.startswith("91"):
        raise ValueError("WhatsApp number must be a 10-digit Indian mobile.")
    try:
        plan_v = Plan(plan).value
    except ValueError:
        raise ValueError("Unknown plan. Use starter/growth/pro/max.")
    if months < 0 or months > 60:
        raise ValueError("months must be between 0 (free trial) and 60.")
    trial = months == 0

    row = {
        "owner_name": (owner_name or "").strip() or "Owner",
        "business_name": (business_name or "").strip() or None,
        "whatsapp_number": wa,
        "plan": Plan.pro.value if trial else plan_v,
        "agent_token": generate_agent_token(),
        "license_key": generate_license_key(),
        "plan_expires_on": ((today + _dt.timedelta(days=settings.trial_days)) if trial
                            else renew_expiry(None, months, today)).isoformat(),
        "subscription_status": "trial" if trial else "active",
        "onboarding_status": "active",
        "blackout_dates": festivals.upcoming(today),     # no reminders on Diwali etc.
        "price_version": plans.on_sale()[1],             # the column default is an older, dearer list
    }
    res = db.table("businesses").insert(row).execute()
    created = res.data[0] if getattr(res, "data", None) else row

    # Put the shop's WhatsApp on ASVA's server from minute one. Left to the
    # owner to discover, this never happened: all twelve of the first shops ran
    # on laptop transport, which only delivers while that computer is awake and
    # linked, and their queues expired unsent. Requesting it here means the
    # manager has a process (and therefore a QR) waiting before onboarding
    # starts. Sending still goes to the laptop until the owner actually scans -
    # mark_connected flips wa_transport - so this is additive and cannot
    # double-send.
    # reserve_wa=False (public sign-up): each port is a running process on the
    # server, so a stranger's form gets none until the owner asks to connect.
    bid = created.get("id")
    if bid and reserve_wa:
        try:
            from app.services import wa_server
            created["wa_port"] = wa_server.request_server(db, bid)
        except Exception:
            log.warning("new shop %s: could not reserve a server WhatsApp port", bid,
                        exc_info=True)
    return created


def ensure_license_key(db, biz: dict) -> str:
    """Return the business's licence key, generating + persisting one if absent.
    Retries on the rare unique-index collision."""
    key = (biz.get("license_key") or "").strip()
    if key:
        return key
    for _ in range(5):
        candidate = generate_license_key()
        try:
            db.table("businesses").update({"license_key": candidate}).eq("id", biz["id"]).execute()
            return candidate
        except Exception:
            continue  # unique collision - try another
    return ""  # best-effort: never fail a heartbeat over a display key


def stamp_last_seen(db, business_id: str) -> None:
    """Record that this business's agent just contacted us (liveness for the
    ops health monitor). Best-effort - never fail the caller over it. The Tally
    watcher hits /tally/sync every ~60s, so last_seen stays fresh while the
    shop's ASVA is running and reaching Tally."""
    try:
        db.table("businesses").update(
            {"last_seen": _dt.datetime.now(_dt.timezone.utc).isoformat()}
        ).eq("id", business_id).execute()
    except Exception:
        pass


def is_dormant(biz: dict, days: Optional[int] = None) -> bool:
    """True when the shop's ASVA app has not checked in for `days` days (or has
    never checked in). A dormant shop gets NO sends at all - not customer
    reminders, not the owner's EOD digest or morning checkpoint - until the owner
    opens ASVA again, which refreshes `last_seen` through the heartbeat/sync.

    This is the "don't send if ASVA wasn't opened for N days" guard: a shop that
    walked away must never have stale reminders fire on its own days later. The
    moment the app is opened, last_seen goes fresh and everything resumes.

    `days<=0` disables the guard (never dormant). Best-effort/tolerant: an
    unparseable or missing last_seen counts as dormant (fail safe = don't send)."""
    if days is None:
        days = settings.dormant_pause_days
    if not days or days <= 0:
        return False
    ls = biz.get("last_seen")
    if not ls:
        return True
    try:
        seen = _dt.datetime.fromisoformat(str(ls).replace("Z", "+00:00"))
        if seen.tzinfo is None:
            seen = seen.replace(tzinfo=_dt.timezone.utc)
    except (TypeError, ValueError):
        return True
    return (_dt.datetime.now(_dt.timezone.utc) - seen) > _dt.timedelta(days=days)


def _plan_of(biz: dict) -> Plan:
    try:
        return Plan(biz.get("plan") or "starter")
    except ValueError:
        return Plan.starter


def debtor_cap_notice(active: int, plan: Plan, price_version: Optional[str] = None) -> Optional[str]:
    """Owner-facing line when the shop has more active debtors than its plan
    covers (the reminder sweep messages only the top `cap` by priority).
    None when within the cap."""
    cap = int(plan_limits(plan, price_version)["debtors"])
    if active <= cap:
        return None
    nxt = recommend_plan(active)
    if nxt != plan and PLAN_LIMITS[nxt].get("price"):
        tail = f" {PLAN_LABELS[nxt]} covers {int(PLAN_LIMITS[nxt]['debtors']):,}."
    else:
        tail = " Message us for a Custom plan."
    return (f"You have {active:,} active debtors; your {PLAN_LABELS[plan]} plan covers "
            f"{cap:,}, so {active - cap:,} were not reminded.{tail}")


def active_debtor_count(db, business_id: str) -> int:
    """Parties with a WhatsApp number AND an open bill - the billing metric
    (what the owner pays for and what drives cost). Paged for big shops."""
    open_ids: set = set()
    start = 0
    while True:
        rows = (db.table("bills").select("client_id")
                .eq("business_id", business_id)
                .in_("status", ["pending", "partial", "overdue"])
                .range(start, start + 999).execute()).data or []
        for r in rows:
            if r.get("client_id"):
                open_ids.add(r["client_id"])
        if len(rows) < 1000:
            break
        start += 1000
    if not open_ids:
        return 0
    with_phone: set = set()
    ids = list(open_ids)
    for i in range(0, len(ids), 200):
        chunk = ids[i:i + 200]
        rows = (db.table("clients").select("id, whatsapp_number")
                .eq("business_id", business_id).in_("id", chunk).execute()).data or []
        for r in rows:
            if r.get("whatsapp_number"):
                with_phone.add(r["id"])
    return len(with_phone)


def messages_used_this_month(db, business_id: str, today: Optional[_dt.date] = None) -> int:
    today = today or _dt.date.today()
    period = today.replace(day=1).isoformat()
    r = (db.table("usage").select("message_count")
         .eq("business_id", business_id).eq("period_month", period)
         .limit(1).execute())
    return int(r.data[0]["message_count"]) if r.data else 0


def _vparts(v: str) -> tuple:
    try:
        return tuple(int(x) for x in str(v or "0").strip().split("."))
    except ValueError:
        return (0,)


def _latest_release(db) -> tuple[str, bool]:
    """(latest_version, mandatory) from app_releases, best-effort."""
    try:
        r = (db.table("app_releases").select("version, mandatory")
             .order("created_at", desc=True).limit(1).execute()).data
        if r:
            return str(r[0]["version"]), bool(r[0].get("mandatory"))
    except Exception:
        pass
    return settings.app_version, False


def feature_flags(status: str) -> dict:
    """What the client is allowed to do, derived from subscription status.
    Advisory to the client; the server still blocks sends independently.

    suspended: the paid actions stop (send/reminders/digest/ocr) so the owner
    is nudged to renew - but Tally SYNC stays on (read-only, keeps the data
    fresh so the moment they renew everything is current, and the dashboard
    never lies about what is owed)."""
    live = status in ("active", "grace")
    return {
        "send": live,
        "reminders": live,
        "digest": live,
        "ocr": live,
        "sync": True,
    }


def renew_expiry(current: Optional[str | _dt.date], months: int = 1,
                 today: Optional[_dt.date] = None) -> _dt.date:
    """New expiry after paying for ``months`` cycles.

    A month = settings.subscription_cycle_days (30). Renewing an ACTIVE sub
    stacks onto its remaining time (renew from the current expiry); renewing a
    LAPSED sub starts fresh from today. So paying on time never loses days, and
    paying late never back-dates. months can be a fraction for a trial/pro-rata.
    """
    today = today or _dt.date.today()
    base = today
    if current:
        cur = current if isinstance(current, _dt.date) else _dt.date.fromisoformat(str(current)[:10])
        if cur > today:
            base = cur
    return base + _dt.timedelta(days=round(settings.subscription_cycle_days * months))


def build_heartbeat(db, biz: dict, today: Optional[_dt.date] = None) -> dict:
    """The authoritative subscription answer for one business."""
    today = today or _dt.date.today()
    plan = _plan_of(biz)
    limits = plan_limits(plan, biz.get("price_version"))
    addon = int(biz.get("addon_messages") or 0)
    exp = biz.get("plan_expires_on")
    status = subs.effective_status(exp, today)
    dleft = subs.days_left(exp, today)

    used = messages_used_this_month(db, biz["id"], today)
    msg_limit = int(limits["messages"])
    debtors = active_debtor_count(db, biz["id"])
    debtor_cap = int(limits["debtors"])

    latest, mandatory = _latest_release(db)
    update_available = _vparts(latest) > _vparts(settings.app_version)

    # Is THIS shop's build too old to update itself? Compared against the fleet
    # floor, using the version the client last reported (agent_version). A build
    # below the floor predates the self-updater, so it can never pull the feed -
    # the app must show a blocking "download the latest" bar instead. Unknown
    # (never-reported) versions are NOT flagged: a fresh install pairs first, then
    # reports, and we don't want to scare a shop that simply hasn't pinged yet.
    min_ver = settings.app_min_version
    client_ver = (biz.get("agent_version") or "").strip()
    below_min = bool(client_ver) and _vparts(client_ver) < _vparts(min_ver)

    return {
        "ok": True,
        "business_id": biz["id"],
        "business_name": biz.get("business_name") or "",
        "license_key": ensure_license_key(db, biz),
        "status": status,                       # active | grace | suspended
        "plan": plan.value,
        "plan_label": PLAN_LABELS.get(plan, plan.value.title()),
        "price": int(limits.get("price", 0)),
        "plan_expires_on": str(exp)[:10] if exp else None,
        "days_left": dleft,
        "messages_used": used,
        "messages_limit": msg_limit,
        "messages_remaining": max(0, msg_limit - used) + addon,
        "addon_messages": addon,
        "price_version": biz.get("price_version") or PRICE_MONTHLY,
        "active_debtors": debtors,
        "debtor_cap": debtor_cap,
        "over_debtor_cap": debtors > debtor_cap,
        "features": feature_flags(status),
        "server_version": settings.app_version,
        "latest_version": latest,
        "update_available": update_available,
        "update_mandatory": mandatory and update_available,
        "min_supported_version": min_ver,
        "below_min": below_min,             # too old to self-update -> reinstall
        "owner_language": i18n.norm_lang(biz.get("owner_language")),
        "server_time": _dt.datetime.now(_dt.timezone.utc).isoformat(),
    }
