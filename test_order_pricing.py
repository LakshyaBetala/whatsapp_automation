"""Order Desk lines priced the way the shop prices (orders.apply_rates), and the
customer's own invoices used to read what they meant (orders._usual_for).

Why: Tally in the shops seen so far has no selling price on any item, so before
this every order line arrived with no rate, the total was blank, and an order
could never be written to Tally (_ready_for_tally needs a rate on every line).

A line's price is two facts, as on the shop's own invoices:
  list rate  - the shop's price list if it has one, else the latest invoice
  discount   - this customer's own, on this item else on its brand
  rate       - list rate less discount

The rules that must never break:
  * nothing is invented: no invoice and no price list = no price;
  * a new customer gets the list rate, never another customer's discount;
  * a part the owner typed is his and is never overwritten;
  * swapping the item on a line never keeps the old item's price;
  * Tally receives list rate + discount, exactly like the shop's own invoices;
  * the customer's invoices settle "which one" only as a suggestion the owner
    confirms, and "same as last time" means their last invoice.
"""
import datetime as dt
import json
import sys

from app.services import orders, ratebook
from test_order_desk import BIZ, CUSTOMER, DB

sys.path.insert(0, "tally_agent")
import tally_xml as tx          # noqa: E402

# A Tally shop like the test shop: items, groups and stock, not one selling price.
UNPRICED = [
    {"name": "FINOLEX 2.5 SQMM", "unit": "box", "rate": None, "stock": 140, "group": "Finolex"},
    {"name": "FINOLEX 1.5 SQMM", "unit": "box", "rate": None, "stock": 30, "group": "Finolex"},
    {"name": "KS-1245 KUNDAN SET", "unit": "pc", "rate": None, "stock": 12, "group": "Kundan"},
]


def _d(days_ago):
    return (dt.date.today() - dt.timedelta(days=days_ago)).isoformat()


def _shop(items=UNPRICED):
    db = DB(businesses=[dict(BIZ)], clients=[dict(CUSTOMER)])
    orders.store_items(db, "b1", items, source="tally")
    return db


def _billed(db, client_id, item, rate, discount=None, days_ago=10, qty=1, bill=None):
    ratebook.store_lines(db, "b1", bill or f"bill-{client_id}-{item}-{days_ago}", client_id,
                         _d(days_ago), [{"item": item, "qty": qty, "billed_qty": qty,
                                         "rate": rate, "discount": discount}])


def _cap(db, text="20 box finolex 2.5 sqmm"):
    return orders.capture(db, "b1", CUSTOMER, text)


def _line(order, i=0):
    return order["lines"][i]


# ── pricing a captured order ──────────────────────────────────────────────
def test_an_unpriced_shop_prices_the_line_from_its_own_invoices():
    db = _shop()
    _billed(db, "c1", "FINOLEX 2.5 SQMM", 1850.0, discount=10.0)
    ln = _line(_cap(db))
    assert (ln["list_rate"], ln["discount"], ln["rate"]) == (1850.0, 10.0, 1665.0)
    assert (ln["rate_source"], ln["discount_source"]) == ("book", "item")


def test_the_order_total_uses_the_price_after_discount():
    db = _shop()
    _billed(db, "c1", "FINOLEX 2.5 SQMM", 1850.0, discount=10.0)
    assert _cap(db)["total"] == 20 * 1665.0


def test_their_brand_discount_prices_a_size_they_never_bought():
    db = _shop()
    _billed(db, "c1", "FINOLEX 1.5 SQMM", 1200.0, discount=12.0)     # their Finolex term
    _billed(db, "c2", "FINOLEX 2.5 SQMM", 1850.0, discount=5.0)      # someone else's
    ln = _line(_cap(db))
    assert (ln["list_rate"], ln["discount"], ln["discount_source"], ln["group"]) == (
        1850.0, 12.0, "brand", "Finolex")
    assert ln["rate"] == 1628.0


def test_a_new_customer_gets_the_list_rate_and_sees_what_others_get():
    db = _shop()
    _billed(db, "c2", "FINOLEX 2.5 SQMM", 1850.0, discount=10.0)
    _billed(db, "c3", "FINOLEX 2.5 SQMM", 1850.0, discount=20.0)
    ln = _line(_cap(db))
    assert (ln["rate"], ln["discount"], ln["discount_source"]) == (1850.0, None, None)
    assert ln["others_discount"] == 15.0


def test_no_invoice_and_no_price_list_leaves_the_price_empty():
    ln = _line(_cap(_shop()))
    assert ln["item_name"] and ln["rate"] is None and ln["list_rate"] is None


