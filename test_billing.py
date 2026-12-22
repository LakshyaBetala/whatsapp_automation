"""Billing from the phone (app/services/billing.py, orders.confirm(as_bill=True),
the Sales Invoice writer in tally_agent, the phone endpoints).

The rules that must never break:
  * GST is learned from the shop's own invoices; an item with no learned rate
    blocks the bill until the owner picks one. Nothing fills a rate in;
  * local or IGST comes from the customer's own past bills;
  * every amount matches what Tally computes, to the paisa; the invoice is
    refused if it does not add up to the bill the owner approved;
  * a bill is frozen on the order and written exactly as approved;
  * a desktop app that cannot write bills never gets one (it would write a
    Sales Order and report it posted);
  * phone bills go in as Optional vouchers until the shop says otherwise;
  * the customer is sent nothing from the phone: the bill reaches them from
    Tally like any other.
"""
import asyncio
import datetime as dt
import json
import os
import sys

import pytest

from app.services import billing, orders, ratebook
from test_order_desk import BIZ, CUSTOMER, DB

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "tally_agent"))
import tally_xml as tx          # noqa: E402

OUT_OF_STATE = {"id": "c2", "business_id": "b1", "name": "Bangalore Electricals",
                "whatsapp_number": "919800000002"}
ITEMS = [
    {"name": "FINOLEX 2.5 SQMM", "unit": "box", "stock": 140, "group": "Finolex"},
    {"name": "10 SQ MM ALU LUG", "unit": "NOS", "stock": 900, "group": "Lug"},
    {"name": "NEW SWITCH", "unit": "PCS", "stock": 10, "group": "Switch"},
]
LOCAL_TAX = {"CGST": None, "SGST": None, "Coolie Expenses": 75.0, "ROUNDED OFF +/-": None}


def _d(ago):
    return (dt.date.today() - dt.timedelta(days=ago)).isoformat()


def _invoice(db, bill_id, client, lines, *, igst=False, rate=18.0, coolie=75.0, ago=10, cess=0):
    """A past Tally invoice as the sync stores it: its lines, each
    (item, qty, list rate, discount), and the bill's own charges."""
    rows = [{"item": n, "qty": q, "billed_qty": q, "rate": r, "discount": d,
             "amount": float(ratebook.line_amount(q, r, d))} for n, q, r, d in lines]
    ratebook.store_lines(db, "b1", bill_id, client, _d(ago), rows)
    taxable = sum(r["amount"] for r in rows)
    if igst:
        ch = {"IGST": round(taxable * rate / 100, 2)}
    else:
        half = round(taxable * rate / 200, 2)
        ch = {"CGST": half, "SGST": half}
    if coolie:
        ch["Coolie Expenses"] = coolie
    if cess:
        ch["Cess"] = cess
    ch["ROUNDED OFF +/-"] = 0.3
    db.tables.setdefault("bills", []).append(
        {"id": bill_id, "business_id": "b1", "client_id": client, "invoice_date": _d(ago),
         "is_opening_balance": False, "charges": ch})


def _shop(tally_write=True):
    db = DB(businesses=[{**BIZ, "order_desk_tally_write": tally_write}],
            clients=[dict(CUSTOMER), dict(OUT_OF_STATE)])
    orders.store_items(db, "b1", ITEMS, source="tally")
    # Three past local bills at 18% and one IGST bill to the Bangalore party.
    _invoice(db, "i1", "c1", [("FINOLEX 2.5 SQMM", 10, 1850.0, None),
                              ("10 SQ MM ALU LUG", 50, 3.9, 25.0)])
    _invoice(db, "i2", "c1", [("FINOLEX 2.5 SQMM", 1, 1850.0, None)], ago=20)
    _invoice(db, "i3", "c3", [("10 SQ MM ALU LUG", 100, 3.9, 25.0)], coolie=0, ago=5)
    _invoice(db, "i4", "c2", [("FINOLEX 2.5 SQMM", 2, 1850.0, None)], igst=True, coolie=0, ago=8)
    return db


# ── learning GST from the shop's own invoices ──────────────────────────────
def test_the_test_shop_s_real_invoice_lands_on_18_percent():
    # Lines 26,102.13, CGST 2,349.20 and SGST 2,349.20 (read live 2026-11-28).
    from decimal import Decimal
    assert billing.slab(Decimal("26102.13"), Decimal("4698.40"), 18) == 18.0


