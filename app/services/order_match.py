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
    # "ptks" is how the test shop's Tally spells packets on 44 items, and its
    # customers copy it; "length" is a pipe/conduit unit there.
    "ptk": "pack", "ptks": "pack", "length": "length", "lengths": "length",
    "ctn": "carton", "bundle": "bundle", "bundles": "bundle", "bdl": "bundle",
    "pair": "pair", "pairs": "pair", "drum": "drum", "drums": "drum",
    "can": "can", "cans": "can", "bottle": "bottle", "bottles": "bottle",
    # Other trades: pharma strips/vials, FMCG cases, plywood sheets, stationery
    # reams, paints tins.
    "case": "case", "cases": "case", "strip": "strip", "strips": "strip",
    "tube": "tube", "tubes": "tube", "vial": "vial", "vials": "vial",
    "sachet": "sachet", "sachets": "sachet", "sheet": "sheet", "sheets": "sheet",
    "ream": "ream", "reams": "ream", "jar": "jar", "jars": "jar", "tin": "tin",
    "tins": "tin", "pouch": "pouch", "pouches": "pouch", "tray": "tray", "trays": "tray",
}
# Measures only count when they LEAD the line ("50 kg caustic soda"). At the end
# they are usually part of the item ("wire 90 mtr"), and single letters (m, g,
# l) never count: they are far more often a size than a quantity.
MEASURE_UNITS = {
    "kg": "kg", "kgs": "kg", "ltr": "ltr", "litre": "ltr", "liter": "ltr",
    "litres": "ltr", "mtr": "mtr", "meter": "mtr", "metre": "mtr",
    "meters": "mtr", "ton": "ton", "tons": "ton", "quintal": "quintal",
    "feet": "feet",       # not "ft": "6 ft pipe" is as often a size as a quantity
    "qtl": "quintal", "qtls": "quintal", "quintals": "quintal",
    "tonne": "ton", "tonnes": "ton", "sqft": "sqft", "sft": "sqft",
}
# Units that are ONLY quantities in a shop that sells by them. Elsewhere they are
# item words: GM is a switch brand and CT a current transformer in electricals,
# so "10 gm switches" or "2 ct 100/5" must never become grams or carats there.
# Switched on per shop by vocab(): when the shop's own items are in grams or
# carats, or its trade sells by weight. Never single letters ("g").
TRADE_UNITS = {
    "gm": "gm", "gms": "gm", "gram": "gm", "grams": "gm", "grm": "gm", "grms": "gm",
    "ct": "ct", "cts": "ct", "carat": "ct", "carats": "ct",
}


def vocab(shop_units=(), measures_anywhere: bool = False) -> dict:
    """The units one shop's customers write, as keyword arguments for
    parse_lines / order_lines / looks_like_order.

    shop_units: the units on the shop's own item master ("NOS", "ptks", "gms").
    A unit the reader does not know at all becomes a count unit, read anywhere
    in a line. A known weight or length keeps its rule (only at the start of a
    line, because "wire 90 mtr" is a size), unless the trade sells by weight or
    length (measures_anywhere: jewellery, grain), where "chain 10 gm" is a
    quantity.
    """
    extra: dict[str, str] = {}
    if measures_anywhere:
        extra.update(TRADE_UNITS)
    for raw in shop_units or ():
        toks = norm(raw).split()
        if len(toks) != 1:
            continue                      # "Not Applicable", "box of 10"
        u = toks[0]
        if u in TRADE_UNITS:              # the shop sells by gram/carat: every spelling counts
            extra.update({k: v for k, v in TRADE_UNITS.items() if v == TRADE_UNITS[u]})
            continue
        if (len(u) < 2 or not u.isalpha() or u in COUNT_UNITS or u in MEASURE_UNITS
                or u in FILLER or u in NOT_ORDER):
            continue
        extra[u] = u
    return {"extra": extra, "anywhere": bool(measures_anywhere)}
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
MAX_TEXT = 6000           # characters of an order message we will read
MAX_LINES = 120           # lines in one order (a wholesaler's monthly list)
MAX_SHORT = 200           # short forms one shop can keep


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


