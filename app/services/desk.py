"""Order Desk talks to the customer, on the shop's own WhatsApp.

Off for every shop until `order_desk_auto_reply` is switched on. When it is on,
a known customer gets an answer in exactly four cases, all from stored facts,
never from an AI writing free text:

  1. ASVA asked "which one?" about an unclear item and they reply with a number.
  2. They ask where their order is: the order's own status.
  3. They ask something the shop has an answer for (address, timings, delivery,
     or an answer the owner once gave and chose to keep).
  4. An unclear item on a new order: ASVA asks "which one?" with numbered choices.

Everything else is the owner's: a question with no stored answer becomes a card
on his phone; he answers once and may keep the answer for next time. Messages
about money, disputes and auto-greetings are never touched here (they belong to
the payment flow), and one customer gets at most MAX_REPLIES_PER_DAY replies a
day, so two bots can never loop.

Numbered text, not WhatsApp list buttons: buttons only exist on the official
API; numbers work on every transport and on every phone.
"""
from __future__ import annotations

import datetime as _dt
import logging
import re

from app.services import order_match, orders

log = logging.getLogger(__name__)

MAX_REPLIES_PER_DAY = 8
MAX_ASK_LINES = 2              # more unclear lines than this: the owner sorts it out, the
                               # customer is not questioned line after line
ORDER_AGE_DAYS = 14            # "where is my order" looks this far back
TEMPLATES = ("desk_pick", "desk_noted", "desk_status", "desk_answer")
MAX_ANSWER = 700

# What a shop can answer once, for every customer. key -> (owner's label, pattern
# on the normalised message). Deliberately narrow: a wrong answer in the owner's
# name costs more than a question passed to him.
TOPICS: dict[str, tuple[str, re.Pattern]] = {
    "address": ("Shop address", re.compile(
        r"\b(address|location|pata|map|directions?|landmark)\b"
        r"|\b(shop|dukan|dukaan|godown|office)\b.*\b(kahan|kaha|kidhar|where)\b"
        r"|\b(kahan|kaha|kidhar|where)\b.*\b(shop|dukan|dukaan|godown|office)\b")),
    "timings": ("Opening hours", re.compile(
        r"\b(timings?|open|closed?|khula|khuli|khulta|hours|holiday|chhutti|chutti)\b"
        r"|kab tak|kitne baje")),
    "delivery": ("Delivery", re.compile(r"\b(delivery|deliver|transport|courier|parcel)\b")),
    "contact": ("Who to call", re.compile(
        r"\b(contact|phone|mobile)\b.*\b(number|no)\b|\bcontact\b|kisse baat")),
    "gst": ("GST number", re.compile(r"\b(gst|gstin)\b")),
    "min_order": ("Minimum order", re.compile(r"\b(minimum|min)\b.*\b(order|quantity|qty)\b|\bmoq\b")),
    "catalogue": ("Price list or catalogue", re.compile(
        r"\b(price|rate)\s?list\b|\b(catalog|catalogue|brochure)\b")),
}
_STATUS = re.compile(
    r"\b(order|maal|saman|samaan|parcel)\b.*\b(status|kahan|kaha|kab|kya hua|hua kya|dispatch|"
    r"dispatched|bheja|bhej diya|nikla|ready|confirm|confirmed)\b"
    r"|\b(status|where is|kab aayega|kab ayega|kab milega)\b.*\b(order|maal|saman|samaan)\b"
    r"|\border status\b")
_QWORDS = {"kya", "kab", "kahan", "kaha", "kitna", "kitne", "kitni", "kaise", "kaun", "konsa",
           "how", "what", "when", "where", "which", "who", "milega", "milegi", "available"}
# Words that say nothing about what was asked; never part of a taught answer's key.
_STOP = _QWORDS | {"you", "your", "can", "will", "are", "with", "from", "that", "there", "have",
                   "does", "aap", "aapka", "aapke", "tum", "hum", "hamara", "hota", "hoga",
                   "hogi", "karte", "karta", "dete", "deta", "sakte", "sakta", "mil", "bhi"}
_CHOICE = re.compile(r"^\s*(?:no\.?|number|option)?\s*([0-9])\s*(?:st|nd|rd|th)?"
                     r"\s*(?:wala|wali|one|number|no)?\s*[.)]?\s*$", re.IGNORECASE)
_CHOICE_WORDS = {"first": 1, "pehla": 1, "pahla": 1, "second": 2, "doosra": 2, "dusra": 2,
                 "third": 3, "teesra": 3, "tisra": 3, "none": 0}