def test_the_shop_s_price_list_sets_the_list_rate_and_their_discount_still_applies():
    db = _shop([{**UNPRICED[0], "rate": 2000.0}])
    _billed(db, "c1", "FINOLEX 2.5 SQMM", 1850.0, discount=10.0)
    ln = _line(_cap(db))
    assert (ln["list_rate"], ln["rate_source"], ln["discount"], ln["rate"]) == (2000.0, "list", 10.0, 1800.0)


def test_a_list_rate_last_billed_long_ago_is_flagged():
    db = _shop()
    _billed(db, "c1", "FINOLEX 2.5 SQMM", 1850.0, days_ago=ratebook.TYPICAL_DAYS + 20)
    ln = _line(_cap(db))
    assert (ln["list_rate"], ln["rate_stale"]) == (1850.0, True)


def test_did_they_mean_candidates_carry_their_own_prices():
    db = _shop()
    _billed(db, "c2", "FINOLEX 2.5 SQMM", 1850.0)
    _billed(db, "c2", "FINOLEX 1.5 SQMM", 1200.0)
    _billed(db, "c1", "KS-1245 KUNDAN SET", 950.0, discount=10.0)   # c1 has no Finolex history
    ln = _line(_cap(db, "20 box finolex"))
    rates = {c["name"]: (c["list_rate"], c["rate"]) for c in ln["candidates"]}
    assert rates["FINOLEX 2.5 SQMM"] == (1850.0, 1850.0) and rates["FINOLEX 1.5 SQMM"] == (1200.0, 1200.0)


def _book_reads(text):
    db = _shop()
    reads, real = [], db.table
    db.table = lambda n: (reads.append(n) if n == "bill_lines" else None, real(n))[1]
    orders.capture(db, "b1", CUSTOMER, text)
    return len(reads)


def test_rate_book_reads_do_not_grow_with_the_number_of_lines():
    one = _book_reads("20 box finolex 2.5 sqmm")
    three = _book_reads("20 box finolex 2.5 sqmm\n10 box finolex 1.5 sqmm\n5 pc ks 1245")
    assert one == three <= 3


def test_a_missing_rate_book_table_still_captures_the_order():
    db = _shop()
    real = db.table

    def broken(name):
        if name == "bill_lines":
            raise RuntimeError("relation bill_lines does not exist")
        return real(name)
    db.table = broken
    ln = _line(_cap(db))
    assert ln["item_name"] == "FINOLEX 2.5 SQMM" and ln["rate"] is None


def test_items_still_load_before_the_group_column_exists():
    db = _shop()
    real = db.table

    class NoGroup:
        def __init__(self, q):
            self.q = q

        def select(self, cols, **k):
            if "group_name" in cols:
                raise RuntimeError("column stock_items.group_name does not exist")
            self.q.select(cols, **k)
            return self.q

        def __getattr__(self, a):
            return getattr(self.q, a)
    db.table = lambda n: NoGroup(real(n)) if n == "stock_items" else real(n)
    assert len(orders.load_items(db, "b1")) == len(UNPRICED)


# ── the Tally blocker ──────────────────────────────────────────────────────
def test_an_unpriced_shop_s_order_becomes_ready_for_tally_once_priced():
    db = _shop()
    assert not orders._ready_for_tally(_cap(db))     # before: no rate, never posts
    _billed(db, "c1", "FINOLEX 2.5 SQMM", 1850.0, discount=10.0)
    assert orders._ready_for_tally(_cap(db))


def test_tally_gets_the_list_rate_and_the_discount_like_the_shop_s_own_invoices():
    db = _shop()
    _billed(db, "c1", "FINOLEX 2.5 SQMM", 1850.0, discount=10.0)
    (ln,) = orders.for_agent({**_cap(db), "id": "o1"})["lines"]
    assert (ln["rate"], ln["discount"], ln["unit"]) == (1850.0, 10.0, "box")


def test_the_sales_order_xml_carries_the_discount_and_the_discounted_amount():
    xml = tx.build_sales_order_import("RISHAB TRADING COMPANY", "Sharma Electricals", "20261128",
                                      [{"item_name": "400 mm Tie Closure [4.8]", "qty": 15,
                                        "unit": "ptks", "rate": 351, "discount": 50}])
    assert "<RATE>351.00/ptks</RATE><DISCOUNT>50</DISCOUNT><AMOUNT>2632.50</AMOUNT>" in xml


