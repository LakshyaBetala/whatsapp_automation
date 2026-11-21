"""Order Desk: orders from a shop's customers, on the shop's own WhatsApp.

Flow (docs/PLAN-2026-11-21-order-desk.md):

  1. A known customer sends "20 box finolex 2.5 sqmm". capture() turns it into an
     order with each line matched to the shop's items (order_match.py, code only).
  2. The owner sees one card in the phone app and confirms, fixes or rejects it.
     Nothing goes to the customer before that tap.
  3. On confirm, every item the owner picked is remembered as the shop's word for
     it, the customer gets "order noted", and the order is either kept as an order
     slip ('noted') or, for a Tally shop with writing switched on, handed to the
     desktop app to post as a Sales Order ('confirmed' -> 'posting' -> 'posted').

The Tally half copies the payment queue (receipts_queue.py) on purpose: claim
before posting, so a lost report can never write the same order twice, and hand
back anything stuck in 'posting'.

Every read and write is scoped by business_id. Every function is best-effort
where the caller cannot do anything with an error, and says so.
"""
from __future__ import annotations

import datetime as _dt
import logging
from decimal import Decimal, ROUND_HALF_UP

from app.services import order_match

log = logging.getLogger(__name__)

IST = _dt.timezone(_dt.timedelta(hours=5, minutes=30))
OPEN = ("drafted", "confirmed", "posting", "failed")
POSTING_STALE_MINUTES = 10
NOTICE_GAP_MINUTES = 10        # owner hears about new orders at most this often
PAGE = 1000                    # Supabase returns at most 1,000 rows per call
REPLIES_INCLUDED = 1000        # "order noted" replies a month in Sales; past it they use the
                               # shop's message allowance (Meta's free service replies per number)
