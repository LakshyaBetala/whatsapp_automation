"""Big and messy orders: the shop's short forms, and the AI second reader.

The rules that must never break:
  * code's own match always wins over the model's;
  * the model can only point at an item on this shop's list, and the numbers the
    customer wrote must be in that item's name;
  * a word the shop's list does not know (maybe a brand it does not stock) is
    never chosen for, only suggested;
  * the model dropping a line never loses it;
  * a customer is never questioned line after line about a big order.
"""
import asyncio
import json

import pytest

from app.services import cloud_api, desk, order_ai, order_match as om, orders
from test_order_desk import CUSTOMER, ITEMS, _shop

# the shop's list in the order the model sees it (by name)
FIN15, FIN25, HAV15, KUNDAN = 1, 2, 3, 4


def _ai(monkeypatch, lines):
    """Switch the reader on with a model that answers `lines`. Returns the calls."""
    calls = []

    async def generate(payload, **k):
        calls.append(payload["contents"][0]["parts"][0]["text"])
        return {"candidates": [{"content": {"parts": [{"text": json.dumps({"lines": lines})}]}}]}

    monkeypatch.setattr(order_ai, "is_configured", lambda: True)
    monkeypatch.setattr(order_ai.llm, "generate", generate)
    return calls


def _sends(monkeypatch):
    sent = []

    async def send_message(**k):
        sent.append(k)
        return {"sent": True}

    async def notify_owner(*a, **k):
        pass

    from app.services import whatsapp
    monkeypatch.setattr(whatsapp, "send_message", send_message)
    monkeypatch.setattr(whatsapp, "notify_owner", notify_owner)
    return sent


def _order(db, text):
    return asyncio.run(orders.capture_and_tell(db, dict(CUSTOMER), text))


def _got(order):
    return [(ln["item_name"], ln["qty"], ln["match"]) for ln in order["lines"]]


# ── the shop's short forms ─────────────────────────────────────────────────
def test_short_forms_are_typed_one_per_line():
    assert om.parse_shorthand("BL = Black\nfl=finolex, rd = red\n2.5 = 4\nx = x\nnonsense") == {
        "bl": "black", "fl": "finolex", "rd": "red"}       # never a number, never itself


def test_a_short_form_is_read_as_the_word_it_stands_for(monkeypatch):
    db = _shop(order_desk_shorthand={"fl": "finolex", "hv": "havells"})
    _sends(monkeypatch)
    assert _got(_order(db, "20 box fl 2.5\n5 box hv 1.5")) == [
        ("FINOLEX 2.5 SQMM", 20, "single"), ("HAVELLS 1.5 SQMM", 5, "single")]


def test_what_the_owner_taught_still_wins_over_a_short_form():
    items = [dict(i, id=str(n), aliases=[]) for n, i in enumerate(ITEMS)]
    items[2]["aliases"] = ["fl special"]                  # taught: "fl special" = Havells 1.5
    m = om.match("fl special", items, None, {"fl": "finolex"})
    assert (m["match"], m["item"]["name"]) == ("alias", "HAVELLS 1.5 SQMM")


def test_the_owner_saves_short_forms_from_the_phone(monkeypatch):
    from app.routers import mobile
    db = _shop()
    monkeypatch.setattr(mobile, "require_db", lambda: db)
    mobile.api_kb_save(mobile._MKb(token="tok", topic="shorthand", answer="FL = Finolex\nbl = black"))
    assert orders.flags(db, "b1")["shorthand"] == {"fl": "finolex", "bl": "black"}
    assert json.loads(mobile.api_desk(token="tok").body)["shorthand"] == "fl = finolex\nbl = black"


# ── the second reader ──────────────────────────────────────────────────────
def test_a_clear_order_never_reaches_the_model(monkeypatch):
    calls = _ai(monkeypatch, [])
    _sends(monkeypatch)
    _order(_shop(), "20 box finolex 2.5 sqmm")
    assert calls == []


