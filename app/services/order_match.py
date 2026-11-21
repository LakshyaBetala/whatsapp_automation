"""Order Desk text handling. Pure functions: no database, no network, no AI.

Three jobs, each deterministic so the same message always gives the same answer:

  parse_lines(text)      the quantities and item words in a customer's order
  match(words, items)    which of the shop's items those words mean
  parse_item_csv(text)   a shop's item list, exported from any accounting software

The AI never picks an item and never states a price. Two rules carry the weight:

  * A quantity needs a unit ("20 box", "2 dozen", "x 2"). A bare number is never
    a quantity, so "20 tarikh ko bhej dunga" (a payment promise) is never an
    order, and "2.5" inside "finolex 2.5 sqmm" stays part of the item.
  * The number lock: every number the customer wrote must appear in the item's
    name, so "2.5 sqmm" can never become the 1.5 sqmm wire.
"""
from __future__ import annotations

import csv
import io
import re

# Counting units: the usual way a wholesale order is sized. Any position counts.
COUNT_UNITS = {
    "box": "box", "boxes": "box", "bx": "box",
    "pc": "pc", "pcs": "pc", "piece": "pc", "pieces": "pc",
    "nos": "nos", "no": "nos",
    "dozen": "dozen", "doz": "dozen", "dz": "dozen",
    "roll": "roll", "rolls": "roll", "coil": "coil", "coils": "coil",
    "bag": "bag", "bags": "bag", "set": "set", "sets": "set",
    "pack": "pack", "packs": "pack", "packet": "pack", "packets": "pack",
    "pkt": "pack", "pkts": "pack", "carton": "carton", "cartons": "carton",
    "ctn": "carton", "bundle": "bundle", "bundles": "bundle", "bdl": "bundle",
    "pair": "pair", "pairs": "pair", "drum": "drum", "drums": "drum",
    "can": "can", "cans": "can", "bottle": "bottle", "bottles": "bottle",
}
# Measures only count when they LEAD the line ("50 kg caustic soda"). At the end
# they are usually part of the item ("wire 90 mtr"), and single letters (m, g,
# l) never count: they are far more often a size than a quantity.
MEASURE_UNITS = {
    "kg": "kg", "kgs": "kg", "ltr": "ltr", "litre": "ltr", "liter": "ltr",
    "litres": "ltr", "mtr": "mtr", "meter": "mtr", "metre": "mtr",
    "meters": "mtr", "ton": "ton", "tons": "ton", "quintal": "quintal",
}
TIMES = {"x", "*"}

# Words that carry no item meaning, in English and common Hinglish.
FILLER = {
    "send", "bhej", "bhejo", "bhejna", "bhejiye", "bhejdo", "dena", "dedo",
    "de", "do", "please", "pls", "plz", "kindly", "need", "needed", "want",
    "chahiye", "chaiye", "order", "sir", "bhai", "bhaiya", "bhaiyya", "ji",
    "sirji", "ka", "ki", "ke", "wala", "wali", "wale", "of", "the", "a", "an",
    "and", "aur", "for", "me", "mujhe", "hume", "humko", "urgent", "today",
    "aaj", "kal", "jaldi", "asap", "item", "items", "qty", "quantity", "hai",
    "hain", "this", "these", "it", "us", "is", "ye", "yeh", "woh", "vo",
}
# A message about money, bills or statements is never treated as an order by
# code. It stays with the payment flow, which is where it belongs.
NOT_ORDER = {
    "paid", "payment", "pay", "neft", "rtgs", "imps", "upi", "cheque", "chq",
    "transfer", "transferred", "amount", "balance", "bill", "bills", "invoice",
    "statement", "ledger", "outstanding", "dues", "due",
}

_NUM = re.compile(r"^\d+(?:\.\d+)?$")
MAX_TEXT = 2000           # characters of an order message we will read
MAX_LINES = 30            # lines in one order