PRACTICE = "Practice order"    # pasted by the owner at setup: no customer, no reply, never Tally
SETUP_ORDERS = 20              # Day 0 step 5: confirmed orders before the shop counts as set up
DONE = ("confirmed", "posting", "posted", "noted")


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _money(x) -> Decimal:
    try:
        return Decimal(str(x if x is not None else 0)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        return Decimal("0.00")


# ── switches ───────────────────────────────────────────────────────────────
def flags(db, business_id: str) -> dict:
    """{'enabled', 'tally_write'}. Off when the columns do not exist yet."""
    try:
        r = (db.table("businesses").select("order_desk_enabled, order_desk_tally_write")
             .eq("id", business_id).limit(1).execute()).data or []
        row = r[0] if r else {}
        return {"enabled": bool(row.get("order_desk_enabled")),
                "tally_write": bool(row.get("order_desk_tally_write"))}
    except Exception:
        return {"enabled": False, "tally_write": False}


def enabled(db, business_id: str) -> bool:
    return flags(db, business_id)["enabled"]


# ── items ──────────────────────────────────────────────────────────────────
def load_items(db, business_id: str) -> list[dict]:
    """Every active item, paged past Supabase's 1,000-row ceiling."""
    out: list[dict] = []
    start = 0
    try:
        while True:
            rows = (db.table("stock_items")
                    .select("id, name, unit, stock, rate, aliases, updated_at")
                    .eq("business_id", business_id).eq("active", True)
                    .order("name").range(start, start + PAGE - 1).execute()).data or []
            out.extend(rows)
            if len(rows) < PAGE:
                return out
            start += PAGE
    except Exception:
        log.debug("load_items failed (business %s)", business_id, exc_info=True)
        return out


def store_items(db, business_id: str, items: list[dict], source: str) -> int:
    """Replace this source's item list with `items` ([{name, unit, rate, stock}]).

    Items missing from the new list are switched off, not deleted, so an item the
    shop stops selling keeps its learned words if it comes back. Learned words
    (aliases) are never overwritten here."""
    if source not in ("tally", "upload"):
        raise ValueError("source must be tally or upload")
    stamp = _now().isoformat()
    rows, seen = [], set()
    for it in items or []:
        name = str(it.get("name") or "").strip()[:200]
        if not name or name in seen:
            continue
        seen.add(name)
        rows.append({
            "business_id": business_id, "name": name,
            "unit": (str(it.get("unit")).strip()[:20] or None) if it.get("unit") else None,
            "rate": float(_money(it["rate"])) if it.get("rate") not in (None, "") else None,
            "stock": float(it["stock"]) if it.get("stock") not in (None, "") else None,
            "source": source, "active": True, "updated_at": stamp,
        })
    for i in range(0, len(rows), 500):
        db.table("stock_items").upsert(rows[i:i + 500], on_conflict="business_id,name").execute()
    (db.table("stock_items").update({"active": False})
       .eq("business_id", business_id).eq("source", source).lt("updated_at", stamp).execute())
    return len(rows)


def search_items(db, business_id: str, q: str, limit: int = 20) -> list[dict]:
    """Items whose name contains every word typed, for the owner's picker."""
    want = order_match.norm(q).split()
    hits = [it for it in load_items(db, business_id)
            if all(w in order_match.norm(it.get("name")) for w in want)]
    return [_item_out(it) for it in hits[:limit]]


def learn(db, business_id: str, item_id: str, words: str) -> bool:
    """Remember the customer's words as the shop's name for this item."""
    key = order_match.alias_key(words)
    if not key or not item_id:
        return False
    try:
        r = (db.table("stock_items").select("aliases").eq("id", item_id)
             .eq("business_id", business_id).limit(1).execute()).data or []
        if not r:
            return False
        have = list(r[0].get("aliases") or [])
        if key in have:
            return True
        (db.table("stock_items").update({"aliases": (have + [key])[-50:]})
           .eq("id", item_id).eq("business_id", business_id).execute())
        return True
    except Exception:
        log.debug("learn failed (item %s)", item_id, exc_info=True)
        return False


def _item_out(it: dict) -> dict:
    return {"id": it.get("id"), "name": it.get("name"), "unit": it.get("unit"),
            "rate": float(it["rate"]) if it.get("rate") is not None else None,
            "stock": float(it["stock"]) if it.get("stock") is not None else None,
            "stock_as_of": it.get("updated_at")}


# ── capture ────────────────────────────────────────────────────────────────
def _line_out(ln: dict, m: dict) -> dict:
    it = m.get("item")
    return {
        "words": ln["words"], "qty": ln["qty"], "unit": ln.get("unit"),
        "item_id": it.get("id") if it else None,
        "item_name": it.get("name") if it else None,
        "item_unit": it.get("unit") if it else None,
        "rate": float(it["rate"]) if it and it.get("rate") is not None else None,
        "stock": float(it["stock"]) if it and it.get("stock") is not None else None,
        "stock_as_of": it.get("updated_at") if it else None,
        "match": m["match"],
        "candidates": [_item_out(c) for c in m.get("candidates") or []],
    }


def _total(lines: list[dict]) -> float | None:
    priced = [ln for ln in lines if ln.get("rate") is not None and ln.get("qty")]
    if not priced:
        return None
    return float(sum((_money(ln["qty"]) * _money(ln["rate"]) for ln in priced), Decimal(0)))


def capture(db, business_id: str, client: dict, text: str, *,
            practice: bool = False) -> dict | None:
    """Turn a customer's message into a drafted order. Returns the row, or None
    when the message has no line code can read AND nothing to show the owner.

    A message the AI called an order but code cannot split into lines still
    becomes an order with one unmatched line, so the owner sees it and fixes it
    instead of it disappearing."""
    text = str(text or "").strip()
    if not text:
        return None
    parsed = order_match.parse_lines(text)
    if not parsed:
        parsed = [{"words": order_match.alias_key(text)[:200], "qty": None, "unit": None}]
    items = load_items(db, business_id)
    lines = [_line_out(ln, order_match.match(ln["words"], items)) for ln in parsed]
    if practice:
        client = {}
    row = {
        "business_id": business_id, "client_id": client.get("id"),
        "party_display": PRACTICE if practice else client.get("name"),
        "party_ledger": client.get("name"),
        "raw_text": text[:order_match.MAX_TEXT], "lines": lines,
        "total": _total(lines), "status": "drafted",
    }
    try:
        r = db.table("orders").insert(row).execute()
        return (r.data or [row])[0]
    except Exception:
        log.exception("could not store order (business %s)", business_id)
        return None


def is_practice(order: dict) -> bool:
    return order.get("party_display") == PRACTICE and not order.get("client_id")


def _month_start_utc() -> str:
    m = _now().astimezone(IST).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return m.astimezone(_dt.timezone.utc).isoformat()


def _count(q) -> int:
    try:
        return q.limit(1).execute().count or 0
    except Exception:
        return 0


def replies_this_month(db, business_id: str) -> int:
    """Customers told "order noted" since the 1st (IST). Bounds the running cost:
    past REPLIES_INCLUDED a reply is metered against the shop's allowance."""
    return _count(db.table("orders").select("id", count="exact").eq("business_id", business_id)
                  .eq("reply_sent", True).gte("confirmed_at", _month_start_utc()))


def confirmed_count(db, business_id: str) -> int:
    """Orders the owner has confirmed, ever, practice ones included: Day 0 progress."""
    return _count(db.table("orders").select("id", count="exact").eq("business_id", business_id)
                  .in_("status", list(DONE)))


def summary(order: dict) -> str:
    """One line for the owner: '20 box Finolex 2.5 Sqmm, 10 box Havells 1.5'."""
    parts = []
    for ln in order.get("lines") or []:
        q = ln.get("qty")
        qty = (f"{q:g} {ln.get('unit') or ''}".strip() + " ") if q else ""
        parts.append(qty + (ln.get("item_name") or ln.get("words") or "?"))
    s = ", ".join(parts)
    return s if len(s) <= 140 else s[:137] + "..."


def _notified_recently(db, business_id: str) -> bool:
    since = (_now() - _dt.timedelta(minutes=NOTICE_GAP_MINUTES)).isoformat()
    try:
        r = (db.table("messages").select("id").eq("business_id", business_id)
             .eq("template_name", "order_new").gte("created_at", since)
             .limit(1).execute()).data
        return bool(r)
    except Exception:
        return False


async def capture_and_tell(db, client: dict, text: str) -> dict | None:
    """capture() + one short heads-up to the owner, at most every ten minutes,
    so a busy morning is one message, not twenty. The customer hears nothing."""
    business_id = client.get("business_id")
    order = capture(db, business_id, client, text)
    if not order or _notified_recently(db, business_id):
        return order
    try:
        from app.services import whatsapp
        from app.services.bot import _app_link
        tok = ((db.table("businesses").select("agent_token").eq("id", business_id)
                .limit(1).execute()).data or [{}])[0].get("agent_token") or ""
        await whatsapp.notify_owner(
            business_id,
            f"New order from {client.get('name') or 'a customer'}: {summary(order)}. "
            f"Nothing has been sent to them. Confirm it in the app: {_app_link(tok)}",
            template_name="order_new", client_id=client.get("id"))
    except Exception:
        log.exception("order notice failed (business %s)", business_id)
    return order


# ── the owner ──────────────────────────────────────────────────────────────
def get(db, business_id: str, order_id: str) -> dict | None:
    try:
        r = (db.table("orders").select("*").eq("id", order_id)
             .eq("business_id", business_id).limit(1).execute()).data or []
        return r[0] if r else None
    except Exception:
        return None


def list_for_owner(db, business_id: str) -> list[dict]:
    """Orders still needing the owner or still on their way to Tally, newest first."""
    try:
        r = (db.table("orders").select("*").eq("business_id", business_id)
             .in_("status", list(OPEN)).order("created_at", desc=True)
             .limit(50).execute())
        return r.data or []
    except Exception:
        log.debug("list_for_owner failed (business %s)", business_id, exc_info=True)
        return []


def _ready_for_tally(order: dict) -> bool:
    lines = order.get("lines") or []
    return bool(lines) and bool(order.get("party_ledger")) and all(
        ln.get("item_name") and (ln.get("qty") or 0) > 0 and (ln.get("rate") or 0) > 0
        for ln in lines)


def confirm(db, business_id: str, order_id: str, edits: list[dict] | None = None,
            *, tally_write: bool = False) -> dict:
    """The owner approves the order, optionally fixing lines first.

    edits: one entry per line, in order: {"item_id", "qty", "rate"}; a missing
    key keeps the line as it was. Raises ValueError on a bad edit. Returns the
    updated order with status 'confirmed' (Tally will be written) or 'noted'
    (kept as an order slip)."""
    order = get(db, business_id, order_id)
    if not order:
        raise LookupError("order not found")
    if order.get("status") not in ("drafted", "failed"):
        return order                                    # already on its way: fine
    lines = [dict(ln) for ln in order.get("lines") or []]
    edits = edits or []
    if len(edits) > len(lines):
        raise ValueError("more edits than lines")
    items = {it["id"]: it for it in load_items(db, business_id)} if any(
        e.get("item_id") for e in edits) else {}
    for ln, e in zip(lines, edits):
        if e.get("item_id"):
            it = items.get(e["item_id"])
            if not it:
                raise ValueError("that item is not in this shop's list")
            if it["id"] != ln.get("item_id"):
                ln.update(item_id=it["id"], item_name=it["name"], item_unit=it.get("unit"),
                          match="pick", candidates=[],
                          rate=float(it["rate"]) if it.get("rate") is not None else ln.get("rate"))
            learn(db, business_id, it["id"], ln.get("words") or "")
        if e.get("qty") is not None:
            q = float(e["qty"])
            if not 0 < q <= 1_000_000:
                raise ValueError("quantity must be more than 0")
            ln["qty"] = q
        if e.get("rate") is not None:
            r = float(e["rate"])
            if not 0 <= r <= 100_000_000:
                raise ValueError("rate must be 0 or more")
            ln["rate"] = float(_money(r))
    # A match the owner accepted without changing is the shop's word too.
    for ln in lines:
        if ln.get("item_id") and ln.get("match") in ("single", "name"):
            learn(db, business_id, ln["item_id"], ln.get("words") or "")
    staged = {**order, "lines": lines}
    status = "confirmed" if tally_write and _ready_for_tally(staged) else "noted"
    patch = {"lines": lines, "total": _total(lines), "status": status,
             "confirmed_at": _now().isoformat(), "error": None}
    r = (db.table("orders").update(patch).eq("id", order_id)
         .eq("business_id", business_id).in_("status", ["drafted", "failed"]).execute())
    return (r.data or [{**order, **patch}])[0]


def reject(db, business_id: str, order_id: str) -> bool:
    r = (db.table("orders").update({"status": "rejected"}).eq("id", order_id)
         .eq("business_id", business_id).in_("status", ["drafted", "failed"]).execute())
    return bool(r.data)


def mark_replied(db, business_id: str, order_id: str) -> None:
    try:
        (db.table("orders").update({"reply_sent": True}).eq("id", order_id)
           .eq("business_id", business_id).execute())
    except Exception:
        pass


def reply_text(order: dict, shop: str) -> str:
    """What the customer gets after the owner confirms. Facts only: no offer, no
    'try ASVA', so WhatsApp keeps it a service reply and not a marketing one."""
    from app.services.templates import inr_digits
    rows = []
    for ln in order.get("lines") or []:
        q = ln.get("qty")
        what = ln.get("item_name") or ln.get("words") or "item"
        unit = ln.get("item_unit") or ln.get("unit") or ""
        row = (f"{q:g} {unit} ".replace("  ", " ") if q else "") + what
        if q and ln.get("rate") is not None:
            row += f" @ Rs {inr_digits(_money(ln['rate']))}"
        rows.append("- " + row.strip())
    total = order.get("total")
    tail = f"\nTotal: Rs {inr_digits(_money(total))}" if total else ""
    return f"Order noted:\n" + "\n".join(rows) + tail + f"\n\n{shop}".rstrip()


# ── the desktop app (Tally) ────────────────────────────────────────────────
def reclaim_stale_posting(db, business_id: str) -> int:
    cutoff = (_now() - _dt.timedelta(minutes=POSTING_STALE_MINUTES)).isoformat()
    try:
        r = (db.table("orders").update({"status": "confirmed",
                                        "error": "re-queued: previous post never confirmed"})
             .eq("business_id", business_id).eq("status", "posting")
             .lt("posting_at", cutoff).execute())
        return len(r.data or [])
    except Exception:
        log.exception("order reclaim failed (business %s)", business_id)
        return 0


def claim_confirmed(db, business_id: str) -> list[dict]:
    """Flip confirmed -> posting and hand each order out exactly once."""
    reclaim_stale_posting(db, business_id)
    try:
        r = (db.table("orders").update({"status": "posting", "posting_at": _now().isoformat()})
             .eq("business_id", business_id).eq("status", "confirmed").execute())
        return r.data or []
    except Exception:
        log.exception("order claim failed (business %s)", business_id)
        return []


def for_agent(order: dict) -> dict:
    created = str(order.get("confirmed_at") or order.get("created_at") or "")
    try:
        day = _dt.datetime.fromisoformat(created.replace("Z", "+00:00")).astimezone(IST)
    except ValueError:
        day = _now().astimezone(IST)
    return {
        "id": order["id"], "party_ledger": order.get("party_ledger"),
        "date": day.strftime("%Y%m%d"), "order_no": "ASVA-" + str(order["id"])[:8].upper(),
        "lines": [{"item_name": ln["item_name"], "qty": ln["qty"],
                   "unit": ln.get("item_unit") or ln.get("unit") or "",
                   "rate": ln["rate"]} for ln in order.get("lines") or []
                  if ln.get("item_name")],
    }


def report(db, business_id: str, order_id: str, ok: bool, *,
           voucher_id: str | None = None, error: str | None = None) -> None:
    patch = ({"status": "posted", "posted_at": _now().isoformat(), "tally_voucher_id": voucher_id}
             if ok else {"status": "failed",
                         "error": (error or "Tally did not accept the order")[:500]})
    (db.table("orders").update(patch).eq("id", order_id)
       .eq("business_id", business_id).execute())