def test_off_by_default_in_tests_and_when_no_ai_is_set_up(monkeypatch):
    _sends(monkeypatch)
    o = _order(_shop(), "wahi wala finolex bhej do")
    assert [ln["match"] for ln in o["lines"]] == ["pick"]          # exactly as code read it


def test_a_message_code_cannot_split_is_split_and_matched(monkeypatch):
    """The founder's example: sizes and short forms, no quantities."""
    db = _shop(order_desk_shorthand={"fl": "finolex"})
    calls = _ai(monkeypatch, [{"words": "2.5 fl", "qty": None, "unit": None, "item": FIN25},
                              {"words": "1.5 fl", "qty": None, "unit": None, "item": FIN15}])
    _sends(monkeypatch)
    o = _order(db, "2.5 FL, 1.5 FL wire")
    assert _got(o) == [("FINOLEX 2.5 SQMM", None, "single"), ("FINOLEX 1.5 SQMM", None, "single")]
    assert "fl = finolex" in calls[0] and "1. FINOLEX 1.5 SQMM (box)" in calls[0]
    assert o["status"] == "drafted"                                # the owner adds quantities


def test_the_models_pick_is_marked_for_the_owner(monkeypatch):
    _ai(monkeypatch, [{"words": "1.5 sqmm", "qty": 5, "unit": "box", "item": HAV15}])
    _sends(monkeypatch)
    (ln,) = _order(_shop(), "5 box 1.5 sqmm")["lines"]
    assert (ln["item_name"], ln["match"], ln["qty"]) == ("HAVELLS 1.5 SQMM", "ai", 5)
    assert [c["name"] for c in ln["candidates"]] == ["FINOLEX 1.5 SQMM"]   # one tap to change


def test_a_brand_the_shop_does_not_stock_is_only_ever_suggested(monkeypatch):
    _ai(monkeypatch, [{"words": "polycab 2.5", "qty": 10, "unit": "box", "item": FIN25}])
    _sends(monkeypatch)
    (ln,) = _order(_shop(), "10 box polycab 2.5")["lines"]
    assert ln["item_id"] is None and ln["match"] == "pick"
    assert ln["candidates"][0]["name"] == "FINOLEX 2.5 SQMM"


def test_a_model_that_drops_a_line_is_ignored(monkeypatch):
    _ai(monkeypatch, [{"words": "finolex 2.5 sqmm", "qty": 20, "unit": "box", "item": FIN25}])
    _sends(monkeypatch)
    o = _order(_shop(), "20 box finolex 2.5 sqmm\n3 box unknown thing")
    assert len(o["lines"]) == 2 and o["lines"][1]["match"] == "none"


@pytest.mark.parametrize("row, why", [
    ({"words": "sqmm 2.5", "qty": 2, "item": HAV15}, "the number lock: 2.5 is not in HAVELLS 1.5"),
    ({"words": "wire", "qty": 2, "item": 99}, "an item that is not on the list"),
    ({"words": "wire", "qty": 2, "item": 0}, "an item that is not on the list"),
    ({"words": "wire", "qty": 2, "item": "2"}, "not a number"),
])
def test_a_bad_choice_is_dropped(row, why):
    items = [dict(i, id=str(n)) for n, i in enumerate(ITEMS)]
    data = {"candidates": [{"content": {"parts": [{"text": json.dumps({"lines": [row]})}]}}]}
    (ln,) = order_ai.parse(data, items)
    assert ln["item"] is None, why


def test_bad_quantities_and_garbage_answers():
    items = [dict(i, id=str(n)) for n, i in enumerate(ITEMS)]
    wrap = lambda t: {"candidates": [{"content": {"parts": [{"text": t}]}}]}  # noqa: E731
    (ln,) = order_ai.parse(wrap(json.dumps({"lines": [
        {"words": "KS 1245", "qty": -4, "unit": "PCS", "item": KUNDAN}]})), items)
    assert ln["qty"] is None and ln["unit"] == "pc" and ln["item"]["name"] == "KS-1245 KUNDAN SET"
    assert order_ai.parse(wrap("sorry, I cannot"), items) is None
    assert order_ai.parse({}, items) is None


