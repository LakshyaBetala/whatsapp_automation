"""The Rate Book (app/services/ratebook.py + tally_agent item-line parsing).

How the test shop prices, measured on 201 invoice lines (2026-11-28):
  amount = billed qty x list rate x (1 - discount%)    201 of 201 exact
  list rate: the same for every customer; it moves over time
  discount:  the customer's own term, agreed per brand (Tally stock group)

The rules that must never break:
  * a price is never invented: no invoice and no price list = no price;
  * the list rate is the newest one billed, never an average of old and new;
  * a customer's discount is theirs: this item first, else the same brand;
  * a new customer is quoted the list rate, never another customer's discount;
  * a 99% "discount" (a replacement) is never offered as a trade term;
  * the financial-year replay never duplicates or double-counts a line;
  * no AI anywhere in pricing.

The XML and the rate/qty strings are the real shapes read live from RISHAB
TRADING COMPANY, misspellings and mixed units included.
"""
import datetime as dt
import xml.etree.ElementTree as ET

import pytest

from app.services import ratebook
from test_order_desk import DB

import sys
sys.path.insert(0, "tally_agent")
import tally_xml as tx          # noqa: E402


def _d(days_ago: int = 1) -> str:
    return (dt.date.today() - dt.timedelta(days=days_ago)).isoformat()


# ── reading Tally's own strings ─────────────────────────────────────────────
@pytest.mark.parametrize("raw, qty, unit", [
    ("16 ptks", 16.0, "ptks"),
    (" 16 ptks", 16.0, "ptks"),        # Tally pads quantities with a space
    ("10 PCS", 10.0, "PCS"),
    ("150 NOS", 150.0, "NOS"),
    ("1 roll", 1.0, "roll"),
    ("2.5 kg", 2.5, "kg"),
    ("1,200 NOS", 1200.0, "NOS"),      # Tally writes Indian commas
    ("-5 PCS", -5.0, "PCS"),           # a sales return
    ("12", 12.0, None),                # no unit at all
    ("", None, None),
    ("PCS", None, None),               # no number: unusable
])
def test_reads_a_tally_quantity(raw, qty, unit):
    assert tx.parse_qty(raw) == (qty, unit)


@pytest.mark.parametrize("raw, rate", [
    ("351.00/ptks", 351.0),
    ("16.65/NOS", 16.65),
    ("1,550.00/PCS", 1550.0),
    ("260.00", 260.0),
    ("", None),
    ("/PCS", None),
])
def test_reads_a_tally_rate(raw, rate):
    assert tx.parse_rate(raw) == rate


# ── item lines and charges off a real voucher ─────────────────────────────
# Line 1 is the real tie-closure line: 16 shipped, 15 billed (one free), 50% off.
#   15 x 351 x 0.5 = 2,632.50  (16 x 351 x 0.5 would be 2,808)
# It is batch-tracked, so its quantity repeats inside BATCHALLOCATIONS.LIST;
# walking the subtree would count the line twice.
VOUCHER_XML = """<ENVELOPE><VOUCHER>
  <DATE>20261103</DATE>
  <VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>
  <VOUCHERNUMBER>2627RTC0232</VOUCHERNUMBER>
  <PARTYLEDGERNAME>SUPER ELECTRICALS  L.ENDATHUR</PARTYLEDGERNAME>
  <LEDGERENTRIES.LIST><LEDGERNAME>SUPER ELECTRICALS  L.ENDATHUR</LEDGERNAME>
    <AMOUNT>-7305.00</AMOUNT></LEDGERENTRIES.LIST>
  <LEDGERENTRIES.LIST><LEDGERNAME>CGST</LEDGERNAME><AMOUNT>551.93</AMOUNT></LEDGERENTRIES.LIST>
  <LEDGERENTRIES.LIST><LEDGERNAME>SGST</LEDGERNAME><AMOUNT>551.93</AMOUNT></LEDGERENTRIES.LIST>
  <LEDGERENTRIES.LIST><LEDGERNAME>Coolie Expenses</LEDGERNAME><AMOUNT>69.00</AMOUNT></LEDGERENTRIES.LIST>
  <LEDGERENTRIES.LIST><LEDGERNAME>ROUNDED OFF +/-</LEDGERNAME><AMOUNT>-0.36</AMOUNT></LEDGERENTRIES.LIST>
  <ALLINVENTORYENTRIES.LIST>
    <STOCKITEMNAME>400 mm Tie Closure [4.8]</STOCKITEMNAME>
    <RATE>351.00/ptks</RATE><DISCOUNT>50</DISCOUNT><AMOUNT>2632.50</AMOUNT>
    <ACTUALQTY> 16 ptks</ACTUALQTY><BILLEDQTY> 15 ptks</BILLEDQTY>
    <BATCHALLOCATIONS.LIST>
      <STOCKITEMNAME>400 mm Tie Closure [4.8]</STOCKITEMNAME>
      <ACTUALQTY> 16 ptks</ACTUALQTY><BILLEDQTY> 15 ptks</BILLEDQTY><AMOUNT>2632.50</AMOUNT>
    </BATCHALLOCATIONS.LIST>
  </ALLINVENTORYENTRIES.LIST>
  <ALLINVENTORYENTRIES.LIST>
    <STOCKITEMNAME>Mx  No Votl Coil 10 HP</STOCKITEMNAME>
    <RATE>350.00/NOS</RATE><DISCOUNT>0</DISCOUNT><AMOUNT>3500.00</AMOUNT>
    <ACTUALQTY>10 NOS</ACTUALQTY><BILLEDQTY>10 NOS</BILLEDQTY>
  </ALLINVENTORYENTRIES.LIST>
  <ALLINVENTORYENTRIES.LIST>
    <STOCKITEMNAME></STOCKITEMNAME><ACTUALQTY>1 PCS</ACTUALQTY>
  </ALLINVENTORYENTRIES.LIST>
</VOUCHER></ENVELOPE>"""