def test_every_sales_order_line_carries_an_order_due_date():
    # Without it TallyPrime refuses the order with a bare EXCEPTION (found live).
    xml = tx.build_sales_order_import("C", "P", "20261128",
                                      [{"item_name": "X", "qty": 2, "unit": "NOS", "rate": 10}])
    assert '<ORDERDUEDATE P="28-Nov-2026">28-Nov-2026</ORDERDUEDATE>' in xml
    later = tx.build_sales_order_import("C", "P", "20261128", [{"item_name": "X", "qty": 2, "rate": 10}],
                                        due_yyyymmdd="20261205")
    assert '<ORDERDUEDATE P="05-Dec-2026">05-Dec-2026</ORDERDUEDATE>' in later


def test_the_due_date_month_is_english_whatever_the_pc_locale():
    assert [tx._tally_day(f"2026{m:02d}01")[3:6] for m in range(1, 13)] == [
        "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def test_a_sales_order_line_without_a_discount_is_unchanged():
    xml = tx.build_sales_order_import("C", "P", "20261128",
                                      [{"item_name": "X", "qty": 2, "unit": "NOS", "rate": 10}])
    assert "<DISCOUNT>" not in xml and "<AMOUNT>20.00</AMOUNT>" in xml


def test_a_discount_outside_0_to_100_is_refused():
    import pytest
    with pytest.raises(ValueError):
        tx.build_sales_order_import("C", "P", "20261128",
                                    [{"item_name": "X", "qty": 2, "unit": "NOS", "rate": 10, "discount": 120}])


# ── the owner fixing a line ────────────────────────────────────────────────
def _item_id(db, name):
    return next(it["id"] for it in db.tables["stock_items"] if it["name"] == name)


def test_swapping_the_item_never_keeps_the_old_item_s_price():
    db = _shop([{**UNPRICED[0], "rate": 1850.0}, UNPRICED[2]])
    o = _cap(db)
    assert _line(o)["rate"] == 1850.0
    done = orders.confirm(db, "b1", o["id"], [{"item_id": _item_id(db, "KS-1245 KUNDAN SET")}])
    assert done["lines"][0]["item_name"] == "KS-1245 KUNDAN SET"
    assert done["lines"][0]["rate"] is None           # not Rs 1,850 for a kundan set


def test_a_swapped_item_is_priced_with_their_own_discount():
    db = _shop()
    _billed(db, "c1", "KS-1245 KUNDAN SET", 950.0, discount=10.0)
    o = _cap(db)
    done = orders.confirm(db, "b1", o["id"], [{"item_id": _item_id(db, "KS-1245 KUNDAN SET")}])
    ln = done["lines"][0]
    assert (ln["list_rate"], ln["discount"], ln["rate"]) == (950.0, 10.0, 855.0)
    assert done["total"] == 20 * 855.0


def test_a_rate_the_owner_types_is_the_list_rate_and_their_discount_still_applies():
    db = _shop()
    _billed(db, "c1", "FINOLEX 2.5 SQMM", 1850.0, discount=10.0)
    done = orders.confirm(db, "b1", _cap(db)["id"], [{"rate": 1900}])
    ln = done["lines"][0]
    assert (ln["list_rate"], ln["rate_source"], ln["discount"], ln["rate"]) == (1900.0, "owner", 10.0, 1710.0)


def test_a_discount_the_owner_types_is_his():
    db = _shop()
    _billed(db, "c1", "FINOLEX 2.5 SQMM", 1850.0, discount=10.0)
    done = orders.confirm(db, "b1", _cap(db)["id"], [{"discount": 12}])
    ln = done["lines"][0]
    assert (ln["discount"], ln["discount_source"], ln["rate"]) == (12.0, "owner", 1628.0)


def test_a_discount_above_100_is_refused():
    import pytest
    db = _shop()
    with pytest.raises(ValueError):
        orders.confirm(db, "b1", _cap(db)["id"], [{"discount": 101}])


def test_an_owner_rate_on_a_swapped_item_is_not_overwritten_by_the_book():
    db = _shop()
    _billed(db, "c1", "KS-1245 KUNDAN SET", 950.0, discount=10.0)
    done = orders.confirm(db, "b1", _cap(db)["id"],
                          [{"item_id": _item_id(db, "KS-1245 KUNDAN SET"), "rate": 900}])
    ln = done["lines"][0]
    assert (ln["list_rate"], ln["rate_source"], ln["discount"], ln["rate"]) == (900.0, "owner", 10.0, 810.0)


def test_apply_rates_leaves_both_owner_parts_alone():
    db = _shop()
    _billed(db, "c1", "FINOLEX 2.5 SQMM", 1850.0, discount=10.0)
    lines = [{"item_name": "FINOLEX 2.5 SQMM", "list_rate": 1700.0, "rate_source": "owner",
              "discount": 5.0, "discount_source": "owner"}]
    orders.apply_rates(db, "b1", "c1", lines, orders.load_items(db, "b1"))
    assert (lines[0]["list_rate"], lines[0]["discount"], lines[0]["rate"]) == (1700.0, 5.0, 1615.0)


# ── the phone's item search ────────────────────────────────────────────────
def _phone(monkeypatch, db):
    from app.routers import mobile
    monkeypatch.setattr(mobile, "require_db", lambda: db)
    return mobile


def test_item_search_prices_results_for_the_customer_on_the_card(monkeypatch):
    db = _shop()
    _billed(db, "c1", "KS-1245 KUNDAN SET", 950.0, discount=10.0)
    (it,) = json.loads(_phone(monkeypatch, db).api_items(token="tok", q="kundan", party="c1").body)["items"]
    assert (it["rate"], it["rate_source"]) == (855.0, "book")


def test_item_search_without_a_customer_is_unchanged(monkeypatch):
    db = _shop()
    _billed(db, "c1", "KS-1245 KUNDAN SET", 950.0, discount=10.0)
    (it,) = json.loads(_phone(monkeypatch, db).api_items(token="tok", q="kundan", party="").body)["items"]
    assert it["rate"] is None and "rate_source" not in it


def test_another_shop_s_customer_id_never_reads_this_shop_s_rates(monkeypatch):
    db = _shop()
    db.tables["bill_lines"] = [{"business_id": "other-shop", "client_id": "cX",
                                "item_name": "KS-1245 KUNDAN SET", "rate": 1.0,
                                "invoice_date": _d(2), "bill_id": "x"}]
    (it,) = json.loads(_phone(monkeypatch, db).api_items(token="tok", q="kundan", party="cX").body)["items"]
    assert it["rate"] is None


# ── party memory: their invoices say what they meant ───────────────────────
# Measured on the test shop: "1 hp panel kascon" fits four different items, and
# the customer had only ever bought one of them. Without their invoices that
# was a four-way pick; with them it is "what they usually take", for the owner
# to confirm.
PANELS = [
    {"name": "1 HP A&V S/P CH PANEL KASCON", "unit": "PCS", "rate": None, "stock": 4, "group": "Kascon"},
    {"name": "1 HP CH PANEL ECO  KASCON", "unit": "PCS", "rate": None, "stock": 2, "group": "Kascon"},
    {"name": "1 Hp Mcb Eco Kascon Panel", "unit": "PCS", "rate": None, "stock": 1, "group": "Kascon"},
    {"name": "1 HP MCB V/A PANEL KASCON", "unit": "PCS", "rate": None, "stock": 3, "group": "Kascon"},
]


def test_without_their_invoices_an_ambiguous_item_is_a_pick():
    ln = _line(_cap(_shop(PANELS), "10 pcs 1 hp panel kascon"))
    assert ln["match"] == "pick" and ln["item_name"] is None


def test_their_invoices_turn_an_ambiguous_item_into_what_they_usually_take():
    db = _shop(PANELS)
    for ago in (40, 20):
        _billed(db, "c1", "1 HP A&V S/P CH PANEL KASCON", 1550.0, days_ago=ago)
    ln = _line(_cap(db, "10 pcs 1 hp panel kascon"))
    assert (ln["match"], ln["item_name"], ln["rate"]) == ("usual", "1 HP A&V S/P CH PANEL KASCON", 1550.0)


def test_another_customer_s_invoices_do_not_decide_for_this_one():
    db = _shop(PANELS)
    _billed(db, "c2", "1 HP A&V S/P CH PANEL KASCON", 1550.0)
    assert _line(_cap(db, "10 pcs 1 hp panel kascon"))["match"] == "pick"


def test_same_as_last_time_repeats_their_last_invoice():
    db = _shop()
    _billed(db, "c1", "FINOLEX 1.5 SQMM", 1200.0, discount=12.0, days_ago=30, qty=5, bill="old")
    _billed(db, "c1", "FINOLEX 2.5 SQMM", 1850.0, discount=10.0, days_ago=3, qty=20, bill="new")
    o = _cap(db, "same as last time")
    (ln,) = o["lines"]
    assert (ln["item_name"], ln["qty"], ln["match"], ln["repeat_of"]) == ("FINOLEX 2.5 SQMM", 20, "repeat", "bill")
    assert ln["rate"] == 1665.0


def test_same_as_last_time_prefers_their_last_order_desk_order():
    db = _shop()
    _billed(db, "c1", "FINOLEX 1.5 SQMM", 1200.0, qty=5)
    first = _cap(db, "20 box finolex 2.5 sqmm")
    orders.confirm(db, "b1", first["id"])
    ln = _line(_cap(db, "same as last time"))
    assert ln["item_name"] == "FINOLEX 2.5 SQMM" and "repeat_of" not in ln
