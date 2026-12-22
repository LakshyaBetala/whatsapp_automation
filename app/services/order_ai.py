"""A second reader for the orders code cannot read on its own.

Code (order_match.py) reads an order first and is trusted first. This runs only
when it left something open: a message it could not split into lines ("2.5 FL,
2.5 BL wire"), an item it could not find, or a quantity it could not see. The
model works like a new employee handed the message and the price list: it may
split the message and point at items ON THE SHOP'S LIST, and nothing else.

What keeps a wrong reading from becoming a wrong order:
  * the model only ever sees, and can only return, items from this shop's list;
  * the number lock still holds: every number the customer wrote for a line
    must be in the chosen item's name, or the choice is dropped;
  * a line with a word the shop's list does not know (maybe a brand it does not
    stock) is never chosen for, only suggested (orders.py);
  * every line it filled is marked "ai" on the owner's card, and the owner
    still confirms the order.

No AI configured, over the shop's allowance, or a bad answer: returns None and
the order stays exactly as code read it.
"""
from __future__ import annotations

import json
import logging

from app.services import llm, order_match

log = logging.getLogger(__name__)

PER_CHUNK = 8                 # items offered to the model for each part of the message
SHORTLIST_MAX = 150
SCHEMA = {
    "type": "OBJECT",
    "properties": {"lines": {"type": "ARRAY", "items": {
        "type": "OBJECT",
        "properties": {
            "words": {"type": "STRING"},
            "qty": {"type": "NUMBER", "nullable": True},
            "unit": {"type": "STRING", "nullable": True},
            "item": {"type": "INTEGER", "nullable": True},
        },
        "required": ["words"]}}},
    "required": ["lines"],
}
PROMPT = """You take orders for an Indian wholesale shop. A customer sent the WhatsApp \
message below. Split it into order lines, one per item ordered.

For each line return:
- words: the customer's own words for that item, without the quantity and unit.
- qty: the quantity as a number, or null if they did not give one. A size like \
"2.5 sqmm" or "6A" is part of the item, not a quantity.
- unit: the unit they wrote (box, pc, coil, kg ...) or null.
- item: the number of the matching item from ITEMS, or null.

Rules:
- Choose an item only when you are sure. If two items fit equally, or none fits, use null.
- Never choose a different brand, size, colour or rating than the customer wrote.
- Use only the item numbers in ITEMS. Never invent an item.
- Greetings, delivery notes and anything that is not an item are not lines.
{short}
ITEMS:
{items}

MESSAGE:
{text}"""


def shortlist(text: str, items: list[dict], short: dict | None) -> list[dict]:
    """The items worth showing the model: for each part of the message, the ones
    sharing the most words with it. A small shop's whole list goes as it is."""
    if len(items) <= SHORTLIST_MAX:
        return list(items)
    picked: dict = {}
    for chunk in order_match._chunks(text):
        toks = set(order_match.expand(order_match._words(chunk), short))
        scored = []
        for it in items:
            n = sum(1 for t in toks if order_match._hits(t, order_match._name_toks(it)))
            if n:
                scored.append((-n, len(order_match._name_toks(it)), str(it.get("name")), it))
        for *_, it in sorted(scored, key=lambda s: s[:3])[:PER_CHUNK]:
            picked.setdefault(it.get("id") or it.get("name"), it)
    return list(picked.values())[:SHORTLIST_MAX]


def _payload(text: str, cands: list[dict], short: dict | None) -> dict:
    rows = "\n".join(f"{i}. {c.get('name')}" + (f" ({c['unit']})" if c.get("unit") else "")
                     for i, c in enumerate(cands, 1))
    forms = ("- This shop's short forms: " + ", ".join(f"{k} = {v}" for k, v in short.items())
             + ".\n") if short else ""
    return {
        "contents": [{"parts": [{"text": PROMPT.format(
            short=forms, items=rows or "(none)", text=text[:order_match.MAX_TEXT])}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": SCHEMA,
                             "temperature": 0, "thinkingConfig": {"thinkingBudget": 0}},
    }


def parse(data: dict, cands: list[dict], short: dict | None = None) -> list[dict] | None:
    """Pure: the model's answer as [{words, qty, unit, item}], every field checked.
    `item` is one of `cands` or None."""
    try:
        rows = json.loads(data["candidates"][0]["content"]["parts"][0]["text"])["lines"]
    except Exception:
        return None
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        words = order_match.alias_key(str(r.get("words") or ""))[:200]
        if not words:
            continue
        try:
            qty = float(r["qty"]) if r.get("qty") is not None else None
        except (TypeError, ValueError):
            qty = None
        if qty is not None and not 0 < qty <= 1_000_000:
            qty = None
        unit = order_match.norm(r.get("unit") or "")[:12] or None
        unit = order_match.COUNT_UNITS.get(unit, order_match.MEASURE_UNITS.get(unit, unit))
        item = None
        idx = r.get("item")
        if isinstance(idx, int) and not isinstance(idx, bool) and 1 <= idx <= len(cands):
            item = cands[idx - 1]
            want = order_match.numbers(" ".join(order_match.expand(words.split(), short)))
            if not want <= order_match.numbers(order_match.norm(item.get("name"))):
                item = None                                     # the number lock
        out.append({"words": words, "qty": qty, "unit": unit, "item": item})
        if len(out) >= order_match.MAX_LINES:
            break
    return out or None


def is_configured() -> bool:
    return llm.is_configured()


async def read(text: str, items: list[dict], short: dict | None = None) -> list[dict] | None:
    if not is_configured() or not (text or "").strip() or not items:
        return None
    cands = shortlist(text, items, short)
    data = await llm.generate(_payload(text, cands, short), timeout=30)
    return parse(data, cands, short) if data is not None else None
