"""Billing from the phone: the bill a Sales Invoice will carry into Tally.

A bill is the order's lines (list rate less the customer's discount, priced by
the Rate Book) plus the parts the shop's own invoices carry, all learned from
those invoices, never typed into a settings page and never guessed:

  GST rate per item  - from the shop's past invoices: each invoice's tax over
                       its taxable value lands on a standard slab, and every
                       item on a clean invoice votes for that slab
  local or IGST      - from this customer's past invoices (CGST+SGST or IGST)
  ledger names       - the shop's own ("CGST", "SGST", "ROUNDED OFF +/-")
  charges            - Coolie Expenses and the like, suggested from this
                       customer's (else the shop's) usual bills, owner-editable
  rounding           - to the rupee through the shop's own round-off ledger

An item with no learned GST rate blocks the bill until the owner picks one:
a wrong GST line is a wrong GST return, so nothing here fills a rate in.

Tax is worked out per line and summed, the way Tally does it (one invoice in
the test shop: lines 26,102.13, CGST 2,349.20, where 9% of the total would be
2,349.19). shortcut: charges (coolie) are treated as untaxed, as on the test
shop's invoices; tax them if a shop's invoices show tax on freight.

The bill the owner approved is frozen on the order (migration 070) and the
desktop app writes exactly that.
"""
from __future__ import annotations

import logging
import time
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from app.services import ratebook

log = logging.getLogger(__name__)

# GST slabs a line can carry. 3 = gold and silver, 0.25 = rough diamonds,
# 40 = the 2025 slab for luxury and sin goods; 12 and 28 stay for older bills.
SLABS = (0.0, 0.25, 3.0, 5.0, 12.0, 18.0, 28.0, 40.0)
PAGE = 1000
_TTL = 600.0
_cache: dict[str, tuple[float, dict]] = {}

P = Decimal("0.01")


def _m(x) -> Decimal:
    return Decimal(str(x or 0)).quantize(P, rounding=ROUND_HALF_UP)


def kind(ledger: str) -> str:
    """What one of the invoice's own ledger lines is."""
    n = (ledger or "").lower()
    if "igst" in n:
        return "igst"
    if "cgst" in n:
        return "cgst"
    if "sgst" in n or "utgst" in n:
        return "sgst"
    if "cess" in n:
        return "cess"
    if "round" in n:
        return "round"
    return "charge"


def slab(taxable: Decimal, tax: Decimal, n_lines: int) -> Optional[float]:
    """The GST slab an invoice was taxed at, or None when no slab fits exactly
    (mixed rates on one invoice, or a manual edit). Per-line rounding can move
    the total by at most half a paisa per line per tax head."""
    if taxable <= 0:
        return None
    slack = Decimal("0.01") * (n_lines + 1)
    for s in SLABS:
        if abs(tax - taxable * Decimal(str(s)) / 100) <= slack:
            return s
    return None


def learn(db, business_id: str) -> dict:
    """Everything a bill needs from the shop's past invoices, cached ten minutes.

    {"rates": {item: slab}, "usual_rate": slab|None,
     "ledgers": {"cgst": name, "sgst": name, "igst": name, "round": name},
     "igst_clients": set, "local_clients": set, "bills_read": int}
    """
    hit = _cache.get(business_id)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    out = {"rates": {}, "usual_rate": None, "ledgers": {}, "igst_clients": set(),
           "local_clients": set(), "bills_read": 0}
    try:
        bills = (db.table("bills").select("id, client_id, charges")
                 .eq("business_id", business_id).eq("is_opening_balance", False)
                 .gte("invoice_date", ratebook._cut(ratebook.RECENT_DAYS))
                 .order("invoice_date", desc=True).limit(PAGE).execute()).data or []
        bills = [b for b in bills if b.get("charges")]
        lines: dict[str, list] = {}
        ids = [b["id"] for b in bills]
        for i in range(0, len(ids), 100):
            for r in (db.table("bill_lines").select("bill_id, item_name, amount")
                      .eq("business_id", business_id).in_("bill_id", ids[i:i + 100])
                      .limit(PAGE).execute()).data or []:
                lines.setdefault(r["bill_id"], []).append(r)
    except Exception:
        log.debug("billing learn failed (business %s)", business_id, exc_info=True)
        _cache[business_id] = (time.monotonic(), out)
        return out

    names: dict[str, Counter] = {k: Counter() for k in ("cgst", "sgst", "igst", "round")}
    votes: dict[str, Counter] = {}
    bill_slabs: Counter = Counter()
    for b in bills:
        tax, has_cess, igst, local = Decimal(0), False, False, False
        for ledger, amt in (b.get("charges") or {}).items():
            k = kind(ledger)
            if k in names:
                names[k][ledger] += 1
            if k in ("cgst", "sgst", "igst"):
                tax += Decimal(str(amt))
                igst = igst or k == "igst"
                local = local or k in ("cgst", "sgst")
            has_cess = has_cess or k == "cess"
        if b.get("client_id"):
            if igst:
                out["igst_clients"].add(b["client_id"])
            if local:
                out["local_clients"].add(b["client_id"])
        ls = lines.get(b["id"]) or []
        taxable = sum((Decimal(str(r.get("amount") or 0)) for r in ls), Decimal(0))
        s = None if has_cess else slab(taxable, tax, len(ls))
        if s is None:
            continue
        bill_slabs[s] += 1
        for r in ls:
            votes.setdefault(r["item_name"], Counter())[s] += 1
    for item, c in votes.items():
        top = c.most_common(2)
        if len(top) == 1 or top[0][1] > top[1][1]:      # a tie means the item is ambiguous
            out["rates"][item] = top[0][0]
    out["usual_rate"] = bill_slabs.most_common(1)[0][0] if bill_slabs else None
    out["ledgers"] = {k: c.most_common(1)[0][0] for k, c in names.items() if c}
    out["bills_read"] = len(bills)
    _cache[business_id] = (time.monotonic(), out)
    return out


