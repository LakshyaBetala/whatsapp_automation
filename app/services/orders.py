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

from app.services import billing, order_match, ratebook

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
DONE = ("confirmed", "posting", "posted", "noted", "billed")
TEACH_MAX = 30                # orders read from one pasted WhatsApp chat
HISTORY = 50                  # a customer's recent orders, for "usual" and "same as last time"
BILL_GRACE_DAYS = 2           # a confirmed order with no bill after this shows as "not billed yet"
BILL_LOOKBACK_DAYS = 30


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
    """{'enabled', 'tally_write', 'auto_reply', 'shorthand'}. Off when the columns
    do not exist yet. auto_reply (desk.py: ASVA answers customers itself) needs
    enabled. shorthand = the shop's own short forms, {"bl": "black"}."""
    try:
        r = (db.table("businesses")
             .select("order_desk_enabled, order_desk_tally_write, order_desk_auto_reply, "
                     "order_desk_shorthand")
             .eq("id", business_id).limit(1).execute()).data or []
        row = r[0] if r else {}
        on = bool(row.get("order_desk_enabled"))
        short = row.get("order_desk_shorthand")
        return {"enabled": on, "tally_write": bool(row.get("order_desk_tally_write")),
                "auto_reply": on and bool(row.get("order_desk_auto_reply")),
                "shorthand": short if isinstance(short, dict) else {}}
    except Exception:
        return {"enabled": False, "tally_write": False, "auto_reply": False, "shorthand": {}}


def enabled(db, business_id: str) -> bool:
    return flags(db, business_id)["enabled"]


# ── items ──────────────────────────────────────────────────────────────────
_ITEM_COLS = "id, name, unit, stock, rate, aliases, updated_at"
_VOCAB: dict[str, tuple[float, dict]] = {}
_VOCAB_TTL = 600.0


def unit_vocab(db, business_id: str) -> dict:
    """This shop's units, as keyword arguments for order_match's readers: the
    units on its own item master plus how its trade counts (trade.py). Cached
    ten minutes, because it is read on every inbound message.

    shortcut: the cache is per process and keyed by shop, enough for the one
    uvicorn worker ASVA runs; an item-list sync shows up within ten minutes."""
    import time
    from app.services import trade
    hit = _VOCAB.get(business_id)
    if hit and time.monotonic() - hit[0] < _VOCAB_TTL:
        return hit[1]
    units: set[str] = set()
    start = 0
    try:
        while True:
            rows = (db.table("stock_items").select("unit").eq("business_id", business_id)
                    .eq("active", True).range(start, start + PAGE - 1).execute()).data or []
            units.update(r["unit"] for r in rows if r.get("unit"))
            if len(rows) < PAGE:
                break
            start += PAGE
    except Exception:
        log.debug("unit read failed (business %s)", business_id, exc_info=True)
    v = order_match.vocab(units, trade.for_business(db, business_id).measures_anywhere)
    _VOCAB[business_id] = (time.monotonic(), v)
    return v


def load_items(db, business_id: str) -> list[dict]:
    """Every active item, paged past Supabase's 1,000-row ceiling.

    Reads group_name too (migration 069); before that migration the same read
    is retried without it, so Order Desk never loses its item list over it."""
    for cols in (_ITEM_COLS + ", group_name", _ITEM_COLS):
        out: list[dict] = []
        start = 0
        try:
            while True:
                rows = (db.table("stock_items").select(cols)
                        .eq("business_id", business_id).eq("active", True)
                        .order("name").range(start, start + PAGE - 1).execute()).data or []
                out.extend(rows)
                if len(rows) < PAGE:
                    return out
                start += PAGE
        except Exception:
            log.debug("load_items failed with %s (business %s)", cols, business_id, exc_info=True)
    return []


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
            "group_name": (str(it.get("group")).strip()[:120] or None) if it.get("group") else None,
        })
    try:
        for i in range(0, len(rows), 500):
            db.table("stock_items").upsert(rows[i:i + 500], on_conflict="business_id,name").execute()
    except Exception:
        # group_name arrives with migration 069. Until it is applied the item
        # list must still sync, just without groups.
        log.warning("stock_items upsert with group failed, retrying without (business %s)",
                    business_id, exc_info=True)
        for r in rows:
            r.pop("group_name", None)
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


