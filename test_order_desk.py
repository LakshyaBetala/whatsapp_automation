"""Order Desk: orders from a shop's customers, end to end.

The rules that must never break:
  * a payment promise or payment message is never read as an order;
  * the number lock: "2.5 sqmm" never matches the 1.5 sqmm item;
  * nothing reaches the customer before the owner confirms;
  * an order is written into Tally at most once (claim before post);
  * every read and write is scoped to one shop.
"""
import asyncio
import datetime as dt
import os
import sys
import xml.etree.ElementTree as ET
from unittest.mock import MagicMock

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from app.services import order_match as om          # noqa: E402
from app.services import orders                     # noqa: E402
from tally_agent import tally_xml as tx             # noqa: E402


# ── a small in-memory Supabase ─────────────────────────────────────────────
class _Res:
    def __init__(self, data, count=None):
        self.data, self.count = data, count


class _Q:
    def __init__(self, db, name):
        self.db, self.name = db, name
        self.f, self.op = [], ("select", None)
        self._order = self._range = self._limit = None
        self._count = False

    def select(self, *a, count=None, **k):
        self.op, self._count = ("select", None), count == "exact"
        return self

    def eq(self, c, v):
        self.f.append(lambda r, c=c, v=v: r.get(c) == v)
        return self

    def in_(self, c, vs):
        vs = list(vs)
        self.f.append(lambda r, c=c: r.get(c) in vs)
        return self

    def lt(self, c, v):
        self.f.append(lambda r, c=c, v=v: r.get(c) is not None and str(r.get(c)) < str(v))
        return self

    def gte(self, c, v):
        self.f.append(lambda r, c=c, v=v: r.get(c) is not None and str(r.get(c)) >= str(v))
        return self

    def order(self, c, desc=False):
        self._order = (c, desc)
        return self

    def range(self, a, b):
        self._range = (a, b)
        return self

    def limit(self, n):
        self._limit = n
        return self

    def insert(self, rows):
        self.op = ("insert", rows)
        return self

    def update(self, patch):
        self.op = ("update", patch)
        return self

    def upsert(self, rows, on_conflict=""):
        self.op = ("upsert", (rows, on_conflict))
        return self

    def execute(self):
        rows = self.db.tables.setdefault(self.name, [])
        hit = [r for r in rows if all(f(r) for f in self.f)]
        kind, arg = self.op
        if kind == "select":
            out = list(hit)
            if self._order:
                out.sort(key=lambda r: str(r.get(self._order[0]) or ""), reverse=self._order[1])
            if self._range:
                out = out[self._range[0]:self._range[1] + 1]
            if self._limit is not None:
                out = out[:self._limit]
            return _Res([dict(r) for r in out], len(hit) if self._count else None)
        if kind == "insert":
            done = []
            for r in ([arg] if isinstance(arg, dict) else arg):
                r = {"id": f"{self.name}-{len(rows) + 1}",
                     "created_at": dt.datetime.now(dt.timezone.utc).isoformat(), **r}
                rows.append(r)
                done.append(dict(r))
            return _Res(done)
        if kind == "update":
            for r in hit:
                r.update(arg)
            return _Res([dict(r) for r in hit])
        new, keys = arg[0], [k.strip() for k in arg[1].split(",")]
        done = []
        for r in new:
            old = next((x for x in rows if all(x.get(k) == r.get(k) for k in keys)), None)
            if old:
                old.update(r)
                done.append(dict(old))
            else:
                r = {"id": f"{self.name}-{len(rows) + 1}", "aliases": [], **r}
                rows.append(r)
                done.append(dict(r))
        return _Res(done)


class DB:
    def __init__(self, **tables):
        self.tables = {k: list(v) for k, v in tables.items()}

    def table(self, name):
        return _Q(self, name)


BIZ = {"id": "b1", "business_name": "RISHAB TRADING", "agent_token": "tok",
       "plan": "pro", "order_desk_enabled": True, "order_desk_tally_write": False}
CUSTOMER = {"id": "c1", "business_id": "b1", "name": "Sharma Electricals",
            "whatsapp_number": "919800000001", "language": "hi"}
ITEMS = [
    {"name": "FINOLEX 1.5 SQMM", "unit": "box", "rate": 1200, "stock": 30},
    {"name": "FINOLEX 2.5 SQMM", "unit": "box", "rate": 1850, "stock": 140},
    {"name": "HAVELLS 1.5 SQMM", "unit": "box", "rate": 1300, "stock": 0},
    {"name": "KS-1245 KUNDAN SET", "unit": "pc", "rate": 950, "stock": 12},
]


def _shop(**biz):
    db = DB(businesses=[{**BIZ, **biz}], clients=[dict(CUSTOMER)])
    orders.store_items(db, "b1", ITEMS, source="tally")
    return db


# ── reading an order ───────────────────────────────────────────────────────
@pytest.mark.parametrize("text, words, qty, unit", [
    ("20 box finolex 2.5 sqmm", "finolex 2.5 sqmm", 20, "box"),
    ("finolex 2.5 sqmm 20 box", "finolex 2.5 sqmm", 20, "box"),
    ("20box finolex 2.5sqmm pls send", "finolex 2.5 sqmm", 20, "box"),
    ("bhaiya 2 dozen KS-1245 bhej do", "ks 1245", 2, "dozen"),
    ("KS-1245 x 2", "ks 1245", 2, None),
    ("2x KS-1245", "ks 1245", 2, None),
    ("50 kg caustic soda", "caustic soda", 50, "kg"),
    ("finolex 2.5 sqmm 90 mtr 20 box", "finolex 2.5 sqmm 90 mtr", 20, "box"),
])
def test_reads_one_order_line(text, words, qty, unit):
    (line,) = om.parse_lines(text)
    assert (line["words"], line["qty"], line["unit"]) == (words, qty, unit)