def _line(chunk: str, extra: dict | None = None, anywhere: bool = False) -> dict | None:
    toks = norm(chunk).split()
    qty = unit = None
    used: set[int] = set()
    count = {**COUNT_UNITS, **(extra or {})}
    for i, t in enumerate(toks[:-1]):                           # "20 box ..." anywhere
        if _NUM.match(t) and toks[i + 1] in count:
            qty, unit, used = float(t), count[toks[i + 1]], {i, i + 1}
            break
    if qty is None and anywhere:                                # "chain 10 gm" (weight trades)
        for i, t in enumerate(toks[:-1]):
            if _NUM.match(t) and toks[i + 1] in MEASURE_UNITS:
                qty, unit, used = float(t), MEASURE_UNITS[toks[i + 1]], {i, i + 1}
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


def parse_lines(text: str, extra: dict | None = None, anywhere: bool = False) -> list[dict]:
    """Every line of an order that carries a quantity with a unit.
    [{"words": "finolex 2.5 sqmm", "qty": 20.0, "unit": "box"}, ...]
    extra/anywhere: the shop's own units (see vocab())."""
    out = []
    for chunk in _chunks(text):
        ln = _line(chunk, extra, anywhere)
        if ln:
            out.append(ln)
        if len(out) >= MAX_LINES:
            break
    return out


def order_lines(text: str, extra: dict | None = None, anywhere: bool = False) -> list[dict]:
    """parse_lines, plus the other parts of the same order that carry a number
    ("5 auto starter"): kept with no quantity for the owner, never dropped.
    Empty when no part has a readable quantity."""
    out, found = [], False
    for chunk in _chunks(text):
        ln = _line(chunk, extra, anywhere)
        if ln:
            found = True
        else:
            words = [t for t in norm(chunk).split() if t not in FILLER]
            if not (any(_NUM.match(t) for t in words) and any(t.isalpha() for t in words)):
                continue
            ln = {"words": " ".join(words), "qty": None, "unit": None}
        out.append(ln)
        if len(out) >= MAX_LINES:
            break
    return out if found else []


def looks_like_order(text: str, extra: dict | None = None, anywhere: bool = False) -> bool:
    """Code's own test, used before any AI: at least one line with a quantity
    and a unit, and nothing about money. Deliberately strict; a miss costs the
    owner one look at WhatsApp, a false order costs his trust."""
    if set(norm(text).split()) & NOT_ORDER:
        return False
    return bool(parse_lines(text, extra, anywhere)) or is_repeat(text)


# "Same as last time": the customer's previous order, copied for the owner to check.
REPEAT_PHRASES = ("same order", "repeat order", "order repeat", "same as last", "same as before",
                  "same as previous", "last order again", "previous order again", "pichla order",
                  "pichhla order", "wahi order", "vahi order", "same maal", "wahi maal")


def is_repeat(text: str) -> bool:
    """A short message asking for the last order again. Never one about money."""
    n = norm(text)
    if set(n.split()) & NOT_ORDER or len(n.split()) > 12:
        return False
    return any(f" {p} " in f" {n} " for p in REPEAT_PHRASES)


# A WhatsApp chat pasted or exported: "21/11/26, 10:32 am - Sharma: 20 box ..."
# (Android), "[21/11/26, 10:32:05 AM] Sharma: ..." (iPhone), or messages copied
# in the app "[10:32 am, 21/11/2026] Sharma: ...".
_DATE = r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}"
_TIME = r"\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s*[ap]\.?\s?m\.?)?"
_CHAT_HEAD = re.compile(rf"^\[?(?:{_DATE},?\s+{_TIME}|{_TIME},\s*{_DATE})\]?\s*-?\s*"
                        r"([^:\n]{1,60}):\s?(.*)$", re.IGNORECASE)


def split_chat(text: str) -> list[dict] | None:
    """The messages in a WhatsApp chat, oldest first: [{"sender", "text"}].
    None when the text is not a chat (one order typed or pasted on its own)."""
    msgs: list[dict] = []
    for line in str(text or "").splitlines():
        m = _CHAT_HEAD.match(line.strip().lstrip("‎‏"))
        if m:
            msgs.append({"sender": m.group(1).strip(), "text": m.group(2)})
        elif msgs and line.strip():
            msgs[-1]["text"] += "\n" + line
    return msgs or None


# ── matching ───────────────────────────────────────────────────────────────
def _words(words: str) -> list[str]:
    return [t for t in norm(words).split() if t not in FILLER]


