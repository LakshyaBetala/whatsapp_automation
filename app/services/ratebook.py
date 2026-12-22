"""The Rate Book: how this shop really prices, learned from its own invoices.

Why it exists: Tally carries no Standard Selling Price in the shops seen so far
(RISHAB TRADING COMPANY: 1,463 items, not one priced). Nothing in Tally can say
"what do I charge this customer for this item"; only the shop's own invoices
can. Without that there is no billing from the phone and no priced order.

How the test shop prices, measured on 201 invoice lines across three months:

  amount = billed qty x list rate x (1 - discount%)      201 of 201 lines exact

  - The LIST RATE is the same for every customer (170 of 174 item-months had a
    single rate across all parties). It moves over time: 4 of 14 items repriced
    between August and November 2026, one by +112%.
  - The customer's own price is their DISCOUNT, agreed per brand (Tally stock
    group): 61 of 68 customer+brand pairs carried one fixed discount. 62% of
    lines carry one ("Royal Electricals gets 51% on Tie Closure").
  - Shipped can exceed billed: a free-goods scheme (28 sent for 25 billed).
  - Invoices add their own charges: GST, Coolie Expenses (32 of 42 invoices),
    rounding. Lines + charges = the invoice total, to the paisa.

So a quote is two facts from two different places, never one blended number:
  list rate  <- the latest invoice of this item, to ANY customer
  discount   <- this customer's last discount on this item, else on this brand
A new customer has no discount on record: they are quoted the list rate, with
what other customers get shown beside it for the owner to decide. Nothing is
averaged into a rate the shop never charged, and nothing is invented.

Every `bill_lines` row is a dated observation (migration 069), so a repricing
or a renegotiated discount needs no recompute: the next invoice is simply newer.
Everything here is SQL and arithmetic. No AI touches a price.

A missing table or column reads as "no rate book yet" and callers show nothing
rather than guessing, so migration 069 can be applied late.
"""
from __future__ import annotations

import logging
from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from typing import Optional

log = logging.getLogger(__name__)

PAGE = 1000
# What a party buys, and their discount terms, are read from the last year:
# terms are sticky, and an older record is worse than none.
RECENT_DAYS = 365
# A LIST RATE older than this is still quoted (it is the newest the shop has)
# but flagged, because rates really do move (+112% in three months, measured).
TYPICAL_DAYS = 90
SAMPLE = 60
# A discount above this is a replacement or a write-off, not a trade term (the
# test shop has a 99% capacitor line). It is never offered as someone's discount.
MAX_TERM_DISCOUNT = 90.0
# An item is sold-to-order (not stocked) when it keeps selling while stock sits
# at or below zero: the shop says yes and sources it from elsewhere.
ON_DEMAND_MIN_SALES = 3
# Ledgers that are tax or rounding, not a charge the owner decides on.
_TAXLIKE = ("gst", "cess", "round", "tcs", "tds")

_COLS = "item_name, qty, billed_qty, unit, rate, discount_pct, amount, invoice_date, client_id"


def _cut(days: int = RECENT_DAYS) -> str:
    from datetime import date, timedelta
    return (date.today() - timedelta(days=days)).isoformat()


