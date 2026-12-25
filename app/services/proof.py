"""Proof of value: what ASVA recovered, and what is still out.

The number that renews a subscription and fuels referrals: "ASVA got back Rs X
for you this month." Recovered = receipts booked in the period (tally_receipts);
the rest is the live open outstanding. Pure, best-effort reads, so one function
can front the bot reply, the nightly digest, the mobile app, and the Command
Center - every surface quotes the same truth.
"""
from __future__ import annotations

import datetime as _dt
from decimal import Decimal

from app.db import together

IST = _dt.timezone(_dt.timedelta(hours=5, minutes=30))


def _today() -> _dt.date:
    return _dt.datetime.now(IST).date()


def _month_start(d: _dt.date) -> _dt.date:
    return d.replace(day=1)


def _next_month(first: _dt.date) -> _dt.date:
    return (first.replace(year=first.year + 1, month=1) if first.month == 12
            else first.replace(month=first.month + 1))


def _prev_month(first: _dt.date) -> _dt.date:
    return (first.replace(year=first.year - 1, month=12) if first.month == 1
            else first.replace(month=first.month - 1))


def recovered_between(db, business_id: str, start: _dt.date, end: _dt.date) -> Decimal:
    """Sum of receipts booked in [start, end). Best-effort -> 0 on any error."""
    try:
        rows = (db.table("tally_receipts").select("amount")
                .eq("business_id", business_id)
                .gte("receipt_date", start.isoformat())
                .lt("receipt_date", end.isoformat()).execute()).data or []
        return sum((Decimal(str(r.get("amount") or 0)) for r in rows), Decimal(0))
    except Exception:
        return Decimal(0)


def billed_between(db, business_id: str, start: _dt.date, end: _dt.date) -> Decimal:
    """Sum of bills raised in [start, end). The denominator nobody had.

    Recovered on its own cannot tell "a quiet month" from "ASVA stopped
    working": both look like a small number. Against what the shop actually
    billed, the difference is obvious.
    """
    try:
        rows = (db.table("bills").select("amount")
                .eq("business_id", business_id)
                .gte("invoice_date", start.isoformat())
                .lt("invoice_date", end.isoformat()).execute()).data or []
        return sum((Decimal(str(r.get("amount") or 0)) for r in rows), Decimal(0))
    except Exception:
        return Decimal(0)


def collection_pct(collected: Decimal, billed: Decimal) -> int | None:
    """Collected as a percentage of billed. None when there is nothing to
    divide by, which is not the same as zero and must not read as a failure."""
    if not billed or billed <= 0:
        return None
    return int(round(float(collected) / float(billed) * 100))


def outstanding_total(db, business_id: str) -> Decimal:
    """Sum of what is still open (pending/partial/overdue). Best-effort -> 0."""
    try:
        rows = (db.table("bills").select("outstanding")
                .eq("business_id", business_id)
                .in_("status", ["pending", "partial", "overdue"]).execute()).data or []
        return sum((Decimal(str(r.get("outstanding") or 0)) for r in rows), Decimal(0))
    except Exception:
        return Decimal(0)


AFTER_DAYS = 7      # a payment this soon after a delivered reminder is counted as the reminder's


def attribute(receipts: list, sends: list, days: int = AFTER_DAYS) -> dict:
    """Receipts paid within `days` after a reminder to the same customer: the money ASVA can honestly claim.
    receipts: [(client_id, date, amount)]; sends: [(client_id, date)]. Pure, so it is tested on its own.

    followup: the part paid only after a second or later reminder (within 30 days), which one message alone did not bring.
    days: the middle number of days between the last reminder and the money (None without any)."""
    by: dict = {}
    for cid, d in sends:
        by.setdefault(cid, set()).add(d)
    amt, again, who, waits = Decimal(0), Decimal(0), set(), []
    for cid, d, a in receipts:
        before = [(d - s).days for s in by.get(cid, ()) if 0 <= (d - s).days <= 30] if cid else []
        if before and min(before) <= days:
            amt += Decimal(str(a or 0))
            again += Decimal(str(a or 0)) if len(before) > 1 else 0
            who.add(cid)
            waits.append(min(before))
    return {"amount": amt, "customers": len(who), "payments": len(waits), "followup": again,
            "days": sorted(waits)[len(waits) // 2] if waits else None}


def after_reminder(db, business_id: str, start: _dt.date, end: _dt.date) -> dict:
    """attribute() over [start, end), counting only reminders that went out (a failed one brought nothing).
    Best-effort: any failure claims nothing."""
    from app.services.followup import WENT, paged
    try:
        rec = [(r.get("client_id"), _dt.date.fromisoformat(str(r["receipt_date"])[:10]), r.get("amount"))
               for r in paged(lambda: db.table("tally_receipts").select("client_id, receipt_date, amount")
                              .eq("business_id", business_id).gte("receipt_date", start.isoformat())
                              .lt("receipt_date", end.isoformat()).order("receipt_date")) if r.get("client_id")]
        since = (start - _dt.timedelta(days=30)).isoformat()
        sends = [(m["client_id"], _dt.date.fromisoformat(str(m["created_at"])[:10]))
                 for m in (paged(lambda: db.table("messages").select("client_id, created_at")
                                 .eq("business_id", business_id).eq("type", "reminder")
                                 .neq("template_name", "cadence_marker").in_("delivery_status", WENT)
                                 .gte("created_at", since).order("created_at")) if rec else []) if m.get("client_id")]
        return attribute(rec, sends)
    except Exception:
        return attribute([], [])


def build_proof(db, business_id: str, today: _dt.date | None = None) -> dict:
    """The value snapshot for one business: recovered this month, recovered last
    month (for the trend line), and what is still outstanding."""
    today = today or _today()
    m_start = _month_start(today)
    m_end = _next_month(m_start)
    l_start = _prev_month(m_start)
    rec_now, rec_prev, billed_now, billed_prev, owed, after = together(
        lambda: recovered_between(db, business_id, m_start, m_end),
        lambda: recovered_between(db, business_id, l_start, m_start),
        lambda: billed_between(db, business_id, m_start, m_end),
        lambda: billed_between(db, business_id, l_start, m_start),
        lambda: outstanding_total(db, business_id),
        lambda: after_reminder(db, business_id, m_start, m_end))
    return {
        "month": m_start.strftime("%B"),
        "recovered_this_month": rec_now,
        "recovered_last_month": rec_prev,
        "billed_this_month": billed_now,
        "billed_last_month": billed_prev,
        # The one number that says whether ASVA is working: of what the shop
        # billed, how much came back.
        "collected_pct": collection_pct(rec_now, billed_now),
        "collected_pct_last_month": collection_pct(rec_prev, billed_prev),
        "outstanding": owed,
        "after_reminder": after,
    }