def test_reads_several_lines():
    lines = om.parse_lines("20 box finolex 2.5 sqmm\n10 box havells 1.5 sqmm, 5 pcs ks 1245")
    assert [(ln["words"], ln["qty"]) for ln in lines] == [
        ("finolex 2.5 sqmm", 20), ("havells 1.5 sqmm", 10), ("ks 1245", 5)]


@pytest.mark.parametrize("text", [
    "20 tarikh ko bhej dunga",                    # a promise to pay, not an order
    "Monday 5 baje payment kar dunga",
    "paid 5000 by neft today",
    "send the bill for 20 box",                   # about a bill: payment flow
    "what is my balance",
    "ok sir",
    "finolex 2.5 sqmm",                           # no quantity: owner reads it himself
    "wire 90 mtr",                                # a size at the end, not a quantity
])
def test_never_mistakes_these_for_an_order(text):
    assert not om.looks_like_order(text)


def test_recognises_a_plain_order():
    assert om.looks_like_order("20 box finolex 2.5 sqmm")


def test_a_huge_message_is_read_safely():
    assert len(om.parse_lines("1 box wire\n" * 5000)) == om.MAX_LINES


# ── matching it to the shop's items ────────────────────────────────────────
def _items():
    return [{**it, "id": f"i{n}", "aliases": []} for n, it in enumerate(ITEMS)]


def test_number_lock_never_matches_the_wrong_size():
    m = om.match("finolex 2.5", _items())
    assert m["match"] == "single" and m["item"]["name"] == "FINOLEX 2.5 SQMM"
    assert om.match("finolex 4 sqmm", _items())["match"] == "none"


def test_a_brand_the_shop_does_not_stock_is_never_swapped_silently():
    m = om.match("polycab 2.5", _items())          # no Polycab here; Finolex 2.5 exists
    assert m["match"] == "pick" and m["item"] is None
    assert [c["name"] for c in m["candidates"]] == ["FINOLEX 2.5 SQMM"]
    assert om.match("polycab cable", _items())["match"] == "none"


def test_two_possible_items_go_to_the_owner():
    m = om.match("finolex wire", _items())
    assert m["match"] == "pick" and m["item"] is None
    assert {c["name"] for c in m["candidates"]} == {"FINOLEX 1.5 SQMM", "FINOLEX 2.5 SQMM"}


def test_exact_name_and_learned_words_win():
    items = _items()
    assert om.match("Finolex 2.5 Sqmm", items)["match"] == "name"
    items[0]["aliases"] = ["fino chhota"]
    m = om.match("fino chhota", items)
    assert m["match"] == "alias" and m["item"]["name"] == "FINOLEX 1.5 SQMM"


def test_a_short_form_of_a_brand_still_matches():
    assert om.match("havel 1.5", _items())["item"]["name"] == "HAVELLS 1.5 SQMM"


def test_a_code_alone_matches():
    assert om.match("ks 1245", _items())["item"]["name"] == "KS-1245 KUNDAN SET"


def test_empty_words_match_nothing():
    assert om.match("pls send", _items())["match"] == "none"


# ── an item list from any software ─────────────────────────────────────────
def test_reads_a_csv_from_any_software():
    csv_text = ("﻿Item Name,Unit,Selling Price,Closing Stock\n"
                "FINOLEX 2.5 SQMM,box,\"1,850.00\",140\n"
                "HAVELLS 1.5 SQMM,,1300,\"25 Nos\"\n"
                ",,,\nGrand Total,,,165\n")
    items = om.parse_item_csv(csv_text)
    assert items == [
        {"name": "FINOLEX 2.5 SQMM", "unit": "box", "rate": 1850.0, "stock": 140.0},
        {"name": "HAVELLS 1.5 SQMM", "unit": "nos", "rate": 1300.0, "stock": 25.0}]


def test_a_csv_with_no_heading_uses_the_first_column():
    assert [i["name"] for i in om.parse_item_csv("WIRE A\nWIRE B\n")] == ["WIRE A", "WIRE B"]


# ── the order's life ───────────────────────────────────────────────────────
def test_items_list_replaces_the_old_one_and_keeps_learned_words(monkeypatch):
    db = DB(businesses=[BIZ])
    monkeypatch.setattr(orders, "_now", lambda: dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc))
    orders.store_items(db, "b1", ITEMS, source="tally")
    first = {r["name"]: r for r in db.tables["stock_items"]}
    orders.learn(db, "b1", first["FINOLEX 2.5 SQMM"]["id"], "fino 2.5")
    monkeypatch.setattr(orders, "_now", lambda: dt.datetime(2026, 11, 2, tzinfo=dt.timezone.utc))
    orders.store_items(db, "b1", ITEMS[1:], source="tally")
    now = {r["name"]: r for r in db.tables["stock_items"]}
    assert now["FINOLEX 1.5 SQMM"]["active"] is False            # gone from Tally
    assert now["FINOLEX 2.5 SQMM"]["active"] is True
    assert now["FINOLEX 2.5 SQMM"]["aliases"] == ["fino 2.5"]    # learning survived


def test_capture_matches_lines_and_prices_them():
    db = _shop()
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm\n2 dozen ks 1245")
    a, b = o["lines"]
    assert a["item_name"] == "FINOLEX 2.5 SQMM" and a["rate"] == 1850 and a["stock"] == 140
    assert b["item_name"] == "KS-1245 KUNDAN SET"
    assert o["total"] == 20 * 1850 + 2 * 950 and o["status"] == "drafted"


def test_an_order_code_cannot_read_is_kept_for_the_owner_not_dropped():
    db = _shop()
    o = orders.capture(db, "b1", CUSTOMER, "bhaiya wahi wala bhej do")
    assert len(o["lines"]) == 1 and o["lines"][0]["item_name"] is None