def norm(s) -> str:
    """Lower case, digits split from letters ("2.5sqmm" -> "2.5 sqmm"),
    punctuation to spaces, one space between words. Dots inside numbers stay."""
    s = str(s or "").lower()
    s = re.sub(r"(\d)([a-z])", r"\1 \2", s)
    s = re.sub(r"([a-z])(\d)", r"\1 \2", s)
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)        # a dot that is not a decimal point
    s = re.sub(r"[^a-z0-9.*]+", " ", s)
    return " ".join(s.split())


def _num_key(t: str) -> str:
    """'2.50' -> '2.5', '02' -> '2', so the number lock compares values, not text."""
    try:
        v = float(t)
    except ValueError:
        return t
    return str(int(v)) if v == int(v) else repr(v).rstrip("0").rstrip(".")


def numbers(s: str) -> set[str]:
    return {_num_key(t) for t in norm(s).split() if _NUM.match(t)}


def _chunks(text: str) -> list[str]:
    text = str(text or "")[:MAX_TEXT]
    text = re.sub(r"(?<=\d),(?=\d)", "", text)                 # 1,000 -> 1000
    parts = re.split(r"[\n;,]|\s+(?:and|aur|&)\s+", text, flags=re.IGNORECASE)
    return [p for p in (x.strip() for x in parts) if p]


def _line(chunk: str) -> dict | None:
    toks = norm(chunk).split()
    qty = unit = None
    used: set[int] = set()
    for i, t in enumerate(toks[:-1]):                           # "20 box ..." anywhere
        if _NUM.match(t) and toks[i + 1] in COUNT_UNITS:
            qty, unit, used = float(t), COUNT_UNITS[toks[i + 1]], {i, i + 1}
            break
    if qty is None:                                             # "x 2" / "2 x"
        for i, t in enumerate(toks):
            if t in TIMES:
                if i + 1 < len(toks) and _NUM.match(toks[i + 1]) and i > 0:
                    qty, unit, used = float(toks[i + 1]), None, {i, i + 1}
                    break
                if i > 0 and _NUM.match(toks[i - 1]) and i + 1 < len(toks):
                    qty, unit, used = float(toks[i - 1]), None, {i - 1, i}
                    break
    if qty is None and len(toks) > 2 and _NUM.match(toks[0]) and toks[1] in MEASURE_UNITS:
        qty, unit, used = float(toks[0]), MEASURE_UNITS[toks[1]], {0, 1}
    if qty is None or qty <= 0:
        return None
    words = [t for j, t in enumerate(toks) if j not in used and t not in FILLER]
    return {"words": " ".join(words), "qty": qty, "unit": unit}


def parse_lines(text: str) -> list[dict]:
    """Every line of an order that carries a quantity with a unit.
    [{"words": "finolex 2.5 sqmm", "qty": 20.0, "unit": "box"}, ...]"""
    out = []
    for chunk in _chunks(text):
        ln = _line(chunk)
        if ln:
            out.append(ln)
        if len(out) >= MAX_LINES:
            break
    return out


def looks_like_order(text: str) -> bool:
    """Code's own test, used before any AI: at least one line with a quantity
    and a unit, and nothing about money. Deliberately strict; a miss costs the
    owner one look at WhatsApp, a false order costs his trust."""
    if set(norm(text).split()) & NOT_ORDER:
        return False
    return bool(parse_lines(text))


# ── matching ───────────────────────────────────────────────────────────────
def _words(words: str) -> list[str]:
    return [t for t in norm(words).split() if t not in FILLER]