def _voucher():
    return next(ET.fromstring(VOUCHER_XML).iter("VOUCHER"))


def test_reads_list_rate_discount_and_both_quantities():
    tie, coil = tx.voucher_lines(_voucher())
    assert (tie["item"], tie["qty"], tie["billed_qty"], tie["unit"], tie["rate"], tie["discount"]) == (
        "400 mm Tie Closure [4.8]", 16.0, 15.0, "ptks", 351.0, 50.0)
    assert coil["discount"] is None and coil["billed_qty"] == coil["qty"] == 10.0


def test_the_amount_is_billed_qty_times_rate_less_discount():
    for ln in tx.voucher_lines(_voucher()):
        expect = ln["billed_qty"] * ln["rate"] * (1 - (ln["discount"] or 0) / 100)
        assert abs(expect - ln["amount"]) < 0.01


def test_a_batch_tracked_line_is_counted_once():
    assert sum(1 for l in tx.voucher_lines(_voucher()) if l["item"].startswith("400 mm")) == 1


def test_a_nameless_line_is_dropped():
    assert all(l["item"] for l in tx.voucher_lines(_voucher()))


def test_reads_the_invoice_charges_with_the_right_sign():
    ch = tx.voucher_charges(_voucher(), "SUPER ELECTRICALS  L.ENDATHUR")
    assert ch == {"CGST": 551.93, "SGST": 551.93, "Coolie Expenses": 69.0, "ROUNDED OFF +/-": -0.36}


def test_lines_plus_charges_equal_the_invoice_total():
    (s,) = tx.parse_vouchers(VOUCHER_XML)["sales"]
    assert abs(sum(l["amount"] for l in s["lines"]) + sum(s["charges"].values()) - s["amount"]) < 0.01


def test_a_ledger_only_sale_has_no_lines():
    v = next(ET.fromstring("<E><VOUCHER/></E>").iter("VOUCHER"))
    assert tx.voucher_lines(v) == []


def test_stock_items_carry_their_group():
    xml = """<E><STOCKITEM NAME="400 mm Tie Closure [4.8]"><PARENT>Tie Closure</PARENT>
             <BASEUNITS>ptks</BASEUNITS><CLOSINGBALANCE> 40 ptks</CLOSINGBALANCE></STOCKITEM></E>"""
    (it,) = tx.parse_stock_items(xml)
    assert (it["name"], it["group"], it["unit"]) == ("400 mm Tie Closure [4.8]", "Tie Closure", "ptks")


# ── storing ────────────────────────────────────────────────────────────────
def _db():
    return DB(businesses=[{"id": "b1"}], clients=[{"id": "c1", "business_id": "b1"}])