def test_confirm_without_tally_keeps_an_order_slip_and_learns():
    db = _shop()
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex wire")      # two finolex: pick
    pick = next(r for r in db.tables["stock_items"] if r["name"] == "FINOLEX 1.5 SQMM")
    done = orders.confirm(db, "b1", o["id"], [{"item_id": pick["id"], "qty": 25}])
    assert done["status"] == "noted"
    assert done["lines"][0]["item_name"] == "FINOLEX 1.5 SQMM" and done["lines"][0]["qty"] == 25
    assert done["total"] == 25 * 1200
    # the next customer who writes it the same way is matched on their own
    again = orders.capture(db, "b1", CUSTOMER, "10 box finolex wire")
    assert again["lines"][0]["match"] == "alias"


def test_confirm_with_tally_writing_queues_it_for_the_desktop():
    db = _shop(order_desk_tally_write=True)
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    assert orders.confirm(db, "b1", o["id"], tally_write=True)["status"] == "confirmed"


def test_an_unmatched_line_is_never_sent_to_tally():
    db = _shop(order_desk_tally_write=True)
    o = orders.capture(db, "b1", CUSTOMER, "20 box something new")
    assert orders.confirm(db, "b1", o["id"], tally_write=True)["status"] == "noted"


@pytest.mark.parametrize("edit", [{"qty": 0}, {"qty": -3}, {"rate": -1}, {"item_id": "not-ours"}])
def test_bad_edits_are_refused(edit):
    db = _shop()
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    with pytest.raises(ValueError):
        orders.confirm(db, "b1", o["id"], [edit])


def test_another_shop_cannot_touch_this_order():
    db = _shop()
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    with pytest.raises(LookupError):
        orders.confirm(db, "someone-else", o["id"])
    assert not orders.reject(db, "someone-else", o["id"])


def test_reject_only_once():
    db = _shop()
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    assert orders.reject(db, "b1", o["id"]) and not orders.reject(db, "b1", o["id"])


def test_tally_claim_hands_an_order_out_exactly_once():
    db = _shop(order_desk_tally_write=True)
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    orders.confirm(db, "b1", o["id"], tally_write=True)
    first = orders.claim_confirmed(db, "b1")
    assert [r["id"] for r in first] == [o["id"]] and orders.claim_confirmed(db, "b1") == []
    out = orders.for_agent(first[0])
    assert out["party_ledger"] == "Sharma Electricals" and out["order_no"].startswith("ASVA-")
    assert out["lines"] == [{"item_name": "FINOLEX 2.5 SQMM", "qty": 20, "unit": "box",
                             "rate": 1850, "discount": 0}]
    orders.report(db, "b1", o["id"], True, voucher_id="42")
    row = orders.get(db, "b1", o["id"])
    assert row["status"] == "posted" and row["tally_voucher_id"] == "42"


def test_a_stuck_post_is_handed_back(monkeypatch):
    db = _shop(order_desk_tally_write=True)
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    orders.confirm(db, "b1", o["id"], tally_write=True)
    orders.claim_confirmed(db, "b1")
    later = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=orders.POSTING_STALE_MINUTES + 1)
    monkeypatch.setattr(orders, "_now", lambda: later)
    assert [r["id"] for r in orders.claim_confirmed(db, "b1")] == [o["id"]]


def test_a_failed_post_can_be_confirmed_again():
    db = _shop(order_desk_tally_write=True)
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    orders.confirm(db, "b1", o["id"], tally_write=True)
    orders.claim_confirmed(db, "b1")
    orders.report(db, "b1", o["id"], False, error="Could not find ledger Sales")
    assert orders.get(db, "b1", o["id"])["status"] == "failed"
    assert orders.confirm(db, "b1", o["id"], tally_write=True)["status"] == "confirmed"


def test_the_customer_reply_states_facts_only():
    db = _shop()
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    text = orders.reply_text(o, "Rishab Trading")
    assert "Order noted" in text and "20 box FINOLEX 2.5 SQMM @ Rs 1,850" in text
    assert "Total: Rs 37,000" in text and text.endswith("Rishab Trading")
    assert "asva" not in text.lower() and "%" not in text          # never a marketing line


def test_switched_off_when_the_columns_do_not_exist():
    class Broken:
        def table(self, name):
            raise RuntimeError("column does not exist")
    assert orders.flags(Broken(), "b1") == {"enabled": False, "tally_write": False,
                                            "auto_reply": False, "shorthand": {}}


def test_owner_hears_once_per_busy_spell(monkeypatch):
    db = _shop()
    told = []

    async def notify(bid, text, **k):
        told.append(text)
        db.tables.setdefault("messages", []).append(
            {"business_id": bid, "template_name": "order_new",
             "created_at": dt.datetime.now(dt.timezone.utc).isoformat()})
        return {"sent": True}

    from app.services import whatsapp
    monkeypatch.setattr(whatsapp, "notify_owner", notify)
    client = dict(CUSTOMER)
    asyncio.run(orders.capture_and_tell(db, client, "20 box finolex 2.5 sqmm"))
    asyncio.run(orders.capture_and_tell(db, client, "10 box havells 1.5 sqmm"))
    assert len(told) == 1 and "Nothing has been sent to them" in told[0]
    assert len(db.tables["orders"]) == 2                    # both orders kept


# ── where messages come in ─────────────────────────────────────────────────
def _inbound(monkeypatch, text, *, enabled=True, owes=0):
    from app.services import bot
    caught = []

    async def capture_and_tell(db, client, t):
        caught.append(t)

    monkeypatch.setattr(bot, "_clients_by_number", lambda db, n: [dict(CUSTOMER)])
    monkeypatch.setattr(bot, "_client_outstanding", lambda db, b, c: owes)
    monkeypatch.setattr(orders, "enabled", lambda db, b: enabled)
    monkeypatch.setattr(orders, "capture_and_tell", capture_and_tell)
    out = asyncio.run(bot._handle_shop_inbound(DB(), "919800000001", text, None, ""))
    return out, caught


