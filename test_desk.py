"""Order Desk answering customers (app/services/desk.py).

The rules that must never break:
  * silent unless the shop switched it on;
  * every answer is a stored fact: an item the shop stocks, an order's own
    status, or text the owner wrote. Nothing is generated;
  * money, disputes and auto-greetings are never touched here;
  * what it cannot answer goes to the owner, and the customer hears nothing;
  * one customer gets at most MAX_REPLIES_PER_DAY replies a day.
"""
import asyncio
import datetime as dt
import json

import pytest

from app.services import desk, orders
from test_order_desk import CUSTOMER, DB, _shop

PHONE = "919800000001"


def _on(monkeypatch, **biz):
    """A shop with auto-reply on, and every send / owner notice recorded."""
    db = _shop(**{"order_desk_auto_reply": True, **biz})
    sent, told = [], []

    async def send_message(**k):
        sent.append(k)
        return {"sent": True}

    async def notify_owner(bid, text, **k):
        told.append(text)

    from app.services import whatsapp
    monkeypatch.setattr(whatsapp, "send_message", send_message)
    monkeypatch.setattr(whatsapp, "notify_owner", notify_owner)
    return db, sent, told


def _in(db, text, **k):
    return asyncio.run(desk.handle(db, dict(CUSTOMER), PHONE, text, **k))


def _order(db, text):
    return asyncio.run(orders.capture_and_tell(db, dict(CUSTOMER), text))


def _line(db, i=0):
    return db.tables["orders"][-1]["lines"][i]


# ── off unless switched on ─────────────────────────────────────────────────
def test_silent_when_the_shop_has_not_switched_it_on(monkeypatch):
    db, sent, told = _on(monkeypatch, order_desk_auto_reply=False)
    desk.save_topic(db, "b1", "address", "12 Bazaar Road")
    _order(db, "10 box finolex")
    assert _in(db, "shop address?") is False and _in(db, "2") is False
    assert sent == [] and "asked" not in _line(db)


def test_auto_reply_needs_order_desk_itself(monkeypatch):
    db, sent, _ = _on(monkeypatch, order_desk_enabled=False)
    assert orders.flags(db, "b1")["auto_reply"] is False


# ── "which one?" ───────────────────────────────────────────────────────────
def test_an_unclear_item_is_asked_and_the_number_settles_it(monkeypatch):
    db, sent, told = _on(monkeypatch)
    _order(db, "10 box finolex")
    assert sent[0]["message_text"] == (
        'Which one do you mean for "finolex"?\n1. FINOLEX 1.5 SQMM\n2. FINOLEX 2.5 SQMM\n'
        "Reply with the number. Reply 0 if it is none of these.")
    assert sent[0]["to_number"] == PHONE and sent[0]["channel"] == "shop"
    assert _line(db)["asked"] is True and _line(db)["item_id"] is None
    assert _in(db, "2") is True
    ln = _line(db)
    assert (ln["item_name"], ln["match"], ln["rate"]) == ("FINOLEX 2.5 SQMM", "customer", 1850.0)
    assert "Noted: 10 box FINOLEX 2.5 SQMM" in sent[1]["message_text"]
    o = db.tables["orders"][-1]
    assert o["status"] == "drafted" and o["total"] == 18500.0      # the owner still confirms
    assert len(told) == 1                                          # he was told of the order


@pytest.mark.parametrize("reply", ["2", " 2 ", "2.", "no 2", "2nd", "second", "dusra", "2 wala"])
def test_the_ways_a_customer_says_two(monkeypatch, reply):
    db, sent, _ = _on(monkeypatch)
    _order(db, "10 box finolex")
    assert _in(db, reply) is True and _line(db)["item_name"] == "FINOLEX 2.5 SQMM"


def test_none_of_these_goes_to_the_owner(monkeypatch):
    db, sent, _ = _on(monkeypatch)
    _order(db, "10 box finolex")
    assert _in(db, "0") is True
    assert _line(db)["match"] == "none" and _line(db)["item_id"] is None
    assert sent[-1]["message_text"] == "Noted. We will confirm your order shortly."


def test_a_number_that_is_not_on_the_list_is_asked_again(monkeypatch):
    db, sent, _ = _on(monkeypatch)
    _order(db, "10 box finolex")
    assert _in(db, "7") is True
    assert sent[-1]["message_text"].startswith("Which one") and _line(db)["item_id"] is None