def apply_rates(db, business_id: str, client_id: str | None, lines: list[dict],
                items: list[dict]) -> list[dict]:
    """Put a rate on every matched line from what the shop really charges.

    A line's price is two facts, as on the shop's own invoices (ratebook.py):

      list_rate  - the shop's price list (Tally Standard Price or an upload)
                   when it has one ("list"), else the latest invoice of this
                   item to any customer ("book", dated, flagged if old)
      discount   - this customer's last discount on this item ("item"), else
                   on another item of the same brand ("brand"), else none on
                   record (None: the list rate is quoted, and what other
                   customers get is shown beside it for the owner to decide)
      rate       - list_rate less discount: what goes into the total

    A part the owner set himself ("owner") is never touched; the other part is
    still filled in. No price list and no invoice: everything stays empty and
    the owner types it. Nothing is invented and no AI is involved.

    "Did they mean" candidates are priced the same way, so the owner sees a real
    price before he picks one. The Rate Book is read twice for the whole order,
    however many lines. Mutates and returns `lines`.
    """
    list_rate = {it.get("name"): it.get("rate") for it in items if it.get("name")}
    groups = {it.get("name"): it.get("group_name") for it in items
              if it.get("name") and it.get("group_name")}
    names = [ln.get("item_name") for ln in lines]
    names += [c.get("name") for ln in lines for c in ln.get("candidates") or []]
    from app.services import trade
    prof = trade.for_business(db, business_id)
    book = ratebook.price_lines(db, business_id, client_id, names, groups,
                                prof.fresh_days, prof.qty_gap)

    def fill(row: dict, name: str) -> None:
        q, listed = book.get(name), list_rate.get(name)
        if row.get("rate_source") == "owner" and row.get("list_rate") is None:
            row["list_rate"] = row.get("rate")     # a line saved before list_rate existed
        row.pop("rate_hint", None)
        if row.get("rate_source") != "owner":
            if listed is not None:
                row.update(list_rate=float(listed), rate_source="list", rate_on=None,
                           rate_stale=False)
            elif q and q["daily"] and q["list_stale"]:
                # Priced day by day and not billed today (gold, grain, steel):
                # yesterday's rate is a loss, not a quote. The owner types
                # today's; the last one is shown beside the box.
                row.update(list_rate=None, rate_source=None, rate_on=None, rate_stale=False,
                           rate_hint={"rate": q["list_rate"], "on": q["list_on"]})
            elif q:
                row.update(list_rate=q["list_rate"], rate_source="book",
                           rate_on=q["list_on"], rate_stale=q["list_stale"])
            else:
                row.update(list_rate=None, rate_source=None, rate_on=None, rate_stale=False)
        if row.get("discount_source") != "owner":
            row.update(discount=q["discount"] if q else None,
                       discount_source=q["discount_source"] if q else None,
                       discount_on=q["discount_on"] if q else None)
        row.update(others_discount=q["others_discount"] if q else None,
                   scheme=q["scheme"] if q else None, group=groups.get(name),
                   their_last=q["their_last"] if q else None)
        row["rate"] = ratebook.net(row.get("list_rate"), row.get("discount"))

    for ln in lines:
        for c in ln.get("candidates") or []:
            if c.get("name"):
                fill(c, c["name"])
        if ln.get("item_name"):
            fill(ln, ln["item_name"])
    return lines


def line_amount(ln: dict):
    """A line's amount exactly as Tally will compute it (ratebook.line_amount)."""
    return ratebook.line_amount(ln.get("qty"), ln.get("list_rate"), ln.get("discount"), ln.get("rate"))