def plan(db, business_id: str, client_id: Optional[str], lines: list[dict],
         charges: Optional[dict] = None, rates: Optional[dict] = None) -> dict:
    """The bill for these order lines.

    charges: {ledger: amount} the owner set; None = suggest the usual ones
             (a charge on at least half this customer's, else the shop's, bills).
    rates:   {item name: GST %} the owner picked for items with no learned rate.

    Returns {"ok", "problem", "mode", "lines": [{item_name, qty, unit, list_rate,
    discount, amount, gst_rate}], "taxable", "taxes": [{ledger, amount}],
    "charges": [{ledger, amount}], "round": {ledger, amount}|None, "total",
    "unknown": [items with no GST rate], "usual_rate"}. Money as floats, 2 dp.
    """
    k = learn(db, business_id)
    rates = {**k["rates"], **{n: float(r) for n, r in (rates or {}).items() if r is not None}}
    igst = bool(client_id) and client_id in k["igst_clients"] and client_id not in k["local_clients"]
    led = k["ledgers"]

    out_lines, unknown, problem = [], [], None
    taxable = Decimal(0)
    tax: dict[str, Decimal] = {}
    for ln in lines:
        name, qty = ln.get("item_name"), ln.get("qty")
        amount = ratebook.line_amount(qty, ln.get("list_rate"), ln.get("discount"), ln.get("rate"))
        if not name or not qty or float(qty) <= 0 or amount is None or amount <= 0:
            problem = problem or "Every line needs an item, a quantity and a rate."
        r = rates.get(name) if name else None
        if name and r is None:
            unknown.append(name)
        out_lines.append({"item_name": name, "qty": qty,
                          "unit": ln.get("item_unit") or ln.get("unit"),
                          "list_rate": ln.get("list_rate") if ln.get("list_rate") is not None else ln.get("rate"),
                          "discount": ln.get("discount") if ln.get("list_rate") is not None else None,
                          "amount": float(amount) if amount is not None else None, "gst_rate": r})
        if amount is None:
            continue
        taxable += amount          # counted even before its GST is picked: the bill is blocked anyway
        if r is None:
            continue
        if igst:
            tax["igst"] = tax.get("igst", Decimal(0)) + _m(amount * Decimal(str(r)) / 100)
        else:
            half = _m(amount * Decimal(str(r)) / 200)
            tax["cgst"] = tax.get("cgst", Decimal(0)) + half
            tax["sgst"] = tax.get("sgst", Decimal(0)) + half

    if unknown:
        problem = problem or ("Pick the GST rate for " + ", ".join(sorted(set(unknown))[:3])
                              + (" and more" if len(set(unknown)) > 3 else "")
                              + ". ASVA has not seen it on one of your bills yet.")
    for head in (("igst",) if igst else ("cgst", "sgst")):
        if tax.get(head) and not led.get(head):
            problem = problem or (f"No {head.upper()} ledger found on your Tally bills yet. "
                                  "Make one bill in Tally first.")

    if charges is None:
        usual = ratebook.usual_charges(db, business_id, client_id)
        charges = {n: c["amount"] for n, c in usual.items() if c.get("share", 0) >= 0.5}
    ch = [{"ledger": str(n)[:80], "amount": float(_m(a))} for n, a in (charges or {}).items()
          if a and float(a) > 0]

    taxes = [{"ledger": led.get(h, h.upper()), "amount": float(v)} for h, v in tax.items() if v]
    sub = taxable + sum((Decimal(str(t["amount"])) for t in taxes), Decimal(0)) \
        + sum((Decimal(str(c["amount"])) for c in ch), Decimal(0))
    rnd = None
    if led.get("round"):
        to = sub.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        if to != sub:
            rnd = {"ledger": led["round"], "amount": float(to - sub)}
            sub = to
    return {"ok": problem is None, "problem": problem, "mode": "igst" if igst else "local",
            "lines": out_lines, "taxable": float(taxable), "taxes": taxes, "charges": ch,
            "round": rnd, "total": float(sub), "unknown": sorted(set(unknown)),
            "usual_rate": k["usual_rate"]}
