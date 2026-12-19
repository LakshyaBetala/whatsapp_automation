"""A salesman's bill: made on their phone, approved by the owner, typed into Tally on screen.

waiting -> approved -> typing -> done, or waiting -> rejected. Nothing here writes to
Tally: Tally Voice on the shop PC claims an approved bill, types it on Tally's own
screen while the owner watches, and reports the bill number back.

Reads tolerate migration 074 not being applied (no bills).
"""
from __future__ import annotations

import datetime as _dt
import logging
from decimal import Decimal

from app.services.receipts_queue import money

log = logging.getLogger(__name__)
MAX_LINES = 40
STALE_TYPING = _dt.timedelta(minutes=30)      # the PC went off half-way: offer the bill again
_COLS = ("id, salesman_id, client_id, party, party_ledger, salesman_name, lines, total, note, status, reason, "
         "tally_number, created_at, decided_at, typing_at, done_at")


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def clean_lines(raw: list[dict]) -> list[dict]:
    """[{item, qty, rate, unit}] checked. A rate may be missing (the owner fills it). Raises ValueError."""
    out = []
    for ln in raw[:MAX_LINES + 1]:
        item = " ".join(str(ln.get("item") or "").split())[:120]
        try:
            qty = round(float(ln.get("qty") or 0), 3)
            rate = round(float(ln["rate"]), 2) if ln.get("rate") not in (None, "") else None
        except (TypeError, ValueError):
            raise ValueError("A quantity or rate is not a number.")
        if not item:
            raise ValueError("Every line needs an item.")
        if not (0 < qty <= 1_000_000):           # also refuses NaN
            raise ValueError(f"Check the quantity of {item}.")
        if rate is not None and not (0 < rate <= 10_000_000):
            raise ValueError(f"Check the rate of {item}.")
        out.append({"item": item, "qty": qty, "rate": rate, "unit": str(ln.get("unit") or "")[:12]})
    if not out:
        raise ValueError("Add at least one item.")
    if len(out) > MAX_LINES:
        raise ValueError(f"At most {MAX_LINES} items on one bill.")
    return out


def total(lines: list[dict]) -> Decimal:
    """Before GST: Tally adds the tax."""
    return money(sum((Decimal(str(ln["qty"])) * Decimal(str(ln["rate"] or 0)) for ln in lines), Decimal(0)))


def create(db, salesman: dict, client: dict, lines: list[dict], note: str = "", key: str | None = None) -> dict:
    """client = {id, name, tally_ledger_name}, already checked to be this salesman's."""
    lines = clean_lines(lines)
    key = (key or "")[:64] or None
    if key:
        same = (db.table("salesman_bills").select(_COLS).eq("salesman_id", salesman["id"])
                .eq("client_key", key).limit(1).execute().data or [])
        if same:
            return {**same[0], "again": True}
    row = {"business_id": salesman["business_id"], "salesman_id": salesman["id"], "client_id": client["id"],
           "client_key": key, "party": client["name"], "party_ledger": client.get("tally_ledger_name") or client["name"],
           "salesman_name": salesman["name"], "lines": lines, "total": float(total(lines)),
           "note": (note or "").strip()[:300] or None, "status": "waiting"}
    return (db.table("salesman_bills").insert(row).execute().data or [row])[0]


def listing(db, business_id: str, statuses: list[str], *, salesman_id: str | None = None, limit: int = 60) -> list[dict]:
    try:
        q = (db.table("salesman_bills").select(_COLS).eq("business_id", business_id).in_("status", statuses))
        if salesman_id:
            q = q.eq("salesman_id", salesman_id)
        return q.order("created_at", desc=True).limit(limit).execute().data or []
    except Exception:
        return []


def _move(db, business_id: str, bill_id: str, frm: list[str], patch: dict) -> dict | None:
    """The status change, only from the states it may come from: two taps or two PCs never both win."""
    rows = (db.table("salesman_bills").update(patch).eq("id", bill_id).eq("business_id", business_id)
            .in_("status", frm).execute().data or [])
    return rows[0] if rows else None


def approve(db, business_id: str, bill_id: str, lines: list[dict] | None = None) -> dict:
    """Owner's yes, with any quantity or rate they corrected. ValueError when a rate is still missing."""
    rows = (db.table("salesman_bills").select(_COLS).eq("id", bill_id).eq("business_id", business_id)
            .limit(1).execute().data or [])
    if not rows:
        raise LookupError("no such bill")
    lines = clean_lines(lines if lines is not None else rows[0]["lines"])
    short = next((ln["item"] for ln in lines if ln["rate"] is None), None)
    if short:
        raise ValueError(f"Type a rate for {short} first.")
    got = _move(db, business_id, bill_id, ["waiting"],
                {"status": "approved", "lines": lines, "total": float(total(lines)), "decided_at": _now().isoformat()})
    if not got:
        raise ValueError("This bill was already handled.")
    return got


def reject(db, business_id: str, bill_id: str, reason: str = "") -> bool:
    return bool(_move(db, business_id, bill_id, ["waiting", "approved"],
                      {"status": "rejected", "reason": (reason or "").strip()[:200] or None,
                       "decided_at": _now().isoformat()}))


def mark_done(db, business_id: str, bill_id: str, number: str = "") -> bool:
    """Saved in Tally by Tally Voice (number), or made by hand and cleared by the owner."""
    return bool(_move(db, business_id, bill_id, ["approved", "typing"],
                      {"status": "done", "tally_number": (number or "").strip()[:60] or None,
                       "done_at": _now().isoformat()}))


def for_tally(db, business_id: str) -> list[dict]:
    """Approved bills, oldest first, plus any a PC took and never finished."""
    old = (_now() - STALE_TYPING).isoformat()
    rows = listing(db, business_id, ["approved", "typing"], limit=200)
    ready = [r for r in rows if r["status"] == "approved" or str(r.get("typing_at") or "") < old]
    return [{"id": r["id"], "party": r["party_ledger"], "salesman": r["salesman_name"], "lines": r["lines"],
             "total": float(r["total"] or 0), "retry": r["status"] == "typing"} for r in reversed(ready)]


def claim(db, business_id: str, bill_id: str) -> bool:
    """One PC takes the bill to type it. False when another already has it."""
    patch = {"status": "typing", "typing_at": _now().isoformat()}
    if _move(db, business_id, bill_id, ["approved"], patch):
        return True
    old = (_now() - STALE_TYPING).isoformat()
    return bool(db.table("salesman_bills").update(patch).eq("id", bill_id).eq("business_id", business_id)
                .eq("status", "typing").lt("typing_at", old).execute().data)


def release(db, business_id: str, bill_id: str, why: str = "") -> bool:
    """Could not be typed (item not in Tally...): back to approved, with the reason for the owner."""
    return bool(_move(db, business_id, bill_id, ["typing"],
                      {"status": "approved", "typing_at": None, "reason": (why or "").strip()[:200] or None}))