@pytest.mark.parametrize("taxable, tax, want", [
    ("1000", "30", 3.0), ("1000", "50", 5.0), ("1000", "0", 0.0), ("1000", "400", 40.0),
    ("1000", "115", None),         # mixed rates on one invoice: no slab fits
    ("0", "0", None),
])
def test_slab(taxable, tax, want):
    from decimal import Decimal
    assert billing.slab(Decimal(taxable), Decimal(tax), 2) == want


def test_learns_each_item_s_rate_the_ledgers_and_who_is_out_of_state():
    k = billing.learn(_shop(), "b1")
    assert k["rates"] == {"FINOLEX 2.5 SQMM": 18.0, "10 SQ MM ALU LUG": 18.0}
    assert k["ledgers"] == {"cgst": "CGST", "sgst": "SGST", "igst": "IGST", "round": "ROUNDED OFF +/-"}
    assert "c2" in k["igst_clients"] and "c1" in k["local_clients"]
    assert k["usual_rate"] == 18.0


def test_an_item_split_evenly_between_two_rates_is_not_guessed():
    db = DB(businesses=[dict(BIZ)])
    _invoice(db, "a", "c1", [("TAPE", 1, 100.0, None)], rate=12.0)
    _invoice(db, "b", "c1", [("TAPE", 1, 100.0, None)], rate=18.0)
    assert "TAPE" not in billing.learn(db, "b1")["rates"]


def test_a_bill_with_cess_teaches_no_rate():
    db = DB(businesses=[dict(BIZ)])
    _invoice(db, "a", "c1", [("CIGARETTE", 1, 100.0, None)], rate=28.0, cess=36.0)
    assert billing.learn(db, "b1")["rates"] == {}


def test_learning_is_read_once_and_cached():
    db = _shop()
    reads, real = [], db.table
    db.table = lambda n: (reads.append(n), real(n))[1]
    for _ in range(3):
        billing.learn(db, "b1")
    assert reads.count("bills") == 1


def test_an_unreadable_history_teaches_nothing_and_blocks_nothing_else():
    class Broken(DB):
        def table(self, name):
            raise RuntimeError("down")
    k = billing.learn(Broken(), "b1")
    assert k["rates"] == {} and k["ledgers"] == {}


# ── the bill ───────────────────────────────────────────────────────────────
def _line(item, qty, list_rate, disc=None, unit="box"):
    return {"item_name": item, "qty": qty, "list_rate": list_rate, "discount": disc,
            "rate": ratebook.net(list_rate, disc), "item_unit": unit}


def test_a_local_bill_has_cgst_sgst_coolie_and_rounding():
    b = billing.plan(_shop(), "b1", "c1", [_line("FINOLEX 2.5 SQMM", 20, 1850.0)])
    assert b["ok"] and b["mode"] == "local"
    assert b["taxable"] == 37000.0
    assert b["taxes"] == [{"ledger": "CGST", "amount": 3330.0}, {"ledger": "SGST", "amount": 3330.0}]
    assert b["charges"] == [{"ledger": "Coolie Expenses", "amount": 75.0}]
    assert b["round"] is None and b["total"] == 43735.0


def test_line_amounts_match_tally_to_the_paisa():
    # 50 x 3.90 less 25% is 146.25 in Tally; 50 x the rounded 2.93 would be 146.50.
    b = billing.plan(_shop(), "b1", "c1", [_line("10 SQ MM ALU LUG", 50, 3.9, 25.0, "NOS")])
    assert b["lines"][0]["amount"] == 146.25 and b["taxable"] == 146.25


def test_tax_is_rounded_per_line_like_tally():
    db = _shop()
    lines = [_line("10 SQ MM ALU LUG", 1, 0.05, None, "NOS"), _line("10 SQ MM ALU LUG", 1, 0.05, None, "NOS")]
    b = billing.plan(db, "b1", "c1", lines, charges={})
    # 0.05 x 9% = 0.0045 -> 0.00 per line; 9% of the 0.10 total would be 0.01.
    assert b["taxes"] == []


def test_the_total_is_rounded_to_the_rupee_through_the_shop_s_round_off_ledger():
    b = billing.plan(_shop(), "b1", "c1", [_line("10 SQ MM ALU LUG", 50, 3.9, 25.0, "NOS")], charges={})
    # 146.25 + 13.16 + 13.16 = 172.57 -> 173
    assert b["round"] == {"ledger": "ROUNDED OFF +/-", "amount": 0.43} and b["total"] == 173.0


def test_an_out_of_state_customer_gets_igst():
    b = billing.plan(_shop(), "b1", "c2", [_line("FINOLEX 2.5 SQMM", 2, 1850.0)], charges={})
    assert b["mode"] == "igst" and b["taxes"] == [{"ledger": "IGST", "amount": 666.0}]