def net(list_rate, discount) -> Optional[float]:
    """List rate less discount, to the paisa, the way Tally computes a line."""
    if list_rate is None:
        return None
    d = Decimal(str(discount or 0))
    v = Decimal(str(list_rate)) * (Decimal(100) - d) / Decimal(100)
    return float(v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def line_amount(qty, list_rate=None, discount=None, rate=None) -> Optional[Decimal]:
    """A line's amount the way Tally computes it: qty x list rate x (1 - d%),
    rounded once at the end. Multiplying by the already-rounded net price is
    wrong by paise (50 x 3.90 less 25% is 146.25 in Tally, 50 x 2.93 = 146.50),
    and a bill must match Tally to the paisa. Falls back to qty x rate for a
    line with no list rate. None when there is no quantity or no price."""
    if qty is None:
        return None
    q = Decimal(str(qty))
    if list_rate is not None:
        v = q * Decimal(str(list_rate)) * (Decimal(100) - Decimal(str(discount or 0))) / Decimal(100)
    elif rate is not None:
        v = q * Decimal(str(rate))
    else:
        return None
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# ── write ────────────────────────────────────────────────────────────────

def store_lines(db, business_id: str, bill_id: str, client_id: Optional[str],
                invoice_date: str, lines: list) -> int:
    """Save one invoice's item lines. Returns how many were written.

    Upserts on (business_id, bill_id, item_name): sync replays the whole
    financial year every run, so the same invoice arrives again and must
    overwrite its own lines. An item on the invoice twice (a second line at
    another discount, a free line) is merged into one row: quantities and
    amounts add up, the first line's rate and discount are kept.
    """
    rows: dict[str, dict] = {}
    for ln in lines or []:
        get = ln.get if isinstance(ln, dict) else lambda k, _o=ln: getattr(_o, k, None)
        name = (get("item") or "").strip()[:200]
        if not name:
            continue
        if name in rows:
            r = rows[name]
            for k, v in (("qty", get("qty")), ("billed_qty", get("billed_qty")),
                         ("amount", get("amount"))):
                if v is not None:
                    r[k] = round((r[k] or 0) + v, 3)
            continue
        disc = get("discount")
        rows[name] = {
            "business_id": business_id, "bill_id": bill_id, "client_id": client_id,
            "item_name": name, "qty": get("qty"),
            "billed_qty": get("billed_qty") if get("billed_qty") is not None else get("qty"),
            "unit": (get("unit") or None), "rate": get("rate"),
            "discount_pct": disc if disc else None,
            "amount": get("amount"), "invoice_date": invoice_date,
        }
    if not rows:
        return 0
    out = list(rows.values())
    try:
        for i in range(0, len(out), 500):
            (db.table("bill_lines")
             .upsert(out[i:i + 500], on_conflict="business_id,bill_id,item_name")
             .execute())
        return len(out)
    except Exception:
        # Never fail a sync over the rate book: the bill itself is what matters.
        log.debug("bill_lines write failed (business %s, bill %s)",
                  business_id, bill_id, exc_info=True)
        return 0


def store_charges(db, business_id: str, bill_row: dict, charges: dict) -> bool:
    """Keep the invoice's own ledger lines (GST, coolie, rounding) on the bill.
    Written only when they changed, so the year replay costs nothing."""
    clean = {str(k)[:80]: round(float(v), 2) for k, v in (charges or {}).items() if v}
    if not clean or bill_row.get("charges") == clean:
        return False
    try:
        (db.table("bills").update({"charges": clean})
         .eq("id", bill_row["id"]).eq("business_id", business_id).execute())
        bill_row["charges"] = clean
        return True
    except Exception:
        log.debug("bill charges write failed (business %s)", business_id, exc_info=True)
        return False


# ── read ─────────────────────────────────────────────────────────────────

def _rows(db, business_id: str, *, client_id: Optional[str] = None,
          item_name: Optional[str] = None, item_names: Optional[list] = None,
          days: int = RECENT_DAYS, limit: int = SAMPLE) -> list[dict]:
    """bill_lines newest first. [] on any failure (no table yet, network)."""
    try:
        q = (db.table("bill_lines").select(_COLS)
             .eq("business_id", business_id).gte("invoice_date", _cut(days)))
        if client_id:
            q = q.eq("client_id", client_id)
        if item_name:
            q = q.eq("item_name", item_name)
        if item_names:
            q = q.in_("item_name", item_names)
        return (q.order("invoice_date", desc=True).limit(limit).execute()).data or []
    except Exception:
        log.debug("bill_lines read failed (business %s)", business_id, exc_info=True)
        return []


def _is_term(r: dict) -> bool:
    """A row whose discount is a real trade term (no discount counts: 0%)."""
    d = r.get("discount_pct")
    return d is None or float(d) <= MAX_TERM_DISCOUNT


def _pct(r: dict) -> float:
    return float(r.get("discount_pct") or 0)


VOLATILE_DAYS = 5      # an item's last 5 billing days...
VOLATILE_RATES = 3     # ...at 3 or more different list rates = priced daily


def volatile(rated: list[dict]) -> bool:
    """Does this item's list rate move from one billing day to the next?

    Gold, silver, grain, steel and copper-linked goods reprice daily. Measured
    on the item's own bills, not on what trade the owner picked, so a jeweller's
    gold lines are daily while their "Making Charges" line is not, and an
    electricals shop's copper wire is caught too if it moves that fast."""
    by_day: dict = {}
    for r in rated:                       # newest first: first per day = that day's last
        d = r.get("invoice_date")
        if d not in by_day:
            by_day[d] = float(r["rate"])
        if len(by_day) >= VOLATILE_DAYS:
            break
    return len(by_day) >= VOLATILE_RATES and len(set(by_day.values())) >= VOLATILE_RATES


def quote(name: str, item_rows: list[dict], party_rows: list[dict],
          client_id: Optional[str], group_of: dict,
          fresh_days: int = TYPICAL_DAYS, qty_gap: str = "free_goods") -> Optional[dict]:
    """Pure: the quote for one item. None if the item was never billed.

    item_rows  - this item's lines, every customer, newest first
    party_rows - this customer's lines, every item, newest first
    group_of   - {item name: stock group}
    fresh_days - how long a billed list rate stays quotable in this trade
                 (trade.py); 0 = only a bill made today
    qty_gap    - what shipped > billed means in this trade: "free_goods" is
                 reported as a scheme, anything else is not

    {rate, list_rate, list_on, list_stale, daily, discount, discount_source,
     discount_on, their_last, others_discount, scheme, source, n}

    daily: the item is priced day by day (by its trade, or because its own rate
    keeps moving). A daily item with a stale list rate must not be quoted: the
    caller leaves the rate for the owner and shows this one as the last known.

    discount_source: "item"  - their own last discount on this very item
                     "brand" - their last discount on another item of its group
                     None    - none on record: list rate quoted, discount None
    """
    rated = [r for r in item_rows if r.get("rate")]
    if not rated:
        return None
    latest = rated[0]
    list_rate, list_on = float(latest["rate"]), latest.get("invoice_date")
    daily = fresh_days <= 0 or volatile(rated)
    fresh = 0 if daily else fresh_days

    disc = dsrc = don = their_last = None
    if client_id:
        mine = next((r for r in item_rows
                     if r.get("client_id") == client_id and _is_term(r)), None)
        if mine:
            disc, dsrc, don = _pct(mine), "item", mine.get("invoice_date")
            # The list rate moved since they last bought it: say so, because
            # this is exactly when a customer says "last time it was 2,600".
            if mine.get("rate") and float(mine["rate"]) != list_rate:
                their_last = {"rate": float(mine["rate"]), "on": mine.get("invoice_date")}
        else:
            g = group_of.get(name)
            sib = next((r for r in party_rows if g and group_of.get(r.get("item_name")) == g
                        and _is_term(r)), None) if g else None
            if sib:
                disc, dsrc, don = _pct(sib), "brand", sib.get("invoice_date")

    # What other customers get on this item: each one's latest, then the median.
    latest_by_party: dict = {}
    for r in item_rows:
        c = r.get("client_id")
        if c and c != client_id and c not in latest_by_party and _is_term(r):
            latest_by_party[c] = _pct(r)
    others = round(median(latest_by_party.values()), 2) if latest_by_party else None

    def _free(r):
        q, b = r.get("qty"), r.get("billed_qty")
        return q is not None and b is not None and float(q) > float(b) > 0
    sch = None
    if qty_gap == "free_goods":          # jewellery: shipped > billed is gross vs net weight
        sch = (next((r for r in item_rows if r.get("client_id") == client_id and _free(r)), None)
               if client_id else None) or next((r for r in item_rows if _free(r)), None)
    scheme = ({"shipped": float(sch["qty"]), "billed": float(sch["billed_qty"]),
               "on": sch.get("invoice_date"), "theirs": sch.get("client_id") == client_id}
              if sch else None)

    return {
        "rate": net(list_rate, disc), "list_rate": list_rate, "list_on": list_on,
        "list_stale": bool(list_on and str(list_on) < _cut(fresh)), "daily": daily,
        "discount": disc, "discount_source": dsrc, "discount_on": don,
        "their_last": their_last, "others_discount": others, "scheme": scheme,
        "source": "party" if dsrc else "shop", "n": len(rated),
    }


def price_lines(db, business_id: str, client_id: Optional[str],
                item_names: list, groups: Optional[dict] = None,
                fresh_days: int = TYPICAL_DAYS, qty_gap: str = "free_goods") -> dict[str, dict]:
    """quote() for every item of an order: {item_name: quote}. Items never
    billed are absent. Two reads for the whole order (the items; this customer's
    lines for brand discounts), however many lines it has: orders run to 28.
    fresh_days / qty_gap come from the shop's trade (trade.py).
    """
    names = sorted({n for n in item_names if n})
    if not names:
        return {}
    groups = groups or {}
    item_rows = _rows(db, business_id, item_names=names, limit=PAGE)
    party_rows = (_rows(db, business_id, client_id=client_id, limit=PAGE)
                  if client_id and groups else [])
    by_item: dict[str, list] = {}
    for r in item_rows:
        by_item.setdefault(r.get("item_name"), []).append(r)
    out = {}
    for n in names:
        q = quote(n, by_item.get(n, []), party_rows, client_id, groups, fresh_days, qty_gap)
        if q:
            out[n] = q
    return out


def price_line(db, business_id: str, client_id: Optional[str], item_name: str,
               groups: Optional[dict] = None, fresh_days: int = TYPICAL_DAYS,
               qty_gap: str = "free_goods") -> Optional[dict]:
    """quote() for one item."""
    return price_lines(db, business_id, client_id, [item_name], groups,
                       fresh_days, qty_gap).get(item_name)


def typical_rate(db, business_id: str, item_name: str) -> Optional[dict]:
    """The item's list rate over the last TYPICAL_DAYS: {rate, low, high, n}.
    The median, so one mistyped invoice cannot move it."""
    rates = [float(r["rate"]) for r in
             _rows(db, business_id, item_name=item_name, days=TYPICAL_DAYS) if r.get("rate")]
    if not rates:
        return None
    return {"rate": round(median(rates), 2), "low": min(rates), "high": max(rates),
            "n": len(rates)}


def usual_items(db, business_id: str, client_id: str, limit: int = 12) -> list[dict]:
    """This party's usual basket, most-bought first: {item, times, qty, unit,
    list_rate, discount, last}. `qty` is their usual billed quantity (median),
    so "send the usual" has a size."""
    agg: dict[str, dict] = {}
    for r in _rows(db, business_id, client_id=client_id, limit=PAGE):
        name = r.get("item_name")
        if not name:
            continue
        a = agg.setdefault(name, {"item": name, "times": 0, "qtys": [], "unit": r.get("unit"),
                                  "list_rate": None, "discount": None,
                                  "last": r.get("invoice_date")})
        a["times"] += 1
        q = r.get("billed_qty") if r.get("billed_qty") is not None else r.get("qty")
        if q:
            a["qtys"].append(float(q))
        if a["list_rate"] is None and r.get("rate"):     # newest first: first seen = latest
            a["list_rate"] = float(r["rate"])
            a["discount"] = _pct(r) if _is_term(r) else None
    out = []
    for a in sorted(agg.values(), key=lambda a: (-a["times"], a["item"]))[:limit]:
        qs = a.pop("qtys")
        a["qty"] = median(qs) if qs else None
        out.append(a)
    return out


def last_bill_lines(db, business_id: str, client_id: str) -> list[dict]:
    """The item lines of this party's most recent invoice, for "same as last
    time" when there is no earlier Order Desk order to repeat. [] if none."""
    try:
        rows = (db.table("bill_lines")
                .select("bill_id, item_name, qty, billed_qty, unit, rate, discount_pct, invoice_date")
                .eq("business_id", business_id).eq("client_id", client_id)
                .gte("invoice_date", _cut(RECENT_DAYS))
                .order("invoice_date", desc=True).limit(200).execute()).data or []
    except Exception:
        log.debug("last bill read failed (business %s)", business_id, exc_info=True)
        return []
    if not rows:
        return []
    # Lines of one invoice share its date, so they sit together at the top; two
    # bills on the same day are told apart by bill_id.
    bill = rows[0].get("bill_id")
    return [{"item": r["item_name"],
             "qty": r.get("billed_qty") if r.get("billed_qty") is not None else r.get("qty"),
             "unit": r.get("unit"), "rate": r.get("rate"), "discount": r.get("discount_pct")}
            for r in rows if r.get("bill_id") == bill and r.get("item_name")]


def usual_charges(db, business_id: str, client_id: Optional[str] = None) -> dict[str, dict]:
    """The charges a bill usually carries, tax and rounding left out:
    {"Coolie Expenses": {"amount": 77.0, "share": 0.76}}. `share` is how often
    it appears. This customer's own bills when they have enough, else the shop's.
    """
    def read(cid):
        try:
            q = (db.table("bills").select("charges").eq("business_id", business_id)
                 .gte("invoice_date", _cut(TYPICAL_DAYS)))
            if cid:
                q = q.eq("client_id", cid)
            return [r.get("charges") for r in
                    (q.order("invoice_date", desc=True).limit(200).execute()).data or []]
        except Exception:
            log.debug("bill charges read failed (business %s)", business_id, exc_info=True)
            return []
    bills = read(client_id) if client_id else []
    if len(bills) < 3:
        bills = read(None)
    if not bills:
        return {}
    seen: dict[str, list] = {}
    for ch in bills:
        for k, v in (ch or {}).items():
            if not any(t in k.lower() for t in _TAXLIKE) and v:
                seen.setdefault(k, []).append(float(v))
    return {k: {"amount": round(median(v), 2), "share": round(len(v) / len(bills), 2)}
            for k, v in seen.items()}


def fulfilment(db, business_id: str, item_name: str) -> str:
    """'stocked', 'on_demand' or 'unknown'.

    An item that keeps selling while Tally shows no stock is being sourced to
    order - the shop says yes and gets it from elsewhere. The order desk should
    not tell a customer an on-demand line is ready the way it would a line off
    the shelf. Derived, not asked for, and no AI.

    shortcut: compares sales against stock as it stands NOW, not as it stood on
    each invoice date. A line that sold out this week reads as on_demand until
    it is restocked; store a stock snapshot per sync if that misleads.
    """
    sales = len(_rows(db, business_id, item_name=item_name, limit=ON_DEMAND_MIN_SALES + 1))
    if sales < ON_DEMAND_MIN_SALES:
        return "unknown"
    try:
        row = (db.table("stock_items").select("stock")
               .eq("business_id", business_id).eq("name", item_name)
               .limit(1).execute()).data or []
    except Exception:
        log.debug("stock read failed (business %s)", business_id, exc_info=True)
        return "unknown"
    if not row or row[0].get("stock") is None:
        return "unknown"
    return "on_demand" if float(row[0]["stock"]) <= 0 else "stocked"


def coverage(db, business_id: str) -> dict:
    """How much rate book a shop has: for the day-14 report, and to decide
    whether priced orders can be switched on at all."""
    try:
        n = (db.table("bill_lines").select("id", count="exact")
             .eq("business_id", business_id).limit(1).execute()).count or 0
    except Exception:
        log.debug("bill_lines count failed (business %s)", business_id, exc_info=True)
        return {"lines": 0, "ready": False}
    return {"lines": int(n), "ready": int(n) >= 50}