def test_two_unclear_lines_are_asked_one_at_a_time(monkeypatch):
    db, sent, _ = _on(monkeypatch)
    _order(db, "10 box finolex\n5 box sqmm 1.5")
    assert len(sent) == 1 and '"finolex"' in sent[0]["message_text"]
    _in(db, "1")
    assert '"sqmm 1.5"' in sent[1]["message_text"]                 # the second question
    _in(db, "2")
    assert [ln["item_name"] for ln in db.tables["orders"][-1]["lines"]] == [
        "FINOLEX 1.5 SQMM", "HAVELLS 1.5 SQMM"]
    assert sent[2]["message_text"].startswith("Noted: ")


def test_a_bare_number_with_nothing_asked_is_left_alone(monkeypatch):
    db, sent, _ = _on(monkeypatch)
    assert _in(db, "2") is False and sent == []


def test_the_owner_can_settle_it_first(monkeypatch):
    db, sent, _ = _on(monkeypatch)
    o = _order(db, "10 box finolex")
    item = next(i for i in orders.load_items(db, "b1") if i["name"] == "FINOLEX 1.5 SQMM")
    orders.confirm(db, "b1", o["id"], [{"item_id": item["id"]}])
    assert _in(db, "2") is False                                   # nothing is waiting any more
    assert _line(db)["item_name"] == "FINOLEX 1.5 SQMM"


def test_a_clear_order_gets_no_message_before_the_owner_confirms(monkeypatch):
    db, sent, _ = _on(monkeypatch)
    _order(db, "20 box finolex 2.5 sqmm")
    assert sent == []


# ── "where is my order?" ───────────────────────────────────────────────────
@pytest.mark.parametrize("text", ["order status?", "mera order kab aayega", "maal dispatch hua kya",
                                  "where is my order"])
def test_order_status_is_the_orders_own_state(monkeypatch, text):
    db, sent, _ = _on(monkeypatch)
    o = _order(db, "20 box finolex 2.5 sqmm")
    assert _in(db, text) is True
    assert "waiting to be confirmed" in sent[-1]["message_text"]
    orders.confirm(db, "b1", o["id"])
    _in(db, text)
    assert sent[-1]["message_text"].endswith("(20 box FINOLEX 2.5 SQMM) is confirmed.")


def test_status_with_no_recent_order_goes_to_the_owner(monkeypatch):
    db, sent, told = _on(monkeypatch)
    assert _in(db, "order status?") is True
    assert sent == [] and len(desk.open_questions(db, "b1")) == 1


# ── the shop's saved answers ───────────────────────────────────────────────
@pytest.mark.parametrize("text, topic", [
    ("shop address bhejo", "address"), ("dukan kahan hai", "address"),
    ("aaj kab tak khula hai", "timings"), ("sunday open?", "timings"),
    ("home delivery hai kya", "delivery"), ("gst number dena", "gst"),
    ("minimum order kitna", "min_order"), ("rate list bhejo", "catalogue"),
])
def test_a_saved_answer_is_sent_word_for_word(monkeypatch, text, topic):
    db, sent, told = _on(monkeypatch)
    desk.save_topic(db, "b1", topic, "ANSWER for " + topic)
    assert _in(db, text) is True
    assert sent[0]["message_text"] == "ANSWER for " + topic and told == []


def test_no_saved_answer_means_the_owner_is_asked_not_the_customer(monkeypatch):
    db, sent, told = _on(monkeypatch)
    assert _in(db, "do you deliver to Hosur?") is True
    assert sent == []                                              # the customer hears nothing
    (q,) = desk.open_questions(db, "b1")
    assert q["question"] == "do you deliver to Hosur?" and q["party_display"] == CUSTOMER["name"]
    assert len(told) == 1 and "nothing was sent" in told[0]
    _in(db, "kya aap credit dete ho?")
    assert len(told) == 1 and len(desk.open_questions(db, "b1")) == 2   # one notice, both kept


def test_the_owners_answer_is_sent_and_reused_only_if_he_says_so(monkeypatch):
    db, sent, _ = _on(monkeypatch)
    _in(db, "do you deliver to Hosur?")
    (q,) = desk.open_questions(db, "b1")
    out = asyncio.run(desk.answer_question(db, "b1", q["id"], "Yes, every Tuesday.", True))
    assert out == "sent" and sent[0]["message_text"] == "Yes, every Tuesday."
    assert desk.open_questions(db, "b1") == []
    assert _in(db, "hosur delivery hoga?") is True                 # same thing, other words
    assert sent[1]["message_text"] == "Yes, every Tuesday."
    desk.forget(db, "b1", q["id"])
    _in(db, "hosur delivery hoga?")
    assert len(sent) == 2 and len(desk.open_questions(db, "b1")) == 1   # back to the owner


