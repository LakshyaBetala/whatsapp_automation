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
from app.services import followup, promises, receipts_queue as rq, upi

log = logging.getLogger(__name__)
IST = _dt.timezone(_dt.timedelta(hours=5, minutes=30))
MODES = ("cash", "upi", "cheque")


def _today() -> _dt.date:
    return _dt.datetime.now(IST).date()


def _day_start_utc(day: _dt.date) -> str:
    return _dt.datetime(day.year, day.month, day.day, tzinfo=IST).astimezone(_dt.timezone.utc).isoformat()


def salesmen(db, business_id: str) -> list[dict]:
    try:
        return (db.table("salesmen").select("*")
                .eq("business_id", business_id).eq("active", True).order("created_at")
                .execute().data or [])
    except Exception:
        return []


def by_token(db, token: str) -> dict | None:
    if not token or len(token) < 16:
        return None
    try:
        rows = (db.table("salesmen").select("*")
                .eq("token", token).limit(1).execute().data or [])
    except Exception:
        return None
    return rows[0] if rows and rows[0].get("active") else None


def on_duty(s: dict) -> bool:
    """The switch is on AND was turned on today: a forgotten switch ends by itself at midnight."""
    return bool(s.get("on_duty")) and str(s.get("duty_at") or "") >= _day_start_utc(_today())


# What the owner lets each salesman do; all on unless switched off (migration 076's salesmen.perms).
PERMS = {"dues": True, "collect": True, "bills": True, "rates": True}


def can(s: dict) -> dict:
    return {**PERMS, **{k: bool(v) for k, v in (s.get("perms") or {}).items() if k in PERMS}}


def set_perms(db, business_id: str, s: dict, change: dict) -> dict:
    """Switch some of a salesman's permissions; the rest stay as they were."""
    perms = {**can(s), **{k: bool(v) for k, v in change.items() if k in PERMS}}
    db.table("salesmen").update({"perms": perms}).eq("id", s["id"]).eq("business_id", business_id).execute()
    return perms


def _place(lat, lng) -> dict:
    """{lat, lng} rounded to about a metre, or {} when it is not a real position."""
    try:
        la, ln = float(lat), float(lng)
    except (TypeError, ValueError):
        return {}
    return {"lat": round(la, 5), "lng": round(ln, 5)} if -90 <= la <= 90 and -180 <= ln <= 180 else {}


def set_duty(db, s: dict, on: bool | None, lat=None, lng=None, keep_location: bool = False) -> None:
    """on True/False = the switch moved; None = only "I am here now", ignored once they are off."""
    now = _dt.datetime.now(_dt.timezone.utc).isoformat()
    place = _place(lat, lng) if keep_location else {}
    patch = {"last_lat": place["lat"], "last_lng": place["lng"], "last_seen_at": now} if place else {}
    if on is not None:
        patch.update(on_duty=on, duty_at=now)
    if not patch:
        return
    q = db.table("salesmen").update(patch).eq("id", s["id"])
    if on is None:
        q = q.eq("on_duty", True)
    q.execute()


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


def party(db, business_id: str, salesman_id: str, client_id: str) -> dict | None:
    """One of the salesman's parties: open bills, what they last paid for each item, and a pay link to share."""
    if not owns(db, business_id, salesman_id, client_id):
        return None
    bills = (db.table("bills").select("invoice_number, invoice_date, due_date, outstanding")
             .eq("business_id", business_id).eq("client_id", client_id)
             .in_("status", ["pending", "partial", "overdue"]).order("invoice_date").execute().data or [])
    rates: dict[str, float] = {}
    try:
        for r in (db.table("bill_lines").select("item_name, rate, invoice_date").eq("business_id", business_id)
                  .eq("client_id", client_id).order("invoice_date", desc=True).limit(300).execute().data or []):
            if r.get("rate"):
                rates.setdefault(r["item_name"], float(r["rate"]))
    except Exception:                              # before migration 069
        pass
    owed = sum((Decimal(str(b.get("outstanding") or 0)) for b in bills), Decimal(0))
    vpa = (db.table("businesses").select("upi_vpa").eq("id", business_id).limit(1).execute().data or [{}])[0].get("upi_vpa")
    link = upi.pay_page_url(business_id, owed, f"{len(bills)} bills", client_id=client_id) if vpa and owed > 0 else None
    return {"bills": bills, "rates": rates, "pay_link": link, "number_wanted": number_wanted(db, business_id, client_id)}


def number_wanted(db, business_id: str, client_id: str) -> bool:
    """No WhatsApp number, or one our messages do not get through to: the only time a salesman may set it. A number
    that works stays the owner's, so nobody can quietly turn a customer's reminders to another phone."""
    from app.services import reach
    c = ((db.table("clients").select("whatsapp_number").eq("id", client_id).eq("business_id", business_id).limit(1)
          .execute()).data or [{}])[0]
    return not c.get("whatsapp_number") or reach.key(c["whatsapp_number"]) in reach.bad_phones(db, business_id, _today())


