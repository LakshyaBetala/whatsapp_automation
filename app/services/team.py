"""Salesmen: who they are, which parties are theirs, and what they did today.

Every read tolerates migration 073 not being applied (no salesmen, empty lists).
A salesman acts only on the parties given to them; money they collect becomes a
pending receipt for the owner to confirm, never a Tally entry on their word.
"""
from __future__ import annotations

import datetime as _dt
import logging
import secrets
from decimal import Decimal

from app.config import settings
from app.services import promises, receipts_queue as rq

log = logging.getLogger(__name__)
IST = _dt.timezone(_dt.timedelta(hours=5, minutes=30))
MODES = ("cash", "upi", "cheque")


def _today() -> _dt.date:
    return _dt.datetime.now(IST).date()


def _day_start_utc(day: _dt.date) -> str:
    return _dt.datetime(day.year, day.month, day.day, tzinfo=IST).astimezone(_dt.timezone.utc).isoformat()


def salesmen(db, business_id: str) -> list[dict]:
    try:
        return (db.table("salesmen").select("id, name, phone, token, created_at")
                .eq("business_id", business_id).eq("active", True).order("created_at")
                .execute().data or [])
    except Exception:
        return []


def by_token(db, token: str) -> dict | None:
    if not token or len(token) < 16:
        return None
    try:
        rows = (db.table("salesmen").select("id, business_id, name, active")
                .eq("token", token).limit(1).execute().data or [])
    except Exception:
        return None
    return rows[0] if rows and rows[0].get("active") else None


def add(db, business_id: str, name: str, phone: str | None) -> dict:
    row = {"business_id": business_id, "name": name.strip()[:60], "token": secrets.token_urlsafe(18),
           "phone": (phone or "").strip()[:20] or None}
    return (db.table("salesmen").insert(row).execute().data or [row])[0]


def remove(db, business_id: str, salesman_id: str) -> None:
    """Switch the salesman off (their link stops working) and free their parties."""
    db.table("salesmen").update({"active": False}).eq("id", salesman_id).eq("business_id", business_id).execute()
    db.table("clients").update({"salesman_id": None}).eq("salesman_id", salesman_id) \
        .eq("business_id", business_id).execute()


def assign(db, business_id: str, salesman_id: str | None, client_ids: list[str]) -> None:
    """Give these parties to the salesman (None takes them back to the owner)."""
    for i in range(0, len(client_ids), 200):
        db.table("clients").update({"salesman_id": salesman_id}) \
            .eq("business_id", business_id).in_("id", client_ids[i:i + 200]).execute()


def assigned(db, business_id: str) -> dict[str, str]:
    """client_id -> salesman_id for every assigned party."""
    try:
        rows = (db.table("clients").select("id, salesman_id").eq("business_id", business_id)
                .not_.is_("salesman_id", "null").execute().data or [])
    except Exception:
        return {}
    return {r["id"]: r["salesman_id"] for r in rows}


def parties_for(db, business_id: str, salesman_id: str, today: _dt.date | None = None) -> list[dict]:
    """The salesman's parties with what each owes and how late, most owed first."""
    today = today or _today()
    try:
        clients = (db.table("clients").select("id, name, whatsapp_number")
                   .eq("business_id", business_id).eq("salesman_id", salesman_id)
                   .is_("archived_at", "null").execute().data or [])
    except Exception:
        return []
    if not clients:
        return []
    due: dict[str, Decimal] = {}
    late: dict[str, int] = {}
    ids = [c["id"] for c in clients]
    for i in range(0, len(ids), 200):
        for b in (db.table("bills").select("client_id, outstanding, due_date").eq("business_id", business_id)
                  .in_("status", ["pending", "partial", "overdue"]).in_("client_id", ids[i:i + 200])
                  .execute().data or []):
            cid = b["client_id"]
            due[cid] = due.get(cid, Decimal(0)) + Decimal(str(b.get("outstanding") or 0))
            if b.get("due_date"):
                try:
                    days = (today - _dt.date.fromisoformat(str(b["due_date"])[:10])).days
                    late[cid] = max(late.get(cid, days), days)
                except ValueError:
                    pass
    out = [{"id": c["id"], "name": c["name"], "phone": c.get("whatsapp_number"),
            "due": float(due.get(c["id"], 0)), "late_days": max(0, late.get(c["id"], 0))} for c in clients]
    return sorted(out, key=lambda p: (-p["due"], p["name"]))


def _owns(db, business_id: str, salesman_id: str, client_id: str) -> dict | None:
    rows = (db.table("clients").select("id, name, tally_ledger_name").eq("id", client_id)
            .eq("business_id", business_id).eq("salesman_id", salesman_id).limit(1).execute().data or [])
    return rows[0] if rows else None


