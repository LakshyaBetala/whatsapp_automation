"""Promise-to-Pay follow-up: the date-arrived pass. Runs hourly.

For each OPEN promise whose hold_until has passed:
  - if the client has no open bills left (a Tally receipt cleared them) -> KEPT,
    quietly. The loop closed on its own.
  - else -> BROKEN: flip the status off 'open' (which releases the hold, so the
    next reminder sweep resumes the single latest cadence reminder via
    latest_reached_point - no backlog, no double message), stamp followup_sent_at
    so this promise is never processed twice, and send the owner a one-liner.

ASVA never messages the customer here; releasing the hold lets the normal sweep
do the one catch-up send. Tolerant of a missing migration 028 (due_followups
returns [] -> nothing to do).
"""
from __future__ import annotations

import datetime as _dt
import logging
from decimal import Decimal

from app.config import settings
from app.db import require_db
from app.services import promises, whatsapp

log = logging.getLogger(__name__)
LATE_RECEIPT_DAYS = 3


def _has_open_bills(db, business_id: str, client_id: str) -> bool:
    """True if the client still has any pending/partial/overdue bill. Best-effort;
    on a query error assume unpaid (safer: we resume reminders rather than
    silently mark a promise kept)."""
    try:
        r = (db.table("bills").select("id", count="exact")
             .eq("business_id", business_id).eq("client_id", client_id)
             .in_("status", ["pending", "partial", "overdue"])
             .limit(1).execute())
        return bool(r.data)
    except Exception:
        return True


def _paid_between(db, business_id: str, client_id: str, since: str, until: str) -> Decimal:
    """Receipts (from Tally) for this customer dated since..until. 0 on error."""
    try:
        rows = (db.table("tally_receipts").select("amount")
                .eq("business_id", business_id).eq("client_id", client_id)
                .gte("receipt_date", since).lte("receipt_date", until).execute()).data or []
        return sum((Decimal(str(r.get("amount") or 0)) for r in rows), Decimal(0))
    except Exception:
        return Decimal(0)


def _kept(db, p: dict) -> bool:
    """Did money follow this promise or "paid" claim? Kept if every bill is
    cleared, or if receipts from the promise day to one day after its deadline
    cover the promised amount (any receipt when no amount was named). Owners
    run several bills per customer, so "no open bills left" alone marked real
    payments as broken."""
    biz, cid = p.get("business_id"), p.get("client_id")
    if not _has_open_bills(db, biz, cid):
        return True
    since = str(p.get("created_at") or "")[:10]
    try:
        end = _dt.date.fromisoformat(str(p.get("hold_until") or "")[:10]) + _dt.timedelta(days=1)
    except ValueError:
        return False
    if not since:
        return False
    paid = _paid_between(db, biz, cid, since, end.isoformat())
    want = Decimal(str(p.get("amount") or 0))
    return paid > 0 and (want <= 0 or paid >= want)


def _client_name(db, client_id: str) -> str:
    try:
        r = (db.table("clients").select("name").eq("id", client_id).limit(1).execute()).data
        return (r[0].get("name") if r else None) or "A customer"
    except Exception:
        return "A customer"


async def run() -> None:
    if not settings.enable_promise_capture:
        return
    db = require_db()
    # Owners often post a receipt in Tally a day late: a promise marked broken
    # in the last LATE_RECEIPT_DAYS whose money has since shown up becomes kept,
    # quietly, so the record (and the reliability grade) tells the truth.
    for p in promises.recently_broken(db, days=LATE_RECEIPT_DAYS):
        try:
            if _kept(db, p):
                promises.mark(db, p["id"], "kept", followup=True)
        except Exception:
            log.exception("late-receipt recheck failed for %s", p.get("id"))
    due = promises.due_followups(db)
    if not due:
        return
    # Dormant shops (ASVA not opened for dormant_pause_days) get no owner nudge
    # and no resume - the promise waits until the owner reopens ASVA. One batched
    # lookup of last_seen for the businesses in play.
    from app.services import license as lic
    dormant: set = set()
    biz_ids = list({p.get("business_id") for p in due if p.get("business_id")})
    if biz_ids:
        try:
            rows = (db.table("businesses").select("id, last_seen")
                    .in_("id", biz_ids).execute()).data or []
            dormant = {r["id"] for r in rows if lic.is_dormant(r)}
        except Exception:
            dormant = set()
    kept = broken = 0
    for p in due:
        biz_id, client_id = p.get("business_id"), p.get("client_id")
        pid = p.get("id")
        if not (biz_id and client_id and pid):
            continue
        if biz_id in dormant:
            continue
        try:
            if p.get("kind") == "dispute":
                # Not a promise: closed 'cancelled' so it never moves the
                # reliability grade either way.
                promises.mark(db, pid, "cancelled", followup=True)
                if _has_open_bills(db, biz_id, client_id):
                    name = _client_name(db, client_id)
                    await whatsapp.notify_owner(
                        biz_id,
                        f"{name}'s dispute has been paused {settings.dispute_hold_days} days and "
                        f"they still owe. Reminders have resumed; reply STOP {name} if it is "
                        f"not settled.")
                continue
            if _kept(db, p):
                promises.mark(db, pid, "kept", followup=True)
                kept += 1
                continue
            # Still unpaid: release the hold and tell the owner.
            promises.mark(db, pid, "broken", followup=True)
            broken += 1
            name = _client_name(db, client_id)
            when = p.get("promise_date")
            said = f"promised {when}" if p.get("kind") == "promise" and when else "said they had paid"
            await whatsapp.notify_owner(
                biz_id,
                f"{name} {said}, and it is still unpaid. Reminders have resumed.")
        except Exception:
            log.exception("promise follow-up failed for %s - continuing", pid)
            continue
    if kept or broken:
        log.info("Promise follow-up: %d kept, %d broken (resumed)", kept, broken)