def test_a_customer_who_owes_nothing_can_still_order(monkeypatch):
    out, caught = _inbound(monkeypatch, "20 box finolex 2.5 sqmm")
    assert out == "" and caught == ["20 box finolex 2.5 sqmm"]     # silent to the customer


def test_no_orders_when_order_desk_is_off(monkeypatch):
    assert _inbound(monkeypatch, "20 box finolex 2.5 sqmm", enabled=False)[1] == []


def test_a_payment_message_is_never_taken_as_an_order(monkeypatch):
    assert _inbound(monkeypatch, "paid 20000 by neft for 20 box")[1] == []


def test_an_order_the_ai_recognised_is_kept_not_dropped(monkeypatch):
    from app.services import intent, reply_rules, replies
    caught = []

    async def classify(text):
        return {"intent": "order", "confidence": 0.9}

    async def capture_and_tell(db, client, t):
        caught.append(t)

    monkeypatch.setattr(replies, "require_db", lambda: DB())
    monkeypatch.setattr(reply_rules, "match", lambda text: None)
    monkeypatch.setattr(intent, "classify", classify)
    monkeypatch.setattr(orders, "enabled", lambda db, b: True)
    monkeypatch.setattr(orders, "capture_and_tell", capture_and_tell)
    acted = asyncio.run(replies.capture_reply(dict(CUSTOMER), "wahi wala maal bhej do bhaiya"))
    assert acted is True and caught == ["wahi wala maal bhej do bhaiya"]


# ── the owner's phone ──────────────────────────────────────────────────────
def _phone(monkeypatch, **biz):
    from app.routers import mobile
    db = _shop(**biz)
    db.tables["bills"] = [{"business_id": "b1", "client_id": "c1", "outstanding": 210000,
                           "due_date": (dt.date.today() - dt.timedelta(days=94)).isoformat(),
                           "status": "overdue"}]
    monkeypatch.setattr(mobile, "require_db", lambda: db)
    return mobile, db


def test_phone_shows_the_card_with_what_they_owe(monkeypatch):
    mobile, db = _phone(monkeypatch)
    orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    import json
    body = json.loads(mobile.api_orders(token="tok").body)
    (card,) = body["orders"]
    assert body["enabled"] and body["items"] == len(ITEMS)
    assert card["owes"] == "2,10,000" and card["days_late"] == 94
    assert card["total"] == "37,000" and card["lines"][0]["amount"] == "37,000"


def test_phone_shows_nothing_when_order_desk_is_off(monkeypatch):
    mobile, _ = _phone(monkeypatch, order_desk_enabled=False)
    import json
    assert json.loads(mobile.api_orders(token="tok").body) == {
        "enabled": False, "orders": [], "items": 0}


def test_confirm_tells_the_customer_only_then(monkeypatch):
    mobile, db = _phone(monkeypatch)
    sent = []

    async def send_message(**k):
        sent.append(k)
        return {"sent": True}

    from app.services import whatsapp
    monkeypatch.setattr(whatsapp, "send_message", send_message)
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    assert sent == []                                          # captured: nothing sent
    r = asyncio.run(mobile.api_order_confirm(mobile._MOrderConfirm(token="tok", id=o["id"])))
    assert r == {"ok": True, "status": "noted", "reply": "sent"}
    (msg,) = sent
    assert msg["to_number"] == "919800000001" and msg["channel"] == "shop"
    assert msg["message_text"].startswith("Order noted")
    # confirming again never messages the customer twice
    asyncio.run(mobile.api_order_confirm(mobile._MOrderConfirm(token="tok", id=o["id"])))
    assert len(sent) == 1


def test_confirm_can_skip_the_reply(monkeypatch):
    mobile, db = _phone(monkeypatch)
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    r = asyncio.run(mobile.api_order_confirm(
        mobile._MOrderConfirm(token="tok", id=o["id"], send_reply=False)))
    assert r["reply"] is None


def test_phone_rejects_a_bad_token_and_a_bad_edit(monkeypatch):
    from fastapi import HTTPException
    mobile, db = _phone(monkeypatch)
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    with pytest.raises(HTTPException) as e:
        asyncio.run(mobile.api_order_confirm(mobile._MOrderConfirm(token="nope", id=o["id"])))
    assert e.value.status_code == 401
    with pytest.raises(HTTPException) as e:
        asyncio.run(mobile.api_order_confirm(mobile._MOrderConfirm(
            token="tok", id=o["id"], lines=[mobile._MOrderEdit(qty=0)])))
    assert e.value.status_code == 400


def test_item_upload_needs_order_desk_and_a_readable_file(monkeypatch):
    from fastapi import HTTPException
    mobile, db = _phone(monkeypatch)
    r = mobile.api_items_upload(mobile._MItems(token="tok", csv="Item,Rate\nNEW WIRE,99\n"))
    assert r == {"ok": True, "stored": 1, "priced": 1}
    with pytest.raises(HTTPException) as e:
        mobile.api_items_upload(mobile._MItems(token="tok", csv=""))
    assert e.value.status_code == 400
    mobile, _ = _phone(monkeypatch, order_desk_enabled=False)
    with pytest.raises(HTTPException) as e:
        mobile.api_items_upload(mobile._MItems(token="tok", csv="Item\nX\n"))
    assert e.value.status_code == 409


def test_phone_item_search(monkeypatch):
    mobile, _ = _phone(monkeypatch)
    import json
    names = [i["name"] for i in json.loads(mobile.api_items(token="tok", q="finolex").body)["items"]]
    assert names == ["FINOLEX 1.5 SQMM", "FINOLEX 2.5 SQMM"]