def _day_start_utc() -> str:
    d = orders._now().astimezone(orders.IST).replace(hour=0, minute=0, second=0, microsecond=0)
    return d.astimezone(_dt.timezone.utc).isoformat()


def sent_since(db, business_id: str, since: str, client_id: str | None = None) -> int:
    """Replies this module has sent (to one customer, or to everyone)."""
    q = (db.table("messages").select("id", count="exact").eq("business_id", business_id)
         .in_("template_name", list(TEMPLATES)).gte("created_at", since))
    if client_id:
        q = q.eq("client_id", client_id)
    return orders._count(q)


async def say(db, business_id: str, client_id: str | None, text: str, template: str,
              phone: str | None = None, options: list[str] | None = None) -> dict:
    """One message to a customer from the shop's own number, counted like every
    other: free inside the month's included replies, from the plan after."""
    from app.models import Lang, MessageType, Plan
    from app.services import whatsapp
    c = ((db.table("clients").select("whatsapp_number, language").eq("id", client_id)
          .eq("business_id", business_id).limit(1).execute()).data or [{}])[0] if client_id else {}
    phone = phone or c.get("whatsapp_number") or ""
    if not phone:
        return {"sent": False, "reason": "no number"}
    b = ((db.table("businesses").select("plan").eq("id", business_id)
          .limit(1).execute()).data or [{}])[0]
    try:
        plan = Plan(b.get("plan") or "starter")
    except ValueError:
        plan = Plan.starter
    try:
        lang = Lang(c.get("language") or "hi")
    except ValueError:
        lang = Lang.hi
    # shortcut: two sends in the same second at the boundary can both go free;
    # one extra reply, not worth a lock.
    used = (orders.replies_this_month(db, business_id)
            + sent_since(db, business_id, orders._month_start_utc()))
    return await whatsapp.send_message(
        business_id=business_id, to_number=phone, message_text=text, plan=plan,
        message_type=MessageType.bot_reply, client_id=client_id, language=lang,
        template_name=template, channel="shop", priority=True,
        metered=used >= orders.REPLIES_INCLUDED, **({"options": options} if options else {}))


def _ok(res: dict) -> bool:
    return bool(res.get("sent") or res.get("queued"))


# ── "which one?" ───────────────────────────────────────────────────────────
def _unclear(order: dict, *, asked: bool) -> int | None:
    """Index of the first line still needing a pick that has (or has not) been asked."""
    for i, ln in enumerate(order.get("lines") or []):
        if (not ln.get("item_id") and ln.get("match") == "pick" and ln.get("candidates")
                and bool(ln.get("asked")) == asked):
            return i
    return None


def pick_text(line: dict) -> str:
    rows = "\n".join(f"{i}. {c.get('name')}" for i, c in enumerate(line["candidates"], 1))
    return (f'Which one do you mean for "{line.get("words") or "this item"}"?\n{rows}\n'
            "Reply with the number. Reply 0 if it is none of these.")


def _save_lines(db, order: dict, lines: list[dict]) -> bool:
    r = (db.table("orders").update({"lines": lines, "total": orders._total(lines)})
         .eq("id", order["id"]).eq("business_id", order["business_id"])
         .eq("status", "drafted").execute())
    return bool(r.data)


async def ask(db, client: dict, order: dict, phone: str | None = None) -> bool:
    """Ask the customer about the next unclear line of a new order. The owner's
    card stays as it is, so he can still pick himself at any moment."""
    bid, cid = client.get("business_id"), client.get("id")
    if not cid or not orders.flags(db, bid).get("auto_reply"):
        return False
    i = _unclear(order, asked=False)
    open_lines = sum(1 for ln in order.get("lines") or [] if not ln.get("item_id"))
    if (i is None or open_lines > MAX_ASK_LINES
            or sent_since(db, bid, _day_start_utc(), cid) >= MAX_REPLIES_PER_DAY):
        return False
    lines = [dict(ln) for ln in order["lines"]]
    # On the official API the choices are also a list the customer taps.
    names = [str(c.get("name") or "") for c in lines[i]["candidates"]]
    if not _ok(await say(db, bid, cid, pick_text(lines[i]), "desk_pick", phone, options=names)):
        return False
    lines[i]["asked"] = True
    _save_lines(db, order, lines)
    order["lines"] = lines
    return True


def _choice(text: str) -> int | None:
    m = _CHOICE.match(text or "")
    if m:
        return int(m.group(1))
    return _CHOICE_WORDS.get(order_match.norm(text))