def _total(lines: list[dict]) -> float | None:
    amounts = [a for a in (line_amount(ln) for ln in lines) if a is not None]
    return float(sum(amounts, Decimal(0))) if amounts else None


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
    if practice:
        client = {}
    cid = client.get("id")
    parsed = order_match.order_lines(text, **unit_vocab(db, business_id))
    items = load_items(db, business_id)
    history = _history(db, business_id, cid) if cid else []
    repeat = not parsed and order_match.is_repeat(text)
    lines = _repeat_lines(history[0], items) if history and repeat else None
    if not lines and cid and repeat:
        # No Order Desk order to repeat yet: their last Tally invoice is the
        # real "last time".
        lines = _repeat_from_bill(db, business_id, cid, items) or None
    if not lines:
        if not parsed:
            parsed = [{"words": order_match.alias_key(text)[:200], "qty": None, "unit": None}]
        usual = _usual_for(db, business_id, cid, items, history)
        short = flags(db, business_id)["shorthand"]
        lines = [_line_out(ln, order_match.match(ln["words"], items, usual, short))
                 for ln in parsed]
    apply_rates(db, business_id, cid, lines, items)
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


def _history(db, business_id: str, client_id: str) -> list[dict]:
    """This customer's confirmed orders, newest first."""
    try:
        r = (db.table("orders").select("lines").eq("business_id", business_id)
             .eq("client_id", client_id).in_("status", list(DONE))
             .order("created_at", desc=True).limit(HISTORY).execute())
        return r.data or []
    except Exception:
        log.debug("order history failed (business %s)", business_id, exc_info=True)
        return []


def _usual(history: list[dict]) -> dict:
    """{item_id: how many of this customer's orders had it}."""
    seen: dict = {}
    for o in history:
        for iid in {ln.get("item_id") for ln in o.get("lines") or [] if ln.get("item_id")}:
            seen[iid] = seen.get(iid, 0) + 1
    return seen


def _usual_for(db, business_id: str, client_id: str | None, items: list[dict],
               history: list[dict]) -> dict:
    """{item_id: times this customer bought it}, from their Order Desk orders
    AND their Tally invoices (the Rate Book).

    The invoices are the real record. Without them a customer with eight
    months of purchases looks brand new to the matcher, and "1 hp panel
    kascon" stays a four-way pick even though he has only ever bought one of
    the four. With them it comes up as "what they usually take", still for the
    owner to confirm. Invoice item names are Tally's own stock item names, so
    they map to items by name exactly.
    """
    seen = _usual(history)
    if client_id:
        by_name = {it.get("name"): it.get("id") for it in items if it.get("id")}
        for u in ratebook.usual_items(db, business_id, client_id, limit=ratebook.PAGE):
            iid = by_name.get(u["item"])
            if iid:
                seen[iid] = seen.get(iid, 0) + u["times"]
    return seen


def _repeat_from_bill(db, business_id: str, client_id: str, items: list[dict]) -> list[dict]:
    """Their last Tally invoice as a new order, at today's rate. An item the
    shop no longer lists comes back unmatched, for the owner to pick."""
    by_name = {it.get("name"): it for it in items}
    out = []
    for b in ratebook.last_bill_lines(db, business_id, client_id):
        it = by_name.get(b["item"])
        ln = _line_out({"words": b["item"], "qty": b.get("qty"), "unit": b.get("unit")},
                       {"match": "repeat", "item": it} if it else {"match": "none", "item": None})
        ln["repeat_of"] = "bill"
        out.append(ln)
    return out


def _repeat_lines(last: dict, items: list[dict]) -> list[dict]:
    """The customer's last order again, at today's price and stock. An item the
    shop no longer has comes back unmatched, for the owner to pick."""
    by_id = {it.get("id"): it for it in items}
    out = []
    for ln in last.get("lines") or []:
        it = by_id.get(ln.get("item_id"))
        base = {"words": ln.get("words") or ln.get("item_name") or "", "qty": ln.get("qty"),
                "unit": ln.get("unit")}
        out.append(_line_out(base, {"match": "repeat", "item": it} if it
                             else {"match": "none", "item": None}))
    return out