TIE = {"item": "400 mm Tie Closure [4.8]", "qty": 16, "billed_qty": 15, "unit": "ptks",
       "rate": 351.0, "discount": 50.0, "amount": 2632.5}


def test_stores_the_lines_of_a_bill():
    db = _db()
    assert ratebook.store_lines(db, "b1", "bill1", "c1", _d(), [TIE]) == 1
    (row,) = db.tables["bill_lines"]
    assert (row["qty"], row["billed_qty"], row["rate"], row["discount_pct"]) == (16, 15, 351.0, 50.0)


def test_the_year_replay_does_not_duplicate_a_line():
    db = _db()
    for _ in range(3):
        ratebook.store_lines(db, "b1", "bill1", "c1", _d(), [TIE])
    assert len(db.tables["bill_lines"]) == 1


def test_an_item_twice_on_one_invoice_is_merged_not_dropped():
    db = _db()
    ratebook.store_lines(db, "b1", "bill1", "c1", _d(),
                         [TIE, {**TIE, "qty": 4, "billed_qty": 4, "amount": 702.0}])
    (row,) = db.tables["bill_lines"]
    assert (row["qty"], row["billed_qty"], row["amount"]) == (20, 19, 3334.5)


def test_a_line_with_no_rate_is_still_kept():
    db = _db()
    ratebook.store_lines(db, "b1", "b", "c1", _d(), [{"item": "Auto Stater", "qty": 15}])
    assert db.tables["bill_lines"][0]["rate"] is None


def test_nameless_lines_are_not_stored():
    assert ratebook.store_lines(_db(), "b1", "b", "c1", _d(), [{"item": "  "}]) == 0


def test_a_write_failure_never_breaks_a_sync():
    class Broken(DB):
        def table(self, name):
            raise RuntimeError("no such table: bill_lines")
    assert ratebook.store_lines(Broken(), "b1", "b", "c1", _d(), [TIE]) == 0


def test_charges_are_kept_on_the_bill_and_rewritten_only_on_change():
    db = _db()
    db.tables["bills"] = [{"id": "bill1", "business_id": "b1"}]
    bill = dict(db.tables["bills"][0])
    assert ratebook.store_charges(db, "b1", bill, {"Coolie Expenses": 69.0}) is True
    assert db.tables["bills"][0]["charges"] == {"Coolie Expenses": 69.0}
    assert ratebook.store_charges(db, "b1", bill, {"Coolie Expenses": 69.0}) is False


# ── quoting ────────────────────────────────────────────────────────────────
GROUPS = {"400 mm Tie Closure [4.8]": "Tie Closure", "368 mm Tie Closure [ 4.8]": "Tie Closure",
          "10 SQ MM ALU LUG": "Lug"}


def _book(rows):
    """rows: (bill, client, item, list rate, discount, days ago)."""
    db = _db()
    for bill, client, item, rate, disc, ago in rows:
        ratebook.store_lines(db, "b1", bill, client, _d(ago),
                             [{"item": item, "qty": 1, "rate": rate, "discount": disc}])
    return db


def _q(db, client, item):
    return ratebook.price_line(db, "b1", client, item, GROUPS)


def test_net_is_list_less_discount_to_the_paisa():
    assert ratebook.net(351, 50) == 175.5
    assert ratebook.net(990, 31) == 683.1
    assert ratebook.net(3.90, 25) == 2.93          # 2.925 rounds half up, as Tally does
    assert ratebook.net(350, None) == 350.0 and ratebook.net(None, 10) is None


def test_their_discount_on_this_very_item_is_applied():
    db = _book([("b1", "c1", "400 mm Tie Closure [4.8]", 351.0, 50.0, 10)])
    q = _q(db, "c1", "400 mm Tie Closure [4.8]")
    assert (q["list_rate"], q["discount"], q["discount_source"], q["rate"]) == (351.0, 50.0, "item", 175.5)


def test_their_brand_discount_covers_an_item_they_never_bought():
    # They get 50% on Tie Closure; the 368 mm size is new to them but the same brand.
    db = _book([("b1", "c1", "400 mm Tie Closure [4.8]", 351.0, 50.0, 10),
                ("b2", "c2", "368 mm Tie Closure [ 4.8]", 331.5, 57.0, 5)])
    q = _q(db, "c1", "368 mm Tie Closure [ 4.8]")
    assert (q["list_rate"], q["discount"], q["discount_source"], q["rate"]) == (331.5, 50.0, "brand", 165.75)