def test_a_new_customer_is_billed_local():
    b = billing.plan(_shop(), "b1", "c-new", [_line("FINOLEX 2.5 SQMM", 1, 1850.0)])
    assert b["mode"] == "local"


def test_an_item_with_no_learned_gst_rate_blocks_the_bill():
    b = billing.plan(_shop(), "b1", "c1", [_line("NEW SWITCH", 2, 100.0, unit="PCS")])
    assert not b["ok"] and b["unknown"] == ["NEW SWITCH"] and "NEW SWITCH" in b["problem"]
    assert b["taxes"] == [] and b["taxable"] == 200.0     # the items still show, only GST waits


def test_the_owner_picking_the_rate_unblocks_it():
    b = billing.plan(_shop(), "b1", "c1", [_line("NEW SWITCH", 2, 100.0, unit="PCS")],
                     charges={}, rates={"NEW SWITCH": 18})
    assert b["ok"] and b["taxes"][0]["amount"] == 18.0


def test_igst_with_no_igst_ledger_on_record_is_refused():
    db = DB(businesses=[dict(BIZ)])
    _invoice(db, "a", "c1", [("FINOLEX 2.5 SQMM", 1, 100.0, None)])
    k = billing.learn(db, "b1")
    k["igst_clients"].add("c9")
    b = billing.plan(db, "b1", "c9", [_line("FINOLEX 2.5 SQMM", 1, 100.0)], charges={})
    assert not b["ok"] and "IGST" in b["problem"]


def test_coolie_is_suggested_only_when_it_is_usual_and_the_owner_can_drop_it():
    db = _shop()
    assert billing.plan(db, "b1", "c1", [_line("FINOLEX 2.5 SQMM", 1, 1850.0)])["charges"]
    assert billing.plan(db, "b1", "c1", [_line("FINOLEX 2.5 SQMM", 1, 1850.0)],
                        charges={"Coolie Expenses": 0})["charges"] == []
    b = billing.plan(db, "b1", "c1", [_line("FINOLEX 2.5 SQMM", 1, 1850.0)],
                     charges={"Coolie Expenses": 120})
    assert b["charges"] == [{"ledger": "Coolie Expenses", "amount": 120.0}]


def test_a_line_with_no_price_blocks_the_bill():
    b = billing.plan(_shop(), "b1", "c1", [{"item_name": "FINOLEX 2.5 SQMM", "qty": 2}])
    assert not b["ok"] and "rate" in b["problem"]


# ── the order becomes a bill ───────────────────────────────────────────────
def _order(db, text="20 box finolex 2.5 sqmm", client=CUSTOMER):
    return orders.capture(db, "b1", dict(client), text)


def test_making_a_bill_freezes_it_on_the_order():
    db = _shop()
    o = orders.confirm(db, "b1", _order(db)["id"], tally_write=True, as_bill=True)
    assert (o["status"], o["voucher_kind"]) == ("confirmed", "invoice")
    assert o["bill"]["total"] == 43735.0 and o["total"] == 43735.0


def test_a_bill_needs_the_shop_computer_writing_to_tally():
    db = _shop(tally_write=False)
    with pytest.raises(ValueError, match="shop computer"):
        orders.confirm(db, "b1", _order(db)["id"], tally_write=False, as_bill=True)


def test_a_bill_is_refused_not_downgraded_when_a_gst_rate_is_missing():
    db = _shop()
    oid = _order(db, "2 pcs new switch")["id"]
    with pytest.raises(ValueError, match="GST"):
        orders.confirm(db, "b1", oid, [{"rate": 100}], tally_write=True, as_bill=True)
    assert orders.get(db, "b1", oid)["status"] == "drafted"


def test_the_owner_s_gst_pick_makes_the_bill():
    db = _shop()
    oid = _order(db, "2 pcs new switch")["id"]
    o = orders.confirm(db, "b1", oid, [{"rate": 100, "gst_rate": 18}], tally_write=True,
                       as_bill=True, charges={})
    assert o["bill"]["taxes"][0]["amount"] == 18.0 and o["lines"][0]["gst_rate"] == 18.0


@pytest.mark.parametrize("bad", [7, 100, -1])
def test_a_gst_rate_off_the_slabs_is_refused(bad):
    db = _shop()
    with pytest.raises(ValueError, match="GST"):
        orders.confirm(db, "b1", _order(db, "2 pcs new switch")["id"],
                       [{"rate": 100, "gst_rate": bad}], tally_write=True, as_bill=True)