def parse_shorthand(text: str) -> dict:
    """The shop's own short forms, typed one per line: 'bl = black' -> {'bl': 'black'}.
    A key is one word and never a number (sizes must stay what the customer wrote)."""
    out: dict = {}
    for part in re.split(r"[\n,;]", str(text or "")):
        if "=" not in part:
            continue
        k, v = (norm(x) for x in part.split("=", 1))
        if k and v and " " not in k and not _NUM.match(k) and k != v and len(out) < MAX_SHORT:
            out[k] = v[:60]
    return out


def expand(toks: list[str], short: dict | None) -> list[str]:
    return [w for t in toks for w in str((short or {}).get(t) or t).split()]


def _name_toks(it: dict) -> list[str]:
    # A 100-line order against thousands of items: normalise each name once.
    if "_t" not in it:
        it["_t"] = norm(it.get("name")).split()
    return it["_t"]


_vocab_of: tuple = (None, 0, frozenset())


def _vocab(items: list[dict]) -> frozenset:
    """Every word any item name uses. Kept for the list last asked about, since
    one order asks once per line."""
    global _vocab_of
    if _vocab_of[0] is not items or _vocab_of[1] != len(items):
        _vocab_of = (items, len(items), frozenset(t for it in items for t in _name_toks(it)))
    return _vocab_of[2]


def _hits(a: str, name_toks) -> bool:
    return any(n == a or (len(a) >= 4 and n.startswith(a)) for n in name_toks)


def unknown_words(words: str, items: list[dict], short: dict | None = None) -> bool:
    """Did the customer write a word no item in this shop uses (after short
    forms)? It may be a brand the shop does not stock, so nothing may be chosen
    for that line without the owner."""
    vocab = _vocab(items)
    return any(not _NUM.match(t) and not _hits(t, vocab) for t in expand(_words(words), short))


def match(words: str, items: list[dict], usual: dict | None = None,
          short: dict | None = None) -> dict:
    """Which item the customer meant.

    items: [{"id", "name", "aliases": [...], ...}]. usual: {item_id: times this
    customer ordered it}. Returns
      {"match": "alias" | "name" | "single", "item": item, "candidates": []}
      {"match": "usual", "item": item, "candidates": [the other choices]}
      {"match": "pick", "item": None, "candidates": [up to 3 items]}
      {"match": "none", "item": None, "candidates": []}
    "usual" = several items fit and this customer has bought exactly one of them
    most often; it is shown as such and the owner still confirms. "pick" and
    "none" always go to the owner; nothing else is guessed.
    short: the shop's short forms ({"bl": "black"}), applied word by word."""
    toks = _words(words)
    none = {"match": "none", "item": None, "candidates": []}
    if not toks:
        return none
    raw = " ".join(toks)
    toks = expand(toks, short)
    key = " ".join(toks)
    for it in items:                       # what the owner taught, as written or expanded
        al = it.get("aliases") or []
        if raw in al or key in al:
            return {"match": "alias", "item": it, "candidates": []}
    for it in items:
        if " ".join(_name_toks(it)) == key:
            return {"match": "name", "item": it, "candidates": []}
    hits = _hits

    want_nums = {_num_key(t) for t in toks if _NUM.match(t)}
    alpha = [t for t in toks if not _NUM.match(t)]
    # Words no item in this shop uses ("wire", "cable") say nothing here, so
    # they are dropped. But a dropped word may be a brand the shop does not
    # stock ("polycab 2.5" in a Finolex shop), so the result then always goes
    # to the owner to pick, never matched on its own.
    vocab = _vocab(items)
    known = [a for a in alpha if hits(a, vocab)]
    dropped = len(known) < len(alpha)
    if not known and not want_nums:
        return none
    found = []
    for it in items:
        name_toks = _name_toks(it)
        if not want_nums <= {_num_key(t) for t in name_toks if _NUM.match(t)}:
            continue                                            # the number lock
        if all(hits(a, name_toks) for a in known):
            found.append(it)
    found.sort(key=lambda it: (len(_name_toks(it)), str(it.get("name"))))
    if len(found) == 1 and not dropped:
        return {"match": "single", "item": found[0], "candidates": []}
    if usual and found:
        found.sort(key=lambda it: -usual.get(it.get("id"), 0))     # stable: name order kept
        top = [usual.get(it.get("id"), 0) for it in found[:2]]
        # Never when a word was dropped: "polycab 2.5" must not become his usual Finolex.
        if top[0] and (len(top) == 1 or top[0] > top[1]) and not dropped:
            return {"match": "usual", "item": found[0], "candidates": found[1:4]}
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