async def second_read(db, business_id: str, client: dict, order: dict) -> dict:
    """What code left open (an item not found, no quantity, a message it could
    not split) gets one AI reading (order_ai.py). Code's own matches always win;
    a line the AI filled is marked "ai" for the owner to check. A line with a
    word the shop's list does not know is only ever suggested, never chosen.
    Returns the order, updated or as it was."""
    lines = order.get("lines") or []
    if all(ln.get("item_id") and ln.get("qty") for ln in lines):
        return order
    from app.services import ai_budget, order_ai
    text = order.get("raw_text") or ""
    items = load_items(db, business_id)
    short = flags(db, business_id)["shorthand"]
    try:
        with ai_budget.scope(business_id, client.get("id")):
            read = await order_ai.read(text, items, short)
    except Exception:
        log.exception("order second read failed (business %s)", business_id)
        return order
    # Fewer lines than code itself found = the model dropped something: keep code's.
    if not read or len(read) < len(order_match.order_lines(text, **unit_vocab(db, business_id))):
        return order
    cid = client.get("id")
    usual = _usual_for(db, business_id, cid, items, _history(db, business_id, cid) if cid else [])
    out = []
    for a in read:
        m = order_match.match(a["words"], items, usual, short)
        it = a["item"]
        if it and m["match"] in ("none", "pick"):
            rest = [c for c in m.get("candidates") or [] if c.get("id") != it.get("id")]
            if order_match.unknown_words(a["words"], items, short):
                m = {"match": "pick", "item": None, "candidates": [it] + rest[:2]}
            else:
                m = {"match": "ai", "item": it, "candidates": rest[:3]}
        out.append(_line_out(a, m))
    apply_rates(db, business_id, cid, out, items)
    try:
        r = (db.table("orders").update({"lines": out, "total": _total(out)})
             .eq("id", order["id"]).eq("business_id", business_id)
             .eq("status", "drafted").execute())
        return (r.data or [order])[0]
    except Exception:
        log.exception("could not save second read (business %s)", business_id)
        return order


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
    if not order:
        return None
    order = await second_read(db, business_id, client, order)
    try:                                   # "which one?" for an unclear item, if switched on
        from app.services import desk
        await desk.ask(db, client, order)
    except Exception:
        log.exception("order question failed (business %s)", business_id)
    if _notified_recently(db, business_id):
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


def edited_lines(db, business_id: str, order: dict, edits: list[dict] | None,
                 *, remember: bool = True) -> list[dict]:
    """The order's lines with the owner's fixes applied. Raises ValueError on a
    bad edit. remember=False (the bill preview) applies the same fixes without
    teaching ASVA the shop's words, because nothing has been approved yet.

    edits: one entry per line, in order: {"item_id", "qty", "rate", "discount",
    "gst_rate"}; a missing key keeps the line as it was."""
    lines = [dict(ln) for ln in order.get("lines") or []]
    edits = edits or []
    if len(edits) > len(lines):
        raise ValueError("more edits than lines")
    all_items = load_items(db, business_id) if any(e.get("item_id") for e in edits) else []
    items = {it["id"]: it for it in all_items}
    swapped = []
    for ln, e in zip(lines, edits):
        if e.get("item_id"):
            it = items.get(e["item_id"])
            if not it:
                raise ValueError("that item is not in this shop's list")
            if it["id"] != ln.get("item_id"):
                # A different item: the old line's rate belonged to the old item,
                # so it is dropped and the new item is priced afresh below.
                ln.update(item_id=it["id"], item_name=it["name"], item_unit=it.get("unit"),
                          match="pick", candidates=[], rate=None, list_rate=None,
                          rate_source=None, discount=None, discount_source=None)
                swapped.append(ln)
            if remember:
                learn(db, business_id, it["id"], ln.get("words") or "")
        if e.get("qty") is not None:
            q = float(e["qty"])
            if not 0 < q <= 1_000_000:
                raise ValueError("quantity must be more than 0")
            ln["qty"] = q
        # `rate` is the LIST rate the owner typed, `discount` his % off it: the
        # two boxes on the Fix page, the same two numbers his Tally invoice has.
        if e.get("rate") is not None:
            r = float(e["rate"])
            if not 0 <= r <= 100_000_000:
                raise ValueError("rate must be 0 or more")
            ln.update(list_rate=float(_money(r)), rate_source="owner", rate_on=None,
                      rate_stale=False)
        if e.get("discount") is not None:
            d = float(e["discount"])
            if not 0 <= d <= 100:
                raise ValueError("discount must be between 0 and 100")
            ln.update(discount=d, discount_source="owner", discount_on=None)
        if e.get("rate") is not None or e.get("discount") is not None:
            if ln.get("list_rate") is None:          # a line saved before list_rate existed
                ln["list_rate"] = ln.get("rate")
            ln["rate"] = ratebook.net(ln.get("list_rate"), ln.get("discount"))
        if e.get("gst_rate") is not None:
            g = float(e["gst_rate"])
            if g not in billing.SLABS:
                raise ValueError("pick a GST rate of 0, 5, 18 or 40%, or 3% for gold and silver")
            ln["gst_rate"] = g
    if swapped:
        apply_rates(db, business_id, order.get("client_id"), swapped, all_items)
    return lines