# ── running cost: order replies are counted ────────────────────────────────
def _fake_send(monkeypatch, result=None):
    sent = []

    async def send_message(**k):
        sent.append(k)
        return result or {"sent": True}

    from app.services import whatsapp
    monkeypatch.setattr(whatsapp, "send_message", send_message)
    return sent


def test_order_replies_are_free_up_to_the_included_count_then_metered(monkeypatch):
    mobile, db = _phone(monkeypatch)
    sent = _fake_send(monkeypatch)
    monkeypatch.setattr(orders, "REPLIES_INCLUDED", 1)
    for _ in range(2):
        o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
        asyncio.run(mobile.api_order_confirm(mobile._MOrderConfirm(token="tok", id=o["id"])))
    assert [m["metered"] for m in sent] == [False, True]
    assert orders.replies_this_month(db, "b1") == 2


def test_a_reply_past_the_allowance_tells_the_owner_plainly(monkeypatch):
    mobile, db = _phone(monkeypatch)
    _fake_send(monkeypatch, {"sent": False, "reason": "limit_reached"})
    o = orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")
    r = asyncio.run(mobile.api_order_confirm(mobile._MOrderConfirm(token="tok", id=o["id"])))
    assert r["reply"] == "not sent: this month's messages are used up"
    assert orders.replies_this_month(db, "b1") == 0            # not counted as told


def test_replies_from_last_month_do_not_count(monkeypatch):
    db = _shop()
    old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=40)).isoformat()
    db.tables["orders"] = [{"id": "x", "business_id": "b1", "reply_sent": True,
                            "confirmed_at": old, "status": "noted"}]
    assert orders.replies_this_month(db, "b1") == 0
    assert orders.confirmed_count(db, "b1") == 1


# ── setting up without a partner: practice orders ──────────────────────────
def test_practice_order_teaches_but_never_sends_or_posts(monkeypatch):
    import json
    mobile, db = _phone(monkeypatch, order_desk_tally_write=True)
    sent = _fake_send(monkeypatch)
    told = []

    async def notify(*a, **k):
        told.append(a)

    from app.services import whatsapp
    monkeypatch.setattr(whatsapp, "notify_owner", notify)
    r = mobile.api_order_practice(mobile._MPractice(token="tok", text="20 box sharma wala wire"))
    body = json.loads(mobile.api_orders(token="tok").body)
    (card,) = body["orders"]
    assert card["party"] == orders.PRACTICE and card["owes"] is None
    assert body["confirmed"] == 0 and body["setup_orders"] == 20
    item = next(i for i in orders.load_items(db, "b1") if i["name"] == "FINOLEX 2.5 SQMM")
    out = asyncio.run(mobile.api_order_confirm(mobile._MOrderConfirm(
        token="tok", id=r["id"], lines=[mobile._MOrderEdit(item_id=item["id"], rate=1850)])))
    assert out == {"ok": True, "status": "noted", "reply": None, "practice": True}
    assert sent == [] and told == []                           # nobody hears a thing
    assert orders.claim_confirmed(db, "b1") == []              # never into Tally
    # the owner's fix is remembered: a real customer writing it the same way matches
    real = orders.capture(db, "b1", CUSTOMER, "5 box sharma wala wire")
    assert real["lines"][0]["item_name"] == "FINOLEX 2.5 SQMM"
    assert json.loads(mobile.api_orders(token="tok").body)["confirmed"] == 1


def test_practice_needs_order_desk_and_some_text(monkeypatch):
    from fastapi import HTTPException
    mobile, _ = _phone(monkeypatch)
    with pytest.raises(HTTPException) as e:
        mobile.api_order_practice(mobile._MPractice(token="tok", text="   "))
    assert e.value.status_code == 400
    mobile, _ = _phone(monkeypatch, order_desk_enabled=False)
    with pytest.raises(HTTPException) as e:
        mobile.api_order_practice(mobile._MPractice(token="tok", text="20 box x"))
    assert e.value.status_code == 409


def test_the_screens_are_wired():
    from app.routers.mobile_ui import APP_HTML
    for call in ("api('orders')", "post('order/confirm'", "post('order/reject'",
                 "post('items/upload'", "api('items?q='", "post('order/practice'", "post('order/done'"):
        assert call in APP_HTML, call
    assert "Not an order" in APP_HTML and "Confirm this order" in APP_HTML


# ── trained on the shop's own history ──────────────────────────────────────
def _confirmed(db, text, client=CUSTOMER):
    o = orders.capture(db, "b1", client, text)
    return orders.confirm(db, "b1", o["id"])


def test_an_unclear_item_becomes_what_this_customer_usually_takes():
    db = _shop()
    _confirmed(db, "10 box finolex 1.5 sqmm")
    _confirmed(db, "4 box finolex 1.5 sqmm")
    (ln,) = orders.capture(db, "b1", CUSTOMER, "10 box finolex")["lines"]
    assert (ln["match"], ln["item_name"]) == ("usual", "FINOLEX 1.5 SQMM")
    assert [c["name"] for c in ln["candidates"]] == ["FINOLEX 2.5 SQMM"]   # still one tap away
    # another customer with no history still has to be asked
    other = {**CUSTOMER, "id": "c2", "name": "Gupta Stores"}
    assert orders.capture(db, "b1", other, "10 box finolex")["lines"][0]["match"] == "pick"


def test_usual_never_overrides_a_brand_the_shop_does_not_stock():
    db = _shop()
    _confirmed(db, "10 box finolex 1.5 sqmm")
    (ln,) = orders.capture(db, "b1", CUSTOMER, "10 box polycab finolex")["lines"]
    assert ln["match"] == "pick" and ln["item_name"] is None