def test_an_answer_not_marked_remember_is_never_reused(monkeypatch):
    db, sent, _ = _on(monkeypatch)
    _in(db, "do you deliver to Hosur?")
    (q,) = desk.open_questions(db, "b1")
    asyncio.run(desk.answer_question(db, "b1", q["id"], "Yes, this once.", False))
    _in(db, "do you deliver to Hosur?")
    assert len(sent) == 1 and len(desk.open_questions(db, "b1")) == 1


def test_dismissing_a_question_sends_nothing(monkeypatch):
    db, sent, _ = _on(monkeypatch)
    _in(db, "do you deliver to Hosur?")
    (q,) = desk.open_questions(db, "b1")
    assert asyncio.run(desk.answer_question(db, "b1", q["id"], "", True)) == "dismissed"
    assert sent == [] and desk.open_questions(db, "b1") == []
    with pytest.raises(LookupError):
        asyncio.run(desk.answer_question(db, "b1", q["id"], "late", True))


def test_another_shops_question_cannot_be_answered(monkeypatch):
    db, sent, _ = _on(monkeypatch)
    _in(db, "do you deliver to Hosur?")
    (q,) = desk.open_questions(db, "b1")
    with pytest.raises(LookupError):
        asyncio.run(desk.answer_question(db, "b2", q["id"], "hello", True))
    assert sent == []


# ── what it never touches ──────────────────────────────────────────────────
@pytest.mark.parametrize("text", [
    "payment kab karna hai?",                 # money: the payment flow's
    "what is my balance?",
    "bill bhejo address pe",                  # a bill request, even with a topic word
    "galat maal bheja hai, wapas le jao",     # a dispute
    "ok", "thanks bhai", "",                  # chatter
])
def test_money_disputes_and_chatter_are_left_alone(monkeypatch, text):
    db, sent, told = _on(monkeypatch)
    desk.save_topic(db, "b1", "address", "12 Bazaar Road")
    assert _in(db, text) is False
    assert sent == [] and told == [] and desk.open_questions(db, "b1") == []


def test_a_customer_who_owes_keeps_the_payment_flow_for_unknown_questions(monkeypatch):
    db, sent, told = _on(monkeypatch)
    assert _in(db, "kab tak dena hai?", owes=lambda: True) is False
    assert desk.open_questions(db, "b1") == [] and told == []


def test_at_most_eight_replies_to_one_customer_a_day(monkeypatch):
    db, sent, _ = _on(monkeypatch)
    desk.save_topic(db, "b1", "address", "12 Bazaar Road")
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    db.tables["messages"] = [{"business_id": "b1", "client_id": "c1", "template_name": "desk_answer",
                              "created_at": now} for _ in range(desk.MAX_REPLIES_PER_DAY)]
    assert _in(db, "shop address?") is False and sent == []
    _order(db, "10 box finolex")
    assert sent == [] and "asked" not in _line(db)                 # no question either
    db.tables["messages"] = db.tables["messages"][:-1]
    assert _in(db, "shop address?") is True


def test_replies_past_the_included_count_use_the_plan(monkeypatch):
    db, sent, _ = _on(monkeypatch)
    desk.save_topic(db, "b1", "address", "12 Bazaar Road")
    monkeypatch.setattr(orders, "REPLIES_INCLUDED", 1)
    _in(db, "shop address?")
    db.tables["messages"] = [{"business_id": "b1", "client_id": "c1", "template_name": "desk_answer",
                              "created_at": dt.datetime.now(dt.timezone.utc).isoformat()}]
    _in(db, "shop address?")
    assert [m["metered"] for m in sent] == [False, True]


# ── through the shop's WhatsApp, end to end ────────────────────────────────
def test_inbound_answer_is_handled_and_not_read_as_an_order(monkeypatch):
    from app.services import bot
    db, sent, _ = _on(monkeypatch)
    monkeypatch.setattr(bot, "_clients_by_number", lambda d, n: [dict(CUSTOMER)])
    monkeypatch.setattr(bot, "_client_outstanding", lambda d, b, c: 0)
    run = lambda t: asyncio.run(bot._handle_shop_inbound(db, PHONE, t, None, ""))  # noqa: E731
    assert run("10 box finolex") == ""
    assert run("2") == ""                       # the reply goes out as its own send, logged
    assert len(db.tables["orders"]) == 1 and _line(db)["item_name"] == "FINOLEX 2.5 SQMM"
    assert [m["template_name"] for m in sent] == ["desk_pick", "desk_noted"]


# ── the owner's side ───────────────────────────────────────────────────────
def _phone(monkeypatch):
    from app.routers import mobile
    db, sent, told = _on(monkeypatch)
    monkeypatch.setattr(mobile, "require_db", lambda: db)
    return mobile, db, sent