def test_a_new_customer_is_quoted_the_list_rate_not_someone_else_s_discount():
    db = _book([("b1", "c2", "400 mm Tie Closure [4.8]", 351.0, 50.0, 10),
                ("b2", "c3", "400 mm Tie Closure [4.8]", 351.0, 57.0, 5)])
    q = _q(db, "c-new", "400 mm Tie Closure [4.8]")
    assert (q["rate"], q["discount"], q["source"]) == (351.0, None, "shop")
    assert q["others_discount"] == 53.5            # shown to the owner, never applied


def test_no_discount_on_record_for_them_is_a_known_zero():
    db = _book([("b1", "c1", "400 mm Tie Closure [4.8]", 351.0, None, 10)])
    q = _q(db, "c1", "400 mm Tie Closure [4.8]")
    assert (q["discount"], q["discount_source"], q["rate"]) == (0.0, "item", 351.0)


def test_their_latest_discount_wins_after_a_renegotiation():
    db = _book([("b1", "c1", "400 mm Tie Closure [4.8]", 351.0, 50.0, 40),
                ("b2", "c1", "400 mm Tie Closure [4.8]", 351.0, 51.0, 5)])
    assert _q(db, "c1", "400 mm Tie Closure [4.8]")["discount"] == 51.0


def test_a_replacement_at_99_percent_is_never_offered_as_their_discount():
    db = _book([("b1", "c1", "400 mm Tie Closure [4.8]", 351.0, 50.0, 40),
                ("b2", "c1", "400 mm Tie Closure [4.8]", 351.0, 99.0, 5)])
    assert _q(db, "c1", "400 mm Tie Closure [4.8]")["discount"] == 50.0


def test_the_list_rate_is_the_newest_one_billed_not_an_average():
    # Measured on the test shop: Rs 2,600 in August, Rs 5,500 in November.
    db = _book([("b1", "c2", "WLC 26", 2600.0, None, 100), ("b2", "c3", "WLC 26", 5500.0, None, 5)])
    q = _q(db, "c1", "WLC 26")
    assert (q["list_rate"], q["list_stale"]) == (5500.0, False)


def test_what_they_paid_before_a_repricing_rides_along():
    db = _book([("b1", "c1", "WLC 26", 2600.0, None, 120), ("b2", "c3", "WLC 26", 5500.0, None, 5)])
    q = _q(db, "c1", "WLC 26")
    assert q["rate"] == 5500.0 and q["their_last"]["rate"] == 2600.0


def test_no_their_last_when_the_rate_has_not_moved():
    db = _book([("b1", "c1", "WLC 26", 5500.0, None, 60), ("b2", "c3", "WLC 26", 5500.0, None, 5)])
    assert _q(db, "c1", "WLC 26")["their_last"] is None


def test_a_list_rate_last_billed_long_ago_is_flagged():
    db = _book([("b1", "c2", "WLC 26", 2600.0, None, ratebook.TYPICAL_DAYS + 20)])
    q = _q(db, "c1", "WLC 26")
    assert (q["list_rate"], q["list_stale"]) == (2600.0, True)


def test_an_item_never_billed_is_never_priced():
    assert _q(_db(), "c1", "Unknown Item") is None


def test_an_item_billed_only_beyond_a_year_is_never_priced():
    db = _book([("b1", "c1", "WLC 26", 2600.0, None, ratebook.RECENT_DAYS + 30)])
    assert _q(db, "c1", "WLC 26") is None


def test_a_free_goods_scheme_is_remembered():
    db = _db()
    ratebook.store_lines(db, "b1", "b1", "c2", _d(5),
                         [{"item": "400 mm Tie Closure [4.8]", "qty": 28, "billed_qty": 25,
                           "rate": 351.0, "discount": 50.0}])
    s = _q(db, "c1", "400 mm Tie Closure [4.8]")["scheme"]
    assert (s["shipped"], s["billed"], s["theirs"]) == (28.0, 25.0, False)


def test_two_reads_for_an_order_however_many_lines():
    db = _book([("b1", "c1", "400 mm Tie Closure [4.8]", 351.0, 50.0, 10)])
    reads, real = [], db.table
    db.table = lambda n: (reads.append(n), real(n))[1]
    ratebook.price_lines(db, "b1", "c1", list(GROUPS) + ["X", "Y", "Z"], GROUPS)
    assert len(reads) == 2