def items(db, business_id: str) -> list[dict]:
    """The shop's items for the bill screen: name, unit and list price. Never the stock value or cost."""
    out: list[dict] = []
    try:
        while True:
            rows = (db.table("stock_items").select("name, unit, rate").eq("business_id", business_id)
                    .eq("active", True).order("name").range(len(out), len(out) + 999).execute().data or [])
            out += rows
            if len(rows) < 1000:
                return out
    except Exception:
        return out


def plans_ahead(db, business_id: str, salesman_id: str | None = None, back: int = 0) -> list[dict]:
    """Visits the owner planned from `back` days ago to two weeks ahead: [{salesman_id, client_id, day, note}]."""
    today = _today()
    try:
        q = (db.table("salesman_plans").select("salesman_id, client_id, day, note").eq("business_id", business_id)
             .gte("day", (today - _dt.timedelta(days=back)).isoformat())
             .lt("day", (today + _dt.timedelta(days=15)).isoformat()))
        if salesman_id:
            q = q.eq("salesman_id", salesman_id)
        return q.order("day").execute().data or []
    except Exception:
        return []


def set_plan(db, business_id: str, salesman_id: str, day: str, client_ids: list[str], note: str = "") -> None:
    """The salesman's planned visits for one day become exactly these parties (their own ones only)."""
    d = _dt.date.fromisoformat(day[:10])
    if not (_today() <= d <= _today() + _dt.timedelta(days=14)):
        raise ValueError("Pick a day in the next two weeks.")
    mine = {c for c, s in assigned(db, business_id).items() if s == salesman_id}
    want = [c for c in dict.fromkeys(client_ids) if c in mine][:100]
    (db.table("salesman_plans").delete().eq("business_id", business_id).eq("salesman_id", salesman_id)
       .eq("day", d.isoformat()).execute())
    if want:
        db.table("salesman_plans").insert([{"business_id": business_id, "salesman_id": salesman_id, "client_id": c,
                                            "day": d.isoformat(), "note": (note or "").strip()[:200] or None}
                                           for c in want]).execute()


AGENDA_LATE = 10                                 # the oldest dues worth a visit, after plans and promises


def agenda(db, business_id: str, salesman_id: str, parties: list[dict]) -> list[dict]:
    """What to do, most useful first: visits the owner planned, money promised, customers who ignore every
    reminder, then the oldest dues.

    [{client_id, why: plan|promise|silent|late, day, note}], one line per party; day is when it is for."""
    today = _today().isoformat()
    by_id = {p["id"]: p for p in parties}
    out: dict[str, dict] = {}
    visited: dict[str, str] = {}                 # party -> last IST day something was logged there
    try:
        since = _day_start_utc(_today() - _dt.timedelta(days=7))
        for v in (db.table("salesman_visits").select("client_id, created_at").eq("business_id", business_id)
                  .eq("salesman_id", salesman_id).gte("created_at", since).execute().data or []):
            d = _dt.datetime.fromisoformat(v["created_at"].replace("Z", "+00:00")).astimezone(IST).date().isoformat()
            visited[v["client_id"]] = max(d, visited.get(v["client_id"], ""))
    except Exception:
        pass
    for pl in sorted(plans_ahead(db, business_id, salesman_id, back=7), key=lambda r: str(r["day"])):
        cid, d = pl["client_id"], str(pl["day"])[:10]
        if cid in by_id and cid not in out and visited.get(cid, "") < d:
            out[cid] = {"client_id": cid, "why": "plan", "day": d, "note": pl.get("note")}
    soon = (_today() + _dt.timedelta(days=7)).isoformat()
    for pr in promises.open_for_business(db, business_id):
        cid, d = pr.get("client_id"), str(pr.get("promise_date") or "")[:10]
        if d and d <= soon and cid in by_id and cid not in out and by_id[cid]["due"] > 0 and visited.get(cid, "") < max(d, today):
            out[cid] = {"client_id": cid, "why": "promise", "day": d, "note": None}
    for x in followup.silent(db, business_id, _today()):          # messages are not working: somebody has to go
        if x["client_id"] in by_id and x["client_id"] not in out and by_id[x["client_id"]]["due"] > 0 and x["client_id"] not in visited:
            out[x["client_id"]] = {"client_id": x["client_id"], "why": "silent", "day": today, "note": None}
    late = sorted((p for p in parties if p["due"] > 0 and p["late_days"] > 0 and p["id"] not in out
                   and p["id"] not in visited), key=lambda p: -p["late_days"])
    for p in late[:AGENDA_LATE]:
        out[p["id"]] = {"client_id": p["id"], "why": "late", "day": today, "note": None}
    return list(out.values())


def owns(db, business_id: str, salesman_id: str, client_id: str) -> dict | None:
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
    client = owns(db, biz, sid, client_id)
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
    if keep_location:
        row.update(_place(lat, lng))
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
        promises.told(db, biz, client_id, promise, f"told {salesman['name']}: {row['note'] or ''}".strip(), "salesman")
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
        out.append({**s, "on": on_duty(s), "parties": sum(1 for v in owner.values() if v == s["id"]),
                    "visits": len(mine),
                    "collected": float(sum(Decimal(str(a.get("amount") or 0)) for a in mine if a["kind"] == "collect")),
                    "promises": sum(1 for a in mine if a.get("promised_on"))})
    return out