def test_a_tie_in_history_is_not_a_usual():
    db = _shop()
    _confirmed(db, "1 box finolex 1.5 sqmm")
    _confirmed(db, "1 box finolex 2.5 sqmm")
    assert orders.capture(db, "b1", CUSTOMER, "10 box finolex")["lines"][0]["match"] == "pick"


def test_a_usual_guess_is_not_learned_for_every_customer():
    db = _shop()
    _confirmed(db, "10 box finolex 1.5 sqmm")
    o = orders.capture(db, "b1", CUSTOMER, "10 box finolex")
    orders.confirm(db, "b1", o["id"])
    assert all("finolex" not in (i.get("aliases") or []) for i in orders.load_items(db, "b1"))


@pytest.mark.parametrize("text, yes", [
    ("same order bhej do", True), ("Repeat order please", True),
    ("same as last time", True), ("pichla order bhejo bhaiya", True),
    ("same as last time payment kar dunga", False),            # about money
    ("same to you", False), ("last time maal kharab tha", False),
])
def test_same_as_last_time(text, yes):
    assert om.is_repeat(text) is yes
    assert om.looks_like_order(text) is yes


def test_same_as_last_time_copies_the_last_order_at_todays_price():
    db = _shop()
    _confirmed(db, "20 box finolex 2.5 sqmm\n2 pc ks 1245")
    for it in db.tables["stock_items"]:
        if it["name"] == "FINOLEX 2.5 SQMM":
            it["rate"] = 1900
    o = orders.capture(db, "b1", CUSTOMER, "same order bhej do")
    assert [(ln["item_name"], ln["qty"], ln["rate"], ln["match"]) for ln in o["lines"]] == [
        ("FINOLEX 2.5 SQMM", 20, 1900.0, "repeat"), ("KS-1245 KUNDAN SET", 2, 950.0, "repeat")]
    assert o["status"] == "drafted"                            # the owner still confirms


def test_same_as_last_time_with_no_history_waits_for_the_owner():
    o = orders.capture(_shop(), "b1", CUSTOMER, "same order bhej do")
    assert [ln["match"] for ln in o["lines"]] == ["none"]


@pytest.mark.parametrize("chat", [
    "21/11/26, 10:32 am - Sharma Ji: 20 box finolex 2.5 sqmm\n10 box havells 1.5\n"
    "21/11/26, 10:40 am - Rishab: ok\n21/11/26, 11:02 am - Sharma Ji: payment kal",
    "[21/11/26, 10:32:05 AM] Sharma Ji: 20 box finolex 2.5 sqmm\n10 box havells 1.5\n"
    "[21/11/26, 10:40:00 AM] Rishab: ok\n[21/11/26, 11:02:00 AM] Sharma Ji: payment kal",
    "[10:32 am, 21/11/2026] Sharma Ji: 20 box finolex 2.5 sqmm\n10 box havells 1.5\n"
    "[10:40 am, 21/11/2026] Rishab: ok\n[11:02 am, 21/11/2026] Sharma Ji: payment kal",
    "21/11/2026, 10:32 am - Sharma Ji: 20 box finolex 2.5 sqmm\n10 box havells 1.5\n"
    "21/11/2026, 10:40 am - Rishab: ok\n21/11/2026, 11:02 am - Sharma Ji: payment kal",
])
def test_reads_a_whatsapp_chat_in_every_format(chat):
    msgs = om.split_chat(chat)
    assert [m["sender"] for m in msgs] == ["Sharma Ji", "Rishab", "Sharma Ji"]
    assert msgs[0]["text"] == "20 box finolex 2.5 sqmm\n10 box havells 1.5"


def test_one_typed_order_is_not_a_chat():
    assert om.split_chat("20 box finolex 2.5 sqmm\n10 box havells 1.5") is None


def test_teaching_from_a_chat_makes_one_practice_order_per_order_message(monkeypatch):
    import json
    mobile, db = _phone(monkeypatch)
    chat = ("Messages and calls are end-to-end encrypted.\n"
            + "".join(f"2{d}/10/26, 10:0{d} am - Sharma Ji: {d} box finolex 2.5 sqmm\n"
                      f"2{d}/10/26, 11:0{d} am - Rishab: ok noted\n" for d in range(1, 5))
            + "28/10/26, 9:00 am - Sharma Ji: neft done 20 box ka payment")
    r = mobile.api_order_practice(mobile._MPractice(token="tok", text=chat))
    assert r["count"] == 4
    cards = json.loads(mobile.api_orders(token="tok").body)["orders"]
    assert {c["party"] for c in cards} == {orders.PRACTICE}
    assert sorted(c["lines"][0]["qty"] for c in cards) == [1, 2, 3, 4]


def test_teaching_takes_only_the_most_recent_orders(monkeypatch):
    mobile, db = _phone(monkeypatch)
    monkeypatch.setattr(orders, "TEACH_MAX", 2)
    chat = "".join(f"1{d}/10/26, 10:00 am - A: {d} box finolex 2.5 sqmm\n" for d in range(1, 6))
    assert mobile.api_order_practice(mobile._MPractice(token="tok", text=chat))["count"] == 2
    assert sorted(o["lines"][0]["qty"] for o in db.tables["orders"]) == [4, 5]


def test_a_chat_with_no_orders_says_so(monkeypatch):
    from fastapi import HTTPException
    mobile, db = _phone(monkeypatch)
    with pytest.raises(HTTPException) as e:
        mobile.api_order_practice(mobile._MPractice(
            token="tok", text="21/11/26, 10:32 am - Sharma Ji: hello\n21/11/26, 10:33 am - Me: hi"))
    assert e.value.status_code == 400 and "No orders" in e.value.detail
    assert not db.tables.get("orders")


# ── sales -> collections: an order nobody billed ───────────────────────────
def _at(monkeypatch, day):
    monkeypatch.setattr(orders, "_now", lambda: dt.datetime(2026, 11, day, 6, tzinfo=dt.timezone.utc))