async def _answer_pick(db, client: dict, phone: str | None, n: int) -> bool:
    bid, cid = client["business_id"], client["id"]
    rows = (db.table("orders").select("*").eq("business_id", bid).eq("client_id", cid)
            .eq("status", "drafted").order("created_at", desc=True).limit(5).execute()).data or []
    order = next((o for o in rows if _unclear(o, asked=True) is not None), None)
    if not order:
        return False                                   # a bare number with nothing asked
    lines = [dict(ln) for ln in order["lines"]]
    i = _unclear(order, asked=True)
    ln = lines[i]
    if n > len(ln["candidates"]):
        await say(db, bid, cid, pick_text(ln), "desk_pick", phone)
        return True
    if n == 0:
        ln.update(asked=False, match="none", candidates=[])    # the owner picks
    else:
        c = ln["candidates"][n - 1]
        ln.update(item_id=c.get("id"), item_name=c.get("name"), item_unit=c.get("unit"),
                  rate=c.get("rate"), stock=c.get("stock"), stock_as_of=c.get("stock_as_of"),
                  match="customer", candidates=[], asked=False)
    if not _save_lines(db, order, lines):
        return True                                    # the owner confirmed meanwhile
    order = {**order, "lines": lines}
    if await ask(db, client, order, phone):            # the next unclear line, if any
        return True
    await say(db, bid, cid,
              (f"Noted: {orders.summary(order)}. " if n else "Noted. ")
              + "We will confirm your order shortly.", "desk_noted", phone)
    return True


# ── "where is my order?" ───────────────────────────────────────────────────
def status_text(order: dict) -> str:
    day = _dt.date.fromisoformat(orders._ist_day(order.get("created_at"))).strftime("%d %b")
    what = orders.summary(order)
    st = order.get("status")
    if st in ("drafted", "failed"):
        return f"We have your order of {day} ({what}). It is waiting to be confirmed."
    if st == "billed":
        return f"Your order of {day} ({what}) has been billed."
    return f"Your order of {day} ({what}) is confirmed."


def _latest_order(db, business_id: str, client_id: str) -> dict | None:
    since = (orders._now() - _dt.timedelta(days=ORDER_AGE_DAYS)).isoformat()
    rows = (db.table("orders").select("*").eq("business_id", business_id)
            .eq("client_id", client_id).in_("status", list(orders.OPEN) + list(orders.DONE))
            .gte("created_at", since).order("created_at", desc=True).limit(1).execute()).data
    return rows[0] if rows else None


# ── the shop's answers ─────────────────────────────────────────────────────
def kb_rows(db, business_id: str) -> list[dict]:
    try:
        return (db.table("kb_entries").select("*").eq("business_id", business_id)
                .order("created_at").limit(orders.PAGE).execute()).data or []
    except Exception:
        log.debug("kb read failed (business %s)", business_id, exc_info=True)
        return []


def _hit(k: str, toks: list[str]) -> bool:
    return any(t == k or (len(k) >= 4 and len(t) >= 4 and (t.startswith(k) or k.startswith(t)))
               for t in toks)


def keywords(question: str) -> list[str]:
    """What an owner-taught answer is recognised by: the question's own words,
    without filler and question words. Fewer than two = never matched again."""
    out = []
    for t in order_match._words(question):
        if t not in _STOP and len(t) > 2 and t not in out:
            out.append(t)
    return out[:6] if len(out) >= 2 else []


def answer(rows: list[dict], n: str) -> str | None:
    """The stored answer(s) for a short normalised message, or None."""
    toks = n.split()
    if not 0 < len(toks) <= 12:
        return None
    by_topic = {r["topic"]: r for r in rows if r.get("topic") and (r.get("answer") or "").strip()}
    out = [by_topic[k]["answer"].strip() for k, (_, rx) in TOPICS.items()
           if k in by_topic and rx.search(n)]
    if not out:
        out = [r["answer"].strip() for r in rows
               if not r.get("topic") and (r.get("answer") or "").strip() and r.get("keywords")
               and all(_hit(k, toks) for k in r["keywords"])][:1]
    return "\n\n".join(out[:2]) or None


def save_topic(db, business_id: str, topic: str, text: str) -> None:
    if topic not in TOPICS:
        raise ValueError("unknown topic")
    text = (text or "").strip()[:MAX_ANSWER]
    old = (db.table("kb_entries").select("id").eq("business_id", business_id)
           .eq("topic", topic).limit(1).execute()).data
    if old:
        (db.table("kb_entries").update({"answer": text}).eq("id", old[0]["id"])
           .eq("business_id", business_id).execute())
    elif text:
        db.table("kb_entries").insert({"business_id": business_id, "topic": topic,
                                       "answer": text, "keywords": []}).execute()