def test_the_owner_switches_it_and_edits_answers_from_the_phone(monkeypatch):
    mobile, db, sent = _phone(monkeypatch)
    mobile.api_desk_replies(mobile._MOn(token="tok", on=False))
    assert orders.flags(db, "b1")["auto_reply"] is False
    mobile.api_desk_replies(mobile._MOn(token="tok", on=True))
    mobile.api_kb_save(mobile._MKb(token="tok", topic="address", answer="12 Bazaar Road"))
    body = json.loads(mobile.api_desk(token="tok").body)
    assert body["auto_reply"] is True
    assert {"key": "address", "label": "Shop address", "answer": "12 Bazaar Road"} in body["topics"]
    mobile.api_kb_save(mobile._MKb(token="tok", topic="address", answer=""))      # cleared
    assert _in(db, "shop address?") is True and sent == []         # now a question for him
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        mobile.api_kb_save(mobile._MKb(token="tok", topic="horoscope", answer="x"))
    assert e.value.status_code == 400


def test_the_owner_answers_a_question_from_the_phone(monkeypatch):
    mobile, db, sent = _phone(monkeypatch)
    _in(db, "do you deliver to Hosur?")
    (q,) = json.loads(mobile.api_orders(token="tok").body)["questions"]
    assert q["party"] == CUSTOMER["name"] and q["question"] == "do you deliver to Hosur?"
    r = asyncio.run(mobile.api_question_answer(mobile._MAnswer(
        token="tok", id=q["id"], answer="Yes, every Tuesday.", remember=True)))
    assert r == {"ok": True, "result": "sent"} and sent[0]["to_number"] == PHONE
    body = json.loads(mobile.api_desk(token="tok").body)
    (t,) = body["taught"]
    mobile.api_kb_save(mobile._MKb(token="tok", id=t["id"]))                      # forget it
    assert json.loads(mobile.api_desk(token="tok").body)["taught"] == []
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        asyncio.run(mobile.api_question_answer(mobile._MAnswer(token="tok", id=q["id"], answer="x")))
    assert e.value.status_code == 409


def test_a_failed_send_keeps_the_question_open(monkeypatch):
    mobile, db, sent = _phone(monkeypatch)
    _in(db, "do you deliver to Hosur?")

    async def fail(**k):
        return {"sent": False, "reason": "wa_not_connected"}

    from app.services import whatsapp
    monkeypatch.setattr(whatsapp, "send_message", fail)
    (q,) = desk.open_questions(db, "b1")
    r = asyncio.run(mobile.api_question_answer(mobile._MAnswer(token="tok", id=q["id"], answer="Yes")))
    assert r["result"] == "not sent: wa_not_connected" and len(desk.open_questions(db, "b1")) == 1


# ── sales follow-ups ───────────────────────────────────────────────────────
def _bills(cid, days_ago, amount=10000):
    today = dt.datetime.now(orders.IST).date()
    return [{"business_id": "b1", "client_id": cid, "is_opening_balance": False, "amount": amount,
             "invoice_date": (today - dt.timedelta(days=d)).isoformat()} for d in days_ago]


def test_a_regular_customer_gone_quiet_is_due_to_reorder(monkeypatch):
    mobile, db, _ = _phone(monkeypatch)
    db.tables["clients"].append({"id": "c2", "business_id": "b1", "name": "Gupta Stores",
                                 "whatsapp_number": "9800000002"})
    db.tables["bills"] = (
        _bills("c1", [70, 60, 50, 40], 20000)        # every 10 days, quiet for 40: due
        + _bills("c2", [45, 30, 15, 2])              # every 15 days, billed 2 days ago: fine
        + _bills("c3", [90, 20])                     # too few bills to know a pattern
        + [{"business_id": "b1", "client_id": "c1", "is_opening_balance": True, "amount": 5,
            "invoice_date": dt.date.today().isoformat()}])        # an opening balance is not a sale
    assert orders.reorder_due(db, "b1") == [
        {"client_id": "c1", "every_days": 10, "quiet_days": 40, "usual_amount": 20000.0}]
    (row,) = json.loads(mobile.api_followups(token="tok").body)["due"]
    assert (row["name"], row["every_days"], row["quiet_days"], row["usual"]) == (
        CUSTOMER["name"], 10, 40, "20,000")
    assert orders.reorder_due(db, "b2") == []                      # another shop sees nothing


def test_the_screens_are_wired():
    from app.routers.mobile_ui import APP_HTML
    for call in ("post('desk/replies'", "post('kb/save'", "post('question/answer'",
                 "api('desk')", "api('followups')"):
        assert call in APP_HTML, call