def test_a_practice_order_never_becomes_a_bill():
    db = _shop()
    o = orders.capture(db, "b1", {}, "20 box finolex 2.5 sqmm", practice=True)
    with pytest.raises(ValueError, match="practice"):
        orders.confirm(db, "b1", o["id"], tally_write=True, as_bill=True)


def test_the_preview_saves_nothing_and_teaches_nothing():
    db = _shop()
    o = _order(db)
    switch = next(i["id"] for i in db.tables["stock_items"] if i["name"] == "NEW SWITCH")
    b = orders.preview_bill(db, "b1", o["id"], [{"item_id": switch, "rate": 50, "gst_rate": 18}])
    assert b["ok"] and b["lines"][0]["item_name"] == "NEW SWITCH"
    assert orders.get(db, "b1", o["id"])["status"] == "drafted"
    assert all(not i.get("aliases") for i in db.tables["stock_items"] if i["name"] == "NEW SWITCH")


def test_a_server_without_migration_070_says_so():
    db = _shop()
    oid = _order(db)["id"]
    real = db.table

    class NoColumns:
        def __init__(self, q):
            self.q = q

        def update(self, patch):
            if "voucher_kind" in patch:
                raise RuntimeError("column orders.voucher_kind does not exist")
            return self.q.update(patch)

        def __getattr__(self, a):
            return getattr(self.q, a)
    db.table = lambda n: NoColumns(real(n)) if n == "orders" else real(n)
    with pytest.raises(ValueError, match="not set up"):
        orders.confirm(db, "b1", oid, tally_write=True, as_bill=True)


# ── handing it to the desktop app ─────────────────────────────────────────
def _queued():
    db = _shop()
    bill = orders.confirm(db, "b1", _order(db)["id"], tally_write=True, as_bill=True)
    order = orders.confirm(db, "b1", _order(db, "10 box finolex 2.5 sqmm")["id"], tally_write=True)
    return db, bill, order


def test_an_old_desktop_app_is_never_handed_a_bill():
    db, bill, order = _queued()
    got = orders.claim_confirmed(db, "b1")
    assert [o["id"] for o in got] == [order["id"]]
    assert orders.get(db, "b1", bill["id"])["status"] == "confirmed"      # still waiting


def test_a_desktop_app_that_can_bill_gets_both():
    db, bill, order = _queued()
    got = {o["id"] for o in orders.claim_confirmed(db, "b1", can_bill=True)}
    assert got == {bill["id"], order["id"]}


def test_the_agent_gets_the_kind_and_the_frozen_bill():
    db, bill, order = _queued()
    out = orders.for_agent(orders.get(db, "b1", bill["id"]))
    assert out["kind"] == "invoice" and out["bill"]["total"] == 43735.0
    plain = orders.for_agent(orders.get(db, "b1", order["id"]))
    assert plain["kind"] == "order" and plain["bill"] is None


# ── the Sales Invoice Tally receives ───────────────────────────────────────
def _invoice_xml(optional=True, bill=None, lines=None):
    db, b, _ = _queued()
    a = orders.for_agent(orders.get(db, "b1", b["id"]))
    return tx.build_sales_invoice_import("RISHAB TRADING COMPANY", a["party_ledger"], a["date"],
                                         lines or a["lines"], bill or a["bill"],
                                         sales_ledger="GST SALES LOCAL", optional=optional), a


def test_the_invoice_carries_items_taxes_coolie_and_balances():
    xml, a = _invoice_xml()
    assert '<VOUCHER VCHTYPE="Sales"' in xml and "<ISOPTIONAL>Yes</ISOPTIONAL>" in xml
    assert "<AMOUNT>-43735.00</AMOUNT>" in xml                  # the party, debited the total
    for ledger, amt in [("CGST", "3330.00"), ("SGST", "3330.00"), ("Coolie Expenses", "75.00")]:
        assert (f"<LEDGERNAME>{ledger}</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>"
                f"<AMOUNT>{amt}</AMOUNT>") in xml
    assert "<RATE>1850.00/box</RATE><AMOUNT>37000.00</AMOUNT>" in xml
    assert "<ORDERDUEDATE" not in xml                           # an invoice line, not an order line


def test_a_regular_invoice_when_the_shop_turns_optional_off():
    xml, _ = _invoice_xml(optional=False)
    assert "<ISOPTIONAL>No</ISOPTIONAL>" in xml


def test_rounding_down_is_written_as_a_debit():
    assert tx._ledger_entry("ROUNDED OFF +/-", -0.3) == (
        "<LEDGERENTRIES.LIST><LEDGERNAME>ROUNDED OFF +/-</LEDGERNAME>"
        "<ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE><AMOUNT>-0.30</AMOUNT></LEDGERENTRIES.LIST>")