def test_a_big_shop_sends_the_model_only_the_likely_items():
    items = [{"id": str(n), "name": f"CABLE TIE {n} MM", "unit": "pc"} for n in range(1, 400)]
    items += [dict(i, id="x" + str(n)) for n, i in enumerate(ITEMS)]
    names = [i["name"] for i in order_ai.shortlist("20 box finolex 2.5\n2 pc ks 1245", items, None)]
    assert "FINOLEX 2.5 SQMM" in names and "KS-1245 KUNDAN SET" in names
    assert len(names) <= 2 * order_ai.PER_CHUNK


def test_a_hundred_line_order_is_read_whole():
    text = "\n".join(f"{n} box finolex 2.5 sqmm" for n in range(1, 101))
    assert len(om.parse_lines(text)) == 100


def test_a_pasted_practice_order_gets_the_second_reading_too(monkeypatch):
    from app.routers import mobile
    db = _shop()
    monkeypatch.setattr(mobile, "require_db", lambda: db)
    _ai(monkeypatch, [{"words": "1.5 sqmm", "qty": 5, "unit": "box", "item": HAV15}])
    mobile.api_order_practice(mobile._MPractice(token="tok", text="5 box 1.5 sqmm"))
    assert db.tables["orders"][-1]["lines"][0]["match"] == "ai"


# ── never an interrogation ─────────────────────────────────────────────────
def test_a_big_unclear_order_goes_to_the_owner_not_back_to_the_customer(monkeypatch):
    db = _shop(order_desk_auto_reply=True)
    sent = _sends(monkeypatch)
    _order(db, "10 box finolex\n5 box sqmm 1.5\n3 box havells sqmm\n2 box wire kuch bhi")
    assert sent == []                                              # four open lines: no questions
    _order(db, "10 box finolex\n5 box sqmm 1.5")
    assert len(sent) == 1                                          # two: asked, one at a time


# ── choices the customer taps (official WhatsApp API) ──────────────────────
def test_the_question_carries_its_choices_for_a_tap(monkeypatch):
    db = _shop(order_desk_auto_reply=True)
    sent = _sends(monkeypatch)
    _order(db, "10 box finolex")
    assert sent[0]["options"] == ["FINOLEX 1.5 SQMM", "FINOLEX 2.5 SQMM"]
    assert "1. FINOLEX 1.5 SQMM" in sent[0]["message_text"]        # and still works typed


def test_the_tap_list_fits_metas_limits_and_answers_like_a_typed_number():
    long = "FINOLEX 2.5 SQMM FR-LSH 90 MTR COIL RED"
    c = cloud_api.choice_list("Which one?", [long, "HAVELLS 1.5"])
    rows = c["action"]["sections"][0]["rows"]
    assert [r["id"] for r in rows] == ["1", "2", "0"]
    assert rows[0]["title"] == long[:24] and rows[0]["description"] == long
    assert "description" not in rows[1] and rows[2]["title"] == "None of these"
    assert all(len(r["title"]) <= 24 for r in rows) and len(c["action"]["button"]) <= 20
    body = {"entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "P"}, "messages": [
            {"from": "919800000001", "id": "w1", "type": "interactive",
             "interactive": {"type": "list_reply", "list_reply": {"id": "2", "title": "HAVELLS 1.5"}}},
            {"from": "919800000001", "id": "w2", "type": "interactive",
             "interactive": {"type": "button_reply", "button_reply": {"id": "0", "title": "None"}}}]}}]}]}
    inbound, _ = cloud_api.parse_webhook(body)
    assert [m["text"] for m in inbound] == ["2", "0"]
    assert [desk._choice(m["text"]) for m in inbound] == [2, 0]


def test_a_line_without_a_unit_is_kept_not_dropped(monkeypatch):
    _sends(monkeypatch)
    o = _order(_shop(), "hello sir\n10 box finolex 2.5 sqmm\n5 havells 1.5\nthanks")
    assert [(ln["words"], ln["qty"]) for ln in o["lines"]] == [
        ("finolex 2.5 sqmm", 10), ("5 havells 1.5", None)]