def _deposit_ledger(db, business_id: str, mode: str) -> str:
    if mode == "cash":
        return "CASH"
    banks = [x for x in rq.get_deposit_ledgers(db, business_id) if x.strip().lower() != "cash"]
    return banks[0] if banks else "CASH"


def log_visit(db, salesman: dict, client_id: str, *, note: str = "", promised_on: str | None = None,
              amount=None, mode: str = "cash", lat=None, lng=None, keep_location: bool = False) -> dict:
    """Record a visit, or money collected when amount is given. Returns {ok, error?}."""
    biz, sid = salesman["business_id"], salesman["id"]
    client = _owns(db, biz, sid, client_id)
    if not client:
        return {"ok": False, "error": "not your party"}
    promise = None
    if promised_on:
        try:
            promise = _dt.date.fromisoformat(promised_on[:10])
        except ValueError:
            return {"ok": False, "error": "bad date"}
        if not (_today() <= promise <= _today() + _dt.timedelta(days=90)):
            return {"ok": False, "error": "bad date"}
    amt = None
    if amount not in (None, ""):
        amt = rq.money(amount)
        if not (0 < amt <= 10_000_000):
            return {"ok": False, "error": "bad amount"}
        mode = mode if mode in MODES else "cash"
    row = {"business_id": biz, "salesman_id": sid, "client_id": client_id,
           "kind": "collect" if amt else "visit", "amount": float(amt) if amt else None,
           "mode": mode if amt else None, "note": (note or "").strip()[:300] or None,
           "promised_on": promise.isoformat() if promise else None}
    if keep_location and lat is not None and lng is not None:
        try:
            la, ln = float(lat), float(lng)
            if -90 <= la <= 90 and -180 <= ln <= 180:
                row.update(lat=round(la, 5), lng=round(ln, 5))
        except (TypeError, ValueError):
            pass
    db.table("salesman_visits").insert(row).execute()
    if amt:
        who = f"{client['name']} (by {salesman['name']}, {mode})"
        rec = rq.create_pending(db, biz, client_id=client_id, party_ledger=client.get("tally_ledger_name") or client["name"],
                                party_display=who, amount=amt, deposit_ledger=_deposit_ledger(db, biz, mode))
        if rec and rec.get("id"):
            try:
                db.table("pending_receipts").update({"salesman_id": sid}).eq("id", rec["id"]).execute()
            except Exception:
                log.debug("pending_receipts.salesman_id missing", exc_info=True)
    if promise:
        hold = _dt.datetime(promise.year, promise.month, promise.day, 23, 59, tzinfo=IST) \
            + _dt.timedelta(days=max(0, settings.promise_grace_days))
        hold = min(hold, _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=settings.promise_max_hold_days))
        promises.create(db, biz, client_id, kind="promise", hold_until=hold, promise_date=promise,
                        raw_text=f"told {salesman['name']}: {row['note'] or ''}".strip(), source="salesman")
    return {"ok": True}


def day(db, business_id: str, day: _dt.date | None = None, salesman_id: str | None = None) -> list[dict]:
    """Visits and collections logged on one IST day, newest first, with party names."""
    d = day or _today()
    try:
        q = (db.table("salesman_visits")
             .select("id, salesman_id, client_id, kind, amount, mode, note, promised_on, lat, lng, created_at")
             .eq("business_id", business_id).gte("created_at", _day_start_utc(d))
             .lt("created_at", _day_start_utc(d + _dt.timedelta(days=1))))
        if salesman_id:
            q = q.eq("salesman_id", salesman_id)
        rows = q.order("created_at", desc=True).execute().data or []
    except Exception:
        return []
    ids = list({r["client_id"] for r in rows if r.get("client_id")})
    names = {}
    if ids:
        names = {c["id"]: c["name"] for c in (db.table("clients").select("id, name").in_("id", ids)
                                             .execute().data or [])}
    for r in rows:
        r["party"] = names.get(r.get("client_id"), "")
    return rows


def summary(db, business_id: str, d: _dt.date | None = None) -> list[dict]:
    """One line per salesman: parties, owed by them, visits and money collected on the day."""
    team = salesmen(db, business_id)
    if not team:
        return []
    owner = assigned(db, business_id)
    acts = day(db, business_id, d)
    out = []
    for s in team:
        mine = [a for a in acts if a["salesman_id"] == s["id"]]
        out.append({**s, "parties": sum(1 for v in owner.values() if v == s["id"]),
                    "visits": len(mine),
                    "collected": float(sum(Decimal(str(a.get("amount") or 0)) for a in mine if a["kind"] == "collect")),
                    "promises": sum(1 for a in mine if a.get("promised_on"))})
    return out