def bill_for(db, business_id: str, order: dict, lines: list[dict],
             charges: dict | None = None) -> dict:
    """billing.plan for these lines, with any GST rate the owner picked."""
    picked = {ln["item_name"]: ln["gst_rate"] for ln in lines
              if ln.get("item_name") and ln.get("gst_rate") is not None}
    return billing.plan(db, business_id, order.get("client_id"), lines, charges, picked)


def preview_bill(db, business_id: str, order_id: str, edits: list[dict] | None = None,
                 charges: dict | None = None) -> dict:
    """The bill as it would go into Tally, with the owner's fixes, saving nothing."""
    order = get(db, business_id, order_id)
    if not order:
        raise LookupError("order not found")
    return bill_for(db, business_id, order, edited_lines(db, business_id, order, edits,
                                                         remember=False), charges)


def confirm(db, business_id: str, order_id: str, edits: list[dict] | None = None,
            *, tally_write: bool = False, as_bill: bool = False,
            charges: dict | None = None) -> dict:
    """The owner approves the order, optionally fixing lines first.

    edits: see edited_lines. Raises ValueError on a bad edit. Returns the
    updated order with status 'confirmed' (Tally will be written) or 'noted'
    (kept as an order slip).

    as_bill: write it into Tally as a Sales Invoice instead of a Sales Order.
    The bill (GST, charges, rounding, total) is worked out here and frozen on
    the order, so Tally gets exactly what the owner saw; a bill that is not
    complete (an item with no GST rate, no Tally writing) is refused, never
    downgraded to an order slip."""
    order = get(db, business_id, order_id)
    if not order:
        raise LookupError("order not found")
    if order.get("status") not in ("drafted", "failed"):
        return order                                    # already on its way: fine
    lines = edited_lines(db, business_id, order, edits)
    # A match the owner accepted without changing is the shop's word too.
    for ln in lines:
        if ln.get("item_id") and ln.get("match") in ("single", "name"):
            learn(db, business_id, ln["item_id"], ln.get("words") or "")
    staged = {**order, "lines": lines}
    patch = {"lines": lines, "total": _total(lines), "confirmed_at": _now().isoformat(),
             "error": None}
    if as_bill:
        if is_practice(order) or not order.get("client_id"):
            raise ValueError("A practice order cannot become a bill.")
        if not tally_write:
            raise ValueError("Bills from the phone need the shop computer writing to Tally. "
                             "Switch it on in Setup first.")
        if not _ready_for_tally(staged):
            raise ValueError("Every line needs an item, a quantity and a rate before it is billed.")
        bill = bill_for(db, business_id, order, lines, charges)
        if not bill["ok"]:
            raise ValueError(bill["problem"])
        patch.update(status="confirmed", voucher_kind="invoice", bill=bill, total=bill["total"])
    else:
        patch["status"] = "confirmed" if tally_write and _ready_for_tally(staged) else "noted"
    try:
        r = (db.table("orders").update(patch).eq("id", order_id)
             .eq("business_id", business_id).in_("status", ["drafted", "failed"]).execute())
    except Exception:
        if as_bill:   # voucher_kind / bill arrive with migration 070
            log.exception("bill confirm failed (business %s)", business_id)
            raise ValueError("Bills from the phone are not set up on the server yet.")
        raise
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