def forget(db, business_id: str, entry_id: str) -> bool:
    """Stop using an owner-taught answer (kept as history, never matched again)."""
    r = (db.table("kb_entries").update({"keywords": []}).eq("id", entry_id)
         .eq("business_id", business_id).execute())
    return bool(r.data)


def open_questions(db, business_id: str) -> list[dict]:
    return [r for r in kb_rows(db, business_id)
            if not r.get("topic") and r.get("question") and not r.get("answered_at")]


def _is_question(text: str, n: str) -> bool:
    toks = n.split()
    return 2 <= len(toks) <= 40 and ("?" in text or bool(set(toks) & _QWORDS))


async def _pass_to_owner(db, client: dict, text: str) -> None:
    bid = client["business_id"]
    recent = (orders._now() - _dt.timedelta(minutes=orders.NOTICE_GAP_MINUTES)).isoformat()
    quiet = any(q.get("created_at", "") >= recent for q in open_questions(db, bid))
    db.table("kb_entries").insert({
        "business_id": bid, "client_id": client["id"], "party_display": client.get("name"),
        "question": text[:order_match.MAX_TEXT], "keywords": []}).execute()
    if quiet:
        return                                          # he was told minutes ago
    try:
        from app.services import whatsapp
        from app.services.bot import _app_link
        tok = ((db.table("businesses").select("agent_token").eq("id", bid)
                .limit(1).execute()).data or [{}])[0].get("agent_token") or ""
        await whatsapp.notify_owner(
            bid, f'{client.get("name") or "A customer"} asked: "{text[:200]}". ASVA has no '
                 f"answer saved, so nothing was sent. Answer in the app: {_app_link(tok)}",
            template_name="desk_question", client_id=client["id"])
    except Exception:
        log.exception("question notice failed (business %s)", bid)


async def answer_question(db, business_id: str, entry_id: str, text: str,
                          remember: bool) -> str:
    """The owner answers a customer's question (or dismisses it with no text).
    Returns 'sent', 'dismissed' or 'not sent: <why>'."""
    rows = (db.table("kb_entries").select("*").eq("id", entry_id)
            .eq("business_id", business_id).limit(1).execute()).data
    if not rows or rows[0].get("answered_at"):
        raise LookupError("already answered")
    q = rows[0]
    text = (text or "").strip()[:MAX_ANSWER]
    patch = {"answered_at": orders._now().isoformat()}
    out = "dismissed"
    if text:
        res = await say(db, business_id, q.get("client_id"), text, "desk_answer")
        if not _ok(res):
            return "not sent: " + str(res.get("reason") or "unknown")
        patch.update(answer=text, keywords=keywords(q["question"]) if remember else [])
        out = "sent"
    (db.table("kb_entries").update(patch).eq("id", entry_id)
       .eq("business_id", business_id).execute())
    return out


# ── the one entry point for an inbound message ─────────────────────────────
async def handle(db, client: dict, phone: str | None, text: str, *, owes=lambda: False) -> bool:
    """True when this message was fully dealt with here (answered, or passed to
    the owner as a question). False leaves it to the order and payment flows."""
    from app.services import reply_rules
    bid, cid = client.get("business_id"), client.get("id")
    n = order_match.norm(text)
    if (not n or not cid or not orders.flags(db, bid).get("auto_reply")
            or set(n.split()) & order_match.NOT_ORDER):
        return False
    # Paid claims, disputes, chatter and auto-greetings stay with the payment
    # flow. "kitna" alone reads as a balance question there, but it is also how
    # "minimum order kitna" is asked, so that one reading does not stop us.
    verdict = reply_rules.match(text)
    if verdict and verdict.get("intent") != "balance_query":
        return False
    if sent_since(db, bid, _day_start_utc(), cid) >= MAX_REPLIES_PER_DAY:
        return False
    choice = _choice(text)
    if choice is not None:
        return await _answer_pick(db, client, phone, choice)
    if order_match.looks_like_order(text, **orders.unit_vocab(db, bid)):
        return False
    if _STATUS.search(n):
        o = _latest_order(db, bid, cid)
        if o:
            await say(db, bid, cid, status_text(o), "desk_status", phone)
            return True
    found = answer(kb_rows(db, bid), n)
    if found:
        await say(db, bid, cid, found, "desk_answer", phone)
        return True
    # A customer who owes money keeps the payment flow's reading of his message.
    if _is_question(text, n) and not owes():
        await _pass_to_owner(db, client, text)
        return True
    return False