def test_an_invoice_that_does_not_add_up_to_the_approved_bill_is_never_written():
    _, a = _invoice_xml()
    with pytest.raises(ValueError, match="approved total"):
        tx.build_sales_invoice_import("C", "P", "20261201", a["lines"], {**a["bill"], "total": 43736.0})
    with pytest.raises(ValueError, match="approved bill"):
        tx.build_sales_invoice_import("C", "P", "20261201",
                                      [{**a["lines"][0], "qty": 21}], a["bill"])


def test_the_agent_writes_a_sales_invoice_for_a_bill_and_says_it_can(monkeypatch):
    import agent
    db, b, _ = _queued()
    job = {**orders.for_agent(orders.get(db, "b1", b["id"])), "party_ledger": "Sharma"}
    calls, sent = [], []

    class Resp:
        def __init__(self, body):
            self.body, self.status_code = body, 200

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
            calls.append((url.rsplit("/", 1)[-1], json))
            return Resp({"enabled": True, "orders": [job]} if url.endswith("/orders/claim")
                        else {"recorded": True})

    async def post_to_tally(host, port, xml, timeout=180.0):
        sent.append(xml)
        return b"<RESPONSE><CREATED>1</CREATED><LASTVCHID>91</LASTVCHID></RESPONSE>"

    monkeypatch.setattr(agent.httpx, "AsyncClient", Http)
    monkeypatch.setattr(agent, "post_to_tally", post_to_tally)
    cfg = {"backend_url": "https://x", "company_name": "C", "business_id": "b1",
           "agent_token": "tok", "tally_host": "localhost", "tally_port": 9000,
           "sales_ledger": "GST SALES LOCAL"}
    assert asyncio.run(agent.run_orders_drain(cfg)) == (1, True)
    assert calls[0][1]["can_bill"] is True
    assert '<VOUCHER VCHTYPE="Sales"' in sent[0] and "<ISOPTIONAL>Yes</ISOPTIONAL>" in sent[0]
    assert next(j for u, j in calls if u == "report")["voucher_id"] == "91"


# ── the phone ──────────────────────────────────────────────────────────────
def _phone(monkeypatch, db):
    from app.routers import mobile
    monkeypatch.setattr(mobile, "require_db", lambda: db)
    return mobile


def test_the_phone_previews_a_bill(monkeypatch):
    db = _shop()
    m = _phone(monkeypatch, db)
    b = m.api_bill_preview(m._MOrderConfirm(token="tok", id=_order(db)["id"]))
    assert b["ok"] and b["total"] == 43735.0


def test_a_phone_bill_sends_the_customer_nothing(monkeypatch):
    db = _shop()
    m = _phone(monkeypatch, db)
    sent = []

    async def never(*a, **k):
        sent.append(a)
    monkeypatch.setattr(m, "_send_order_reply", never)
    r = asyncio.run(m.api_order_confirm(m._MOrderConfirm(token="tok", id=_order(db)["id"],
                                                         as_bill=True)))
    assert r["status"] == "confirmed" and r["bill"]["total"] == 43735.0 and sent == []


def test_new_bill_reads_and_prices_typed_items_for_the_customer(monkeypatch):
    db = _shop()
    m = _phone(monkeypatch, db)
    r = m.api_quickbill(m._MQuickBill(token="tok", party="c1", text="50 nos 10 sq mm alu lug"))
    o = orders.get(db, "b1", r["id"])
    assert o["client_id"] == "c1" and o["lines"][0]["rate"] == 2.93 and o["lines"][0]["discount"] == 25.0


def test_new_bill_never_reaches_another_shop_s_customer(monkeypatch):
    db = _shop()
    db.tables["clients"].append({"id": "cX", "business_id": "other", "name": "Not yours"})
    m = _phone(monkeypatch, db)
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        m.api_quickbill(m._MQuickBill(token="tok", party="cX", text="2 box finolex 2.5"))
    assert e.value.status_code == 404


def test_new_bill_needs_some_items(monkeypatch):
    db = _shop()
    m = _phone(monkeypatch, db)
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        m.api_quickbill(m._MQuickBill(token="tok", party="c1", text="   "))
    assert e.value.status_code == 400


def test_the_order_card_amount_matches_tally(monkeypatch):
    db = _shop()
    _order(db, "50 nos 10 sq mm alu lug")
    m = _phone(monkeypatch, db)
    card = json.loads(m.api_orders(token="tok").body)["orders"][0]
    assert card["lines"][0]["amount"] == "146" and card["total"] == "146"