def match(words: str, items: list[dict]) -> dict:
    """Which item the customer meant.

    items: [{"id", "name", "aliases": [...], ...}]. Returns
      {"match": "alias" | "name" | "single", "item": item, "candidates": []}
      {"match": "pick", "item": None, "candidates": [up to 3 items]}
      {"match": "none", "item": None, "candidates": []}
    "pick" and "none" always go to the owner; nothing is ever guessed."""
    toks = _words(words)
    none = {"match": "none", "item": None, "candidates": []}
    if not toks:
        return none
    key = " ".join(toks)
    for it in items:
        if key in (it.get("aliases") or []):
            return {"match": "alias", "item": it, "candidates": []}
    for it in items:
        if norm(it.get("name")) == key:
            return {"match": "name", "item": it, "candidates": []}

    def hits(a: str, name_toks) -> bool:
        return any(n == a or (len(a) >= 4 and n.startswith(a)) for n in name_toks)

    want_nums = {_num_key(t) for t in toks if _NUM.match(t)}
    alpha = [t for t in toks if not _NUM.match(t)]
    # Words no item in this shop uses ("wire", "cable") say nothing here, so
    # they are dropped. But a dropped word may be a brand the shop does not
    # stock ("polycab 2.5" in a Finolex shop), so the result then always goes
    # to the owner to pick, never matched on its own.
    vocab = {t for it in items for t in norm(it.get("name")).split()}
    known = [a for a in alpha if hits(a, vocab)]
    dropped = len(known) < len(alpha)
    if not known and not want_nums:
        return none
    found = []
    for it in items:
        name_toks = norm(it.get("name")).split()
        if not want_nums <= {_num_key(t) for t in name_toks if _NUM.match(t)}:
            continue                                            # the number lock
        if all(hits(a, name_toks) for a in known):
            found.append(it)
    found.sort(key=lambda it: (len(norm(it.get("name")).split()), str(it.get("name"))))
    if len(found) == 1 and not dropped:
        return {"match": "single", "item": found[0], "candidates": []}
    if found:
        return {"match": "pick", "item": None, "candidates": found[:3]}
    return none


def alias_key(words: str) -> str:
    """How an owner's pick is remembered: the customer's words, normalised."""
    return " ".join(_words(words))


# ── an item list from any software ─────────────────────────────────────────
_NAME_HEADS = {"name", "item", "item name", "name of item", "product", "product name",
               "stock item", "stock item name", "description", "item description",
               "particulars"}
_UNIT_HEADS = {"unit", "units", "uom", "base unit", "base units", "unit of measure"}
_RATE_HEADS = {"rate", "price", "selling price", "sale rate", "sales rate", "mrp",
               "sale price", "rate per unit", "selling rate"}
_STOCK_HEADS = {"stock", "qty", "quantity", "closing stock", "closing qty",
                "closing quantity", "closing balance", "balance", "in stock", "available"}
MAX_ITEMS = 20000


def to_number(s) -> float | None:
    """The first number in a cell: '₹1,850.00' -> 1850.0, '140 Nos' -> 140.0."""
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", str(s or ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def parse_item_csv(text: str) -> list[dict]:
    """[{"name", "unit", "rate", "stock"}] from a CSV saved out of Tally, Busy,
    Marg, Vyapar, Zoho or a spreadsheet. Columns are found by their heading; with
    no heading row, the first column is the item name."""
    rows = list(csv.reader(io.StringIO(str(text or "").lstrip("﻿"))))
    head_at, cols = None, {}
    for r_i, row in enumerate(rows[:20]):
        heads = [c.strip().lower() for c in row]
        if any(h in _NAME_HEADS for h in heads):
            head_at = r_i
            for c_i, h in enumerate(heads):
                for key, names in (("name", _NAME_HEADS), ("unit", _UNIT_HEADS),
                                   ("rate", _RATE_HEADS), ("stock", _STOCK_HEADS)):
                    if h in names and key not in cols:
                        cols[key] = c_i
            break
    if head_at is None:
        cols, start = {"name": 0}, 0
    else:
        start = head_at + 1

    def cell(row, key):
        i = cols.get(key)
        return row[i].strip() if i is not None and i < len(row) else ""

    out: dict[str, dict] = {}
    for row in rows[start:]:
        name = cell(row, "name")
        if not name or norm(name) in ("total", "grand total", "sub total"):
            continue
        stock_txt = cell(row, "stock")
        unit = cell(row, "unit") or (norm(re.sub(r"[\d,.\-]+", " ", stock_txt)) or None)
        out[name] = {"name": name[:200], "unit": (unit or None) and unit[:20],
                     "rate": to_number(cell(row, "rate")),
                     "stock": to_number(stock_txt)}
        if len(out) >= MAX_ITEMS:
            break
    return list(out.values())