def claim_confirmed(db, business_id: str, *, can_bill: bool = False) -> list[dict]:
    """Flip confirmed -> posting and hand each order out exactly once.

    can_bill=False (every desktop app built before phone billing): only Sales
    Orders are handed out; a phone bill waits for an app that can write it."""
    reclaim_stale_posting(db, business_id)
    try:
        rows = (db.table("orders").update({"status": "posting", "posting_at": _now().isoformat()})
                .eq("business_id", business_id).eq("status", "confirmed").execute()).data or []
    except Exception:
        log.exception("order claim failed (business %s)", business_id)
        return []
    bills = [r["id"] for r in rows if r.get("voucher_kind") == "invoice"]
    if bills and not can_bill:
        try:          # straight back in the queue for an app that can write bills
            (db.table("orders").update({"status": "confirmed", "posting_at": None})
               .eq("business_id", business_id).in_("id", bills).execute())
        except Exception:
            log.exception("could not return bills to the queue (business %s)", business_id)
        rows = [r for r in rows if r["id"] not in bills]
    return rows


def for_agent(order: dict) -> dict:
    created = str(order.get("confirmed_at") or order.get("created_at") or "")
    try:
        day = _dt.datetime.fromisoformat(created.replace("Z", "+00:00")).astimezone(IST)
    except ValueError:
        day = _now().astimezone(IST)
    return {
        "id": order["id"], "party_ledger": order.get("party_ledger"),
        "date": day.strftime("%Y%m%d"), "order_no": "ASVA-" + str(order["id"])[:8].upper(),
        # The list rate and the customer's discount, the way the shop's own Tally
        # invoices carry them, so a Sales Order converts into a normal invoice.
        # A line with no list rate (older orders) sends its rate and no discount.
        "lines": [{"item_name": ln["item_name"], "qty": ln["qty"],
                   "unit": ln.get("item_unit") or ln.get("unit") or "",
                   "rate": ln["list_rate"] if ln.get("list_rate") is not None else ln["rate"],
                   "discount": (ln.get("discount") or 0) if ln.get("list_rate") is not None else 0}
                  for ln in order.get("lines") or [] if ln.get("item_name")],
        # "invoice": write a Sales Invoice carrying exactly the frozen bill's
        # taxes, charges and rounding. Older agents ignore both keys and would
        # write a Sales Order, which is why the server never hands a bill to an
        # agent that has not said it can write one (tally.orders_claim).
        "kind": order.get("voucher_kind") or "order",
        "bill": order.get("bill") if order.get("voucher_kind") == "invoice" else None,
    }


def report(db, business_id: str, order_id: str, ok: bool, *,
           voucher_id: str | None = None, error: str | None = None) -> None:
    patch = ({"status": "posted", "posted_at": _now().isoformat(), "tally_voucher_id": voucher_id}
             if ok else {"status": "failed",
                         "error": (error or "Tally did not accept the order")[:500]})
    (db.table("orders").update(patch).eq("id", order_id)
       .eq("business_id", business_id).execute())


# ── sales -> collections: did a bill follow the order? ──────────────────────
def _ist_day(iso) -> str:
    try:
        return _dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(IST).date().isoformat()
    except ValueError:
        return ""