def test_a_confirmed_order_with_no_bill_shows_until_the_bill_arrives(monkeypatch):
    db = _shop()
    _at(monkeypatch, 10)
    o = _confirmed(db, "20 box finolex 2.5 sqmm")
    _at(monkeypatch, 11)
    assert orders.unbilled(db, "b1") == []                     # a day's grace
    _at(monkeypatch, 13)
    assert [u["id"] for u in orders.unbilled(db, "b1")] == [o["id"]]
    db.tables["bills"] = [
        {"business_id": "b1", "client_id": "c1", "invoice_date": "2026-11-09",
         "is_opening_balance": False},                         # before the order: not its bill
        {"business_id": "b2", "client_id": "c1", "invoice_date": "2026-11-12",
         "is_opening_balance": False}]                         # another shop
    assert len(orders.unbilled(db, "b1")) == 1
    db.tables["bills"].append({"business_id": "b1", "client_id": "c1",
                               "invoice_date": "2026-11-12", "is_opening_balance": False})
    assert orders.unbilled(db, "b1") == []
    assert orders.get(db, "b1", o["id"])["status"] == "billed"
    assert orders.confirmed_count(db, "b1") == 1               # still counts as set up


def test_practice_and_open_orders_are_never_unbilled(monkeypatch):
    db = _shop()
    _at(monkeypatch, 1)
    p = orders.capture(db, "b1", {}, "20 box finolex 2.5 sqmm", practice=True)
    orders.confirm(db, "b1", p["id"])
    orders.capture(db, "b1", CUSTOMER, "20 box finolex 2.5 sqmm")        # not confirmed
    _at(monkeypatch, 20)
    assert orders.unbilled(db, "b1") == []


def test_the_owner_can_clear_an_unbilled_order(monkeypatch):
    import json
    from fastapi import HTTPException
    mobile, db = _phone(monkeypatch)
    _at(monkeypatch, 1)
    a = _confirmed(db, "20 box finolex 2.5 sqmm")
    b = _confirmed(db, "2 pc ks 1245")
    _at(monkeypatch, 10)
    body = json.loads(mobile.api_orders(token="tok").body)
    assert {u["id"] for u in body["unbilled"]} == {a["id"], b["id"]}
    assert body["unbilled"][0]["confirmed"] == "2026-11-01"
    mobile.api_order_done(mobile._MDone(token="tok", id=a["id"], billed=True))
    mobile.api_order_done(mobile._MDone(token="tok", id=b["id"], billed=False))
    assert json.loads(mobile.api_orders(token="tok").body)["unbilled"] == []
    assert [orders.get(db, "b1", x["id"])["status"] for x in (a, b)] == ["billed", "rejected"]
    with pytest.raises(HTTPException) as e:
        mobile.api_order_done(mobile._MDone(token="tok", id=a["id"]))
    assert e.value.status_code == 409


# ── the desktop app and Tally ──────────────────────────────────────────────
@pytest.mark.parametrize("write", [False, True])
def test_tally_claim_hands_out_orders_only_when_writing_is_on(monkeypatch, write):
    from app.routers import tally
    bid = "00000000-0000-0000-0000-000000000001"
    db = DB(businesses=[{**BIZ, "id": bid, "order_desk_tally_write": write}])
    orders.store_items(db, bid, ITEMS, source="tally")
    monkeypatch.setattr(tally, "_verify_token", lambda b, t: db)
    o = orders.capture(db, bid, {**CUSTOMER, "business_id": bid}, "20 box finolex 2.5 sqmm")
    orders.confirm(db, bid, o["id"], tally_write=write)
    r = tally.orders_claim(tally.ClaimPayload(business_id=bid, agent_token="tok"))
    assert r["enabled"] is True
    assert [x["id"] for x in r["orders"]] == ([o["id"]] if write else [])


def test_stock_items_from_the_agent_are_stored(monkeypatch):
    from app.routers import tally
    db = DB(businesses=[BIZ])
    monkeypatch.setattr(tally, "_verify_token", lambda b, t: db)
    bid = "00000000-0000-0000-0000-000000000001"
    r = tally.push_stock_items(tally.StockItemsPayload(
        business_id=bid, agent_token="tok", items=[{"name": "WIRE", "stock": 5, "rate": 10}]))
    assert r == {"stored": 1} and db.tables["stock_items"][0]["business_id"] == bid


def test_sales_order_xml_is_well_formed_and_escaped():
    xml = tx.build_sales_order_import(
        "Rishab & Co", "Sharma Electricals", "20261121",
        [{"item_name": "FINOLEX 2.5 SQMM", "qty": 20, "unit": "box", "rate": 1850},
         {"item_name": "R&D <Clip>", "qty": 1.5, "unit": "", "rate": 10}],
        order_no="ASVA-1")
    root = ET.fromstring(xml)
    v = root.find(".//VOUCHER")
    assert v.get("VCHTYPE") == "Sales Order"
    items = v.findall("ALLINVENTORYENTRIES.LIST")
    assert items[0].findtext("STOCKITEMNAME") == "FINOLEX 2.5 SQMM"
    assert items[0].findtext("RATE") == "1850.00/box" and items[0].findtext("ACTUALQTY") == "20 box"
    assert items[1].findtext("STOCKITEMNAME") == "R&D <Clip>"
    assert v.find("LEDGERENTRIES.LIST").findtext("AMOUNT") == "-37015.00"
    assert root.findtext(".//SVCURRENTCOMPANY") == "Rishab & Co"


@pytest.mark.parametrize("lines", [[], [{"item_name": "X", "qty": 0, "rate": 1}],
                                   [{"item_name": "", "qty": 1, "rate": 1}]])
def test_sales_order_refuses_an_empty_or_broken_order(lines):
    with pytest.raises(ValueError):
        tx.build_sales_order_import("", "P", "20261121", lines)