def test_quoting_never_reads_another_shop_s_lines():
    db = _db()
    db.tables["bill_lines"] = [{"business_id": "other", "client_id": "c1", "item_name": "WLC 26",
                                "rate": 1.0, "invoice_date": _d(2), "bill_id": "x"}]
    assert _q(db, "c1", "WLC 26") is None


# ── the party's usual basket and charges ──────────────────────────────────
def test_usual_items_are_ranked_with_their_usual_quantity_and_discount():
    db = _db()
    for i, (q, ago) in enumerate([(50, 30), (40, 20), (60, 10)]):
        ratebook.store_lines(db, "b1", f"b{i}", "c1", _d(ago),
                             [{"item": "10 SQ MM ALU LUG", "qty": q, "billed_qty": q,
                               "rate": 3.9, "discount": 25.0}])
    ratebook.store_lines(db, "b1", "bx", "c1", _d(5), [{"item": "Hose", "qty": 1, "rate": 445.0}])
    lug, hose = ratebook.usual_items(db, "b1", "c1")
    assert (lug["item"], lug["times"], lug["qty"], lug["discount"]) == ("10 SQ MM ALU LUG", 3, 50, 25.0)
    assert hose["times"] == 1


def test_last_bill_lines_are_their_latest_invoice_only():
    db = _db()
    ratebook.store_lines(db, "b1", "old", "c1", _d(30), [{"item": "Hose", "qty": 1, "rate": 445.0}])
    ratebook.store_lines(db, "b1", "new", "c1", _d(2), [TIE])
    (ln,) = ratebook.last_bill_lines(db, "b1", "c1")
    assert (ln["item"], ln["qty"], ln["discount"]) == ("400 mm Tie Closure [4.8]", 15, 50.0)


def test_usual_charges_leave_out_tax_and_rounding():
    db = _db()
    db.tables["bills"] = [{"business_id": "b1", "client_id": "c1", "invoice_date": _d(i + 1),
                           "charges": {"CGST": 500.0, "SGST": 500.0, "ROUNDED OFF +/-": 0.3,
                                       "Coolie Expenses": c}}
                          for i, c in enumerate([69.0, 77.0, 81.0, 0])]
    ch = ratebook.usual_charges(db, "b1", "c1")
    assert list(ch) == ["Coolie Expenses"]
    assert ch["Coolie Expenses"] == {"amount": 77.0, "share": 0.75}


# ── stocked vs sourced to order ────────────────────────────────────────────
def _stocked(db, name, stock):
    db.tables.setdefault("stock_items", []).append({"business_id": "b1", "name": name, "stock": stock})


def _sold(n):
    return _book([(f"b{i}", "c1", "Hose", 445.0, None, i + 1) for i in range(n)])


def test_an_item_that_keeps_selling_at_zero_stock_is_sold_to_order():
    db = _sold(3)
    _stocked(db, "Hose", 0)
    assert ratebook.fulfilment(db, "b1", "Hose") == "on_demand"


def test_an_item_with_stock_on_hand_is_stocked():
    db = _sold(3)
    _stocked(db, "Hose", 140)
    assert ratebook.fulfilment(db, "b1", "Hose") == "stocked"


def test_too_few_sales_to_judge_says_so():
    db = _sold(1)
    _stocked(db, "Hose", 0)
    assert ratebook.fulfilment(db, "b1", "Hose") == "unknown"


def test_an_item_tally_has_no_stock_figure_for_says_so():
    db = _sold(3)
    _stocked(db, "Hose", None)
    assert ratebook.fulfilment(db, "b1", "Hose") == "unknown"


# ── readiness ──────────────────────────────────────────────────────────────
def test_a_shop_with_no_rate_book_is_not_ready():
    assert ratebook.coverage(_db(), "b1") == {"lines": 0, "ready": False}


def test_a_shop_with_enough_history_is_ready():
    db = _db()
    for i in range(50):
        ratebook.store_lines(db, "b1", f"bill{i}", "c1", _d(), [{"item": f"Item {i}", "rate": 10.0}])
    assert ratebook.coverage(db, "b1")["ready"] is True