def unbilled(db, business_id: str) -> list[dict]:
    """Confirmed orders no bill has followed. Once the shop bills that customer in
    Tally (any bill dated on or after the confirm day; one bill often covers
    several orders), the order is marked 'billed' and its bill is chased like any
    other. Returns the orders still waiting after BILL_GRACE_DAYS, oldest first.
    Best-effort: [] on any error."""
    since = (_now() - _dt.timedelta(days=BILL_LOOKBACK_DAYS)).isoformat()
    try:
        rows = (db.table("orders").select("id, client_id, party_display, total, confirmed_at")
                .eq("business_id", business_id).in_("status", ["noted", "posted"])
                .gte("confirmed_at", since).order("confirmed_at").limit(PAGE).execute()).data or []
        rows = [r for r in rows if r.get("client_id")]          # practice orders have none
        if not rows:
            return []
        first = min(_ist_day(r["confirmed_at"]) for r in rows)
        bills = (db.table("bills").select("client_id, invoice_date")
                 .eq("business_id", business_id).eq("is_opening_balance", False)
                 .in_("client_id", list({r["client_id"] for r in rows}))
                 .gte("invoice_date", first).limit(PAGE).execute()).data or []
    except Exception:
        log.debug("unbilled check failed (business %s)", business_id, exc_info=True)
        return []
    last: dict = {}
    for b in bills:
        last[b["client_id"]] = max(last.get(b["client_id"], ""), str(b.get("invoice_date") or ""))
    billed = [r["id"] for r in rows if last.get(r["client_id"], "") >= _ist_day(r["confirmed_at"])]
    if billed:
        close(db, business_id, billed, billed=True)
    cutoff = (_now().astimezone(IST).date() - _dt.timedelta(days=BILL_GRACE_DAYS)).isoformat()
    return [r for r in rows if r["id"] not in billed and _ist_day(r["confirmed_at"]) <= cutoff]


def close(db, business_id: str, order_ids: list[str], *, billed: bool) -> int:
    """A confirmed order is done: billed, or the customer cancelled it."""
    try:
        r = (db.table("orders").update({"status": "billed" if billed else "rejected"})
             .eq("business_id", business_id).in_("id", order_ids)
             .in_("status", ["noted", "posted"]).execute())
        return len(r.data or [])
    except Exception:
        log.exception("could not close orders (business %s)", business_id)
        return 0


# ── sales follow-ups: who usually orders by now and has not ─────────────────
FOLLOW_WINDOW_DAYS = 180
FOLLOW_MIN_BILLS = 3
FOLLOW_MAX = 30


def reorder_due(db, business_id: str) -> list[dict]:
    """Customers whose usual gap between bills has passed without a new one.
    From the shop's own bills (so it works from day one, on Tally history):
    at least FOLLOW_MIN_BILLS billing days in the window, and the days since
    the last one are more than 1.5x their median gap (and more than a week).
    [{client_id, every_days, quiet_days, usual_amount}], biggest customers first.
    Best-effort: [] on any error."""
    today = _now().astimezone(IST).date()
    since = (today - _dt.timedelta(days=FOLLOW_WINDOW_DAYS)).isoformat()
    days: dict = {}
    spent: dict = {}
    try:
        start = 0
        # shortcut: reads at most 20,000 bills (about 110 a day); past that the
        # newest are missed and a busy customer can look quiet. Move to SQL then.
        while start < 20 * PAGE:
            rows = (db.table("bills").select("client_id, invoice_date, amount")
                    .eq("business_id", business_id).eq("is_opening_balance", False)
                    .gte("invoice_date", since).order("invoice_date")
                    .range(start, start + PAGE - 1).execute()).data or []
            for b in rows:
                if b.get("client_id") and b.get("invoice_date"):
                    days.setdefault(b["client_id"], set()).add(str(b["invoice_date"])[:10])
                    spent[b["client_id"]] = spent.get(b["client_id"], 0.0) + float(b.get("amount") or 0)
            if len(rows) < PAGE:
                break
            start += PAGE
    except Exception:
        log.debug("reorder check failed (business %s)", business_id, exc_info=True)
        return []
    out = []
    for cid, ds in days.items():
        if len(ds) < FOLLOW_MIN_BILLS:
            continue
        dates = sorted(_dt.date.fromisoformat(d) for d in ds)
        gaps = sorted((b - a).days for a, b in zip(dates, dates[1:]))
        every = gaps[len(gaps) // 2]
        quiet = (today - dates[-1]).days
        if quiet > 7 and quiet > every * 1.5:
            out.append({"client_id": cid, "every_days": every, "quiet_days": quiet,
                        "usual_amount": round(spent[cid] / len(ds), 2)})
    out.sort(key=lambda r: -r["usual_amount"])
    return out[:FOLLOW_MAX]