def test_stock_items_are_read_from_tally_xml():
    xml = ("<ENVELOPE><BODY><DATA><COLLECTION>"
           "<STOCKITEM NAME=\"FINOLEX 2.5 SQMM\"><BASEUNITS>box</BASEUNITS>"
           "<CLOSINGBALANCE> 140 box</CLOSINGBALANCE>"
           "<STANDARDPRICELIST.LIST><RATE>1800.00/box</RATE></STANDARDPRICELIST.LIST>"
           "<STANDARDPRICELIST.LIST><RATE>1850.00/box</RATE></STANDARDPRICELIST.LIST>"
           "</STOCKITEM><STOCKITEM NAME=\"HAVELLS 1.5\"><BASEUNITS>Nos</BASEUNITS>"
           "<CLOSINGBALANCE>-5 Nos</CLOSINGBALANCE></STOCKITEM>"
           "</COLLECTION></DATA></BODY></ENVELOPE>")
    assert tx.parse_stock_items(xml) == [
        {"name": "FINOLEX 2.5 SQMM", "unit": "box", "stock": 140.0, "rate": 1850.0, "group": None},
        {"name": "HAVELLS 1.5", "unit": "Nos", "stock": -5.0, "rate": None, "group": None}]
    assert tx.parse_stock_items("not xml") == []


def test_agent_posts_each_claimed_order_and_reports_failures(monkeypatch):
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "tally_agent"))
    import agent
    calls = []
    good = {"id": "o1", "party_ledger": "Sharma", "date": "20261121", "order_no": "ASVA-1",
            "lines": [{"item_name": "WIRE", "qty": 2, "unit": "box", "rate": 10}]}
    bad = {**good, "id": "o2"}

    class Resp:
        def __init__(self, body, code=200):
            self.body, self.status_code = body, code

        def json(self):
            return self.body

    class Http:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None):
            calls.append((url.rsplit("/", 2)[-2] + "/" + url.rsplit("/", 1)[-1], json))
            if url.endswith("/orders/claim"):
                return Resp({"enabled": True, "orders": [good, bad]})
            return Resp({"recorded": True})

    replies = iter([b"<RESPONSE><CREATED>1</CREATED><LASTVCHID>77</LASTVCHID></RESPONSE>",
                    b"<RESPONSE><CREATED>0</CREATED><LINEERROR>Stock Item WIRE does not exist"
                    b"</LINEERROR></RESPONSE>"])

    async def post_to_tally(host, port, xml, timeout=180.0):
        return next(replies)

    monkeypatch.setattr(agent.httpx, "AsyncClient", Http)
    monkeypatch.setattr(agent, "post_to_tally", post_to_tally)
    cfg = {"backend_url": "https://x", "company_name": "C", "business_id": "b1",
           "agent_token": "tok", "tally_host": "localhost", "tally_port": 9000}
    posted, on = asyncio.run(agent.run_orders_drain(cfg))
    assert (posted, on) == (1, True)
    reports = [j for u, j in calls if u.endswith("orders/report")]
    assert reports[0]["ok"] is True and reports[0]["voucher_id"] == "77"
    assert reports[1]["ok"] is False and "did not accept" in reports[1]["error"]


# -- an order sent as a photo --------------------------------------------------
def _inbound_photo(monkeypatch, *, ocr_text, enabled=True, owes=0):
    from app.services import bot, ocr
    caught = []

    async def capture_and_tell(db, client, t):
        caught.append(t)

    async def extract_order_text(b64, mt):
        return ocr_text

    monkeypatch.setattr(bot, "_clients_by_number", lambda db, n: [dict(CUSTOMER)])
    monkeypatch.setattr(bot, "_client_outstanding", lambda db, b, c: owes)
    monkeypatch.setattr(orders, "enabled", lambda db, b: enabled)
    monkeypatch.setattr(orders, "capture_and_tell", capture_and_tell)
    monkeypatch.setattr(ocr, "is_configured", lambda: True)
    monkeypatch.setattr(ocr, "extract_order_text", extract_order_text)
    out = asyncio.run(bot._handle_shop_inbound(DB(), "919800000001", "", "ZZ", "image/jpeg"))
    return out, caught


def test_an_order_photo_becomes_an_order(monkeypatch):
    out, caught = _inbound_photo(monkeypatch, ocr_text="10 box finolex 2.5 sqmm\n5 havells 1.5")
    assert out == "" and caught == ["10 box finolex 2.5 sqmm\n5 havells 1.5"]   # silent, as text orders are


def test_a_photo_that_is_not_an_order_falls_through(monkeypatch):
    # a payment screenshot / a thank-you note transcribes to no order lines
    assert _inbound_photo(monkeypatch, ocr_text="thank you bhaiya")[1] == []
    assert _inbound_photo(monkeypatch, ocr_text=None)[1] == []


def test_no_photo_orders_when_order_desk_is_off(monkeypatch):
    assert _inbound_photo(monkeypatch, ocr_text="10 box finolex 2.5 sqmm", enabled=False)[1] == []


def test_order_photo_ocr_joins_lines_and_drops_blanks(monkeypatch):
    from app.services import ocr
    monkeypatch.setattr(ocr, "is_configured", lambda: True)

    async def gen(payload, **k):
        return {"ok": 1}

    monkeypatch.setattr(ocr.llm, "generate", gen)
    monkeypatch.setattr(ocr.llm, "text_of",
                        lambda d: '{"lines": ["10 box finolex 2.5", " ", "5 havells 1.5"]}')
    assert asyncio.run(ocr.extract_order_text("b64")) == "10 box finolex 2.5\n5 havells 1.5"
    monkeypatch.setattr(ocr.llm, "text_of", lambda d: '{"lines": []}')
    assert asyncio.run(ocr.extract_order_text("b64")) is None
