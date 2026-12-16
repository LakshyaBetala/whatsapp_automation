"""Trade profiles (app/services/trade.py): ASVA must be right for a jeweller and
a grain trader without breaking the electricals shop it was measured on.

The rules that must never break:
  * a daily-priced item (gold, grain, or any item whose own rate keeps moving)
    is never quoted from a bill older than today: the owner types today's rate,
    with the last one shown;
  * in jewellery, shipped > billed is gross vs net weight, never "free goods";
  * "10 gm switches" (GM is a switch brand) and "2 ct 100/5" (a current
    transformer) stay item words in an electricals shop, while "chain 10 gm" is
    a quantity in a jewellery shop;
  * a size like "90 mtr" never beats a real count like "20 box";
  * a unit a shop uses on its own items is read as a quantity;
  * every trade on the setup picker has a profile, and none is left out.
"""
import datetime as dt

import pytest

from app.models import CATEGORY_CREDIT_DAYS, CATEGORY_LABELS
from app.services import order_match as om
from app.services import orders, ratebook, trade
from test_order_desk import BIZ, CUSTOMER, DB


def _d(days_ago):
    return (dt.date.today() - dt.timedelta(days=days_ago)).isoformat()


# ── the trade list stays in one piece ──────────────────────────────────────
def test_every_trade_on_the_picker_has_a_profile_and_credit_days():
    assert set(CATEGORY_LABELS) == set(CATEGORY_CREDIT_DAYS) == set(trade.PROFILES)


def test_electricals_and_electronics_are_separate_trades():
    assert "electricals" in CATEGORY_LABELS and "electronics" in CATEGORY_LABELS
    assert "Electricals" in CATEGORY_LABELS["electricals"]
    assert "Electronics" in CATEGORY_LABELS["electronics"]


@pytest.mark.parametrize("cat, fresh, gap", [
    ("electricals", 90, "free_goods"), ("Electricals", 90, "free_goods"),
    ("jewellery", 0, "net_weight"), ("food_grains", 0, "none"),
    ("building_materials", 7, "free_goods"), ("chemicals", 30, "free_goods"),
    (None, 90, "free_goods"), ("", 90, "free_goods"), ("never-heard-of", 90, "free_goods"),
])
def test_profile_for_each_trade(cat, fresh, gap):
    p = trade.profile(cat)
    assert (p.fresh_days, p.qty_gap) == (fresh, gap)


def test_an_unreadable_trade_falls_back_to_the_common_case():
    class Broken:
        def table(self, name):
            raise RuntimeError("down")
    assert trade.for_business(Broken(), "b1") == trade.DEFAULT


def test_the_trade_is_read_once_and_cached():
    reads = []
    db = DB(businesses=[{**BIZ, "category": "jewellery"}])
    real = db.table
    db.table = lambda n: (reads.append(n), real(n))[1]
    for _ in range(5):
        assert trade.for_business(db, "b1").fresh_days == 0
    assert reads.count("businesses") == 1


# ── reading quantities, trade by trade ─────────────────────────────────────
ELEC = om.vocab(["NOS", "PCS", "ptks", "MTR", "box", "coil", "Not Applicable"])
JEWEL = om.vocab(["gms", "PCS"], trade.profile("jewellery").measures_anywhere)


@pytest.mark.parametrize("text", [
    "10 gm switches",              # GM is a switch brand
    "2 ct 100/5",                  # CT is a current transformer
    "gm modular 6a",
])
def test_brand_words_stay_item_words_in_an_electricals_shop(text):
    assert om.parse_lines(text, **ELEC) == []
    assert not om.looks_like_order(text, **ELEC)


def test_a_cable_length_never_beats_the_box_count():
    (ln,) = om.parse_lines("finolex 2.5 sqmm 90 mtr 20 box", **ELEC)
    assert (ln["qty"], ln["unit"], ln["words"]) == (20, "box", "finolex 2.5 sqmm 90 mtr")
    (ln,) = om.parse_lines("finolex 2.5 sqmm 90 mtr 20 box", **JEWEL)
    assert (ln["qty"], ln["unit"]) == (20, "box")


@pytest.mark.parametrize("text, qty, unit, words", [
    ("chain 10 gm", 10, "gm", "chain"),
    ("22k ring 5.5 grams", 5.5, "gm", "22 k ring"),
    ("bangle 2 pcs", 2, "pc", "bangle"),
    ("12 gms necklace", 12, "gm", "necklace"),
])
def test_weight_is_a_quantity_in_a_jewellery_shop(text, qty, unit, words):
    (ln,) = om.parse_lines(text, **JEWEL)
    assert (ln["qty"], ln["unit"], ln["words"]) == (qty, unit, words)
    assert om.looks_like_order(text, **JEWEL)


def test_carats_count_only_where_the_shop_sells_by_carat():
    assert om.parse_lines("2 ct diamond", **om.vocab(["ct"]))[0]["unit"] == "ct"
    assert om.parse_lines("2 ct diamond", **ELEC) == []


def test_a_shop_s_own_unknown_unit_is_read_as_a_quantity():
    v = om.vocab(["Dabba", "NOS"])
    (ln,) = om.parse_lines("5 dabba sugar", **v)
    assert (ln["qty"], ln["unit"], ln["words"]) == (5, "dabba", "sugar")
    assert om.parse_lines("5 dabba sugar") == []          # not for other shops


def test_shop_units_never_include_filler_money_or_two_word_units():
    v = om.vocab(["Not Applicable", "bill", "please", "x", "box of 10", "7"])
    assert v["extra"] == {}


def test_every_unit_the_test_shop_s_tally_uses_is_read():
    # The 15 units on RISHAB TRADING COMPANY's item master, read live 2026-11-28.
    units = ["BAG", "BDL", "KGS", "MTR", "NOS", "PCS", "box", "coil", "feet", "length",
             "pkts", "ptks", "roll", "set"]
    v = om.vocab(units)
    for u in units:
        assert om.parse_lines(f"3 {u} test item", **v), u


# ── the shop's own units reach the order desk ─────────────────────────────
def _shop(category=None, items=None):
    db = DB(businesses=[{**BIZ, "category": category}], clients=[dict(CUSTOMER)])
    orders.store_items(db, "b1", items or [], source="tally")
    return db


GOLD = [{"name": "22K GOLD CHAIN", "unit": "gms", "group": "Gold 22K"},
        {"name": "22K GOLD RING", "unit": "gms", "group": "Gold 22K"},
        {"name": "MAKING CHARGES", "unit": "gms", "group": "Charges"}]


def test_a_jewellery_order_is_read_with_the_shop_s_units():
    db = _shop("jewellery", GOLD)
    o = orders.capture(db, "b1", CUSTOMER, "22k gold chain 10 gm")
    (ln,) = o["lines"]
    assert (ln["qty"], ln["unit"], ln["item_name"]) == (10, "gm", "22K GOLD CHAIN")


def test_the_unit_list_is_read_once_per_shop_and_cached():
    db = _shop("jewellery", GOLD)
    reads = []
    real = db.table
    db.table = lambda n: (reads.append(n), real(n))[1]
    for _ in range(4):
        orders.unit_vocab(db, "b1")
    assert reads.count("stock_items") == 1


# ── pricing: daily rates ──────────────────────────────────────────────────
def _billed(db, client_id, item, rate, ago, qty=1, billed=None, disc=None):
    ratebook.store_lines(db, "b1", f"bill-{client_id}-{item}-{ago}-{rate}", client_id, _d(ago),
                         [{"item": item, "qty": qty, "billed_qty": billed if billed is not None else qty,
                           "rate": rate, "discount": disc}])


def test_volatile_spots_an_item_that_reprices_from_day_to_day():
    rows = [{"rate": r, "invoice_date": _d(i)} for i, r in enumerate([7250, 7180, 7310, 7300, 7120])]
    assert ratebook.volatile(rows) is True


def test_one_repricing_is_not_volatile():
    # The test shop's WLC motor: Rs 2,600 then Rs 5,500, months apart.
    rows = [{"rate": 5500, "invoice_date": _d(3)}, {"rate": 2600, "invoice_date": _d(100)}]
    assert ratebook.volatile(rows) is False


def test_several_bills_on_one_day_count_as_one_day():
    rows = [{"rate": r, "invoice_date": _d(1)} for r in (7250, 7180, 7310)]
    assert ratebook.volatile(rows) is False


def test_a_jeweller_is_never_quoted_yesterday_s_gold_rate():
    db = _shop("jewellery", GOLD)
    _billed(db, "c2", "22K GOLD CHAIN", 7250.0, 1)
    (ln,) = orders.capture(db, "b1", CUSTOMER, "22k gold chain 10 gm")["lines"]
    assert ln["rate"] is None and ln["list_rate"] is None
    assert ln["rate_hint"] == {"rate": 7250.0, "on": _d(1)}
    assert not orders._ready_for_tally(orders.capture(db, "b1", CUSTOMER, "22k gold chain 10 gm"))


def test_a_gold_rate_billed_today_is_quoted():
    db = _shop("jewellery", GOLD)
    _billed(db, "c2", "22K GOLD CHAIN", 7310.0, 0)
    (ln,) = orders.capture(db, "b1", CUSTOMER, "22k gold chain 10 gm")["lines"]
    assert (ln["list_rate"], ln["rate"], ln.get("rate_hint")) == (7310.0, 7310.0, None)


def test_today_s_rate_typed_by_the_owner_prices_the_line():
    db = _shop("jewellery", GOLD)
    _billed(db, "c2", "22K GOLD CHAIN", 7250.0, 1)
    o = orders.capture(db, "b1", CUSTOMER, "22k gold chain 10 gm")
    done = orders.confirm(db, "b1", o["id"], [{"rate": 7310}])
    assert done["lines"][0]["rate"] == 7310.0 and done["total"] == 73100.0


def test_in_jewellery_gross_over_net_weight_is_never_called_free_goods():
    db = _shop("jewellery", GOLD)
    _billed(db, "c2", "22K GOLD RING", 7310.0, 0, qty=5.2, billed=4.9)   # 0.3 g of stones
    (ln,) = orders.capture(db, "b1", CUSTOMER, "22k gold ring 5 gm")["lines"]
    assert ln["scheme"] is None


def test_a_volatile_item_waits_for_today_s_rate_in_any_trade():
    # Copper-linked wire repricing every day in an electricals shop.
    db = _shop("electricals", [{"name": "COPPER WIRE 1.5", "unit": "coil", "group": "Wire"}])
    for ago, r in [(1, 1450.0), (2, 1430.0), (3, 1470.0), (4, 1440.0)]:
        _billed(db, "c2", "COPPER WIRE 1.5", r, ago)
    (ln,) = orders.capture(db, "b1", CUSTOMER, "copper wire 1.5 10 coil")["lines"]
    assert ln["rate"] is None and ln["rate_hint"]["rate"] == 1450.0


# ── pricing: the electricals shop is unchanged ──────────────────────────────
ELEC_ITEMS = [{"name": "400 mm Tie Closure [4.8]", "unit": "ptks", "group": "Tie Closure"},
              {"name": "WLC 26 MOTOR", "unit": "NOS", "group": "WLC"}]


def test_electricals_still_quotes_a_month_old_list_rate_with_their_discount():
    db = _shop("electricals", ELEC_ITEMS)
    _billed(db, "c1", "400 mm Tie Closure [4.8]", 351.0, 30, disc=50.0)
    (ln,) = orders.capture(db, "b1", CUSTOMER, "16 ptks 400 mm tie closure")["lines"]
    assert (ln["list_rate"], ln["discount"], ln["rate"], ln["rate_stale"]) == (351.0, 50.0, 175.5, False)


def test_electricals_still_reports_free_goods():
    db = _shop("electricals", ELEC_ITEMS)
    _billed(db, "c1", "400 mm Tie Closure [4.8]", 351.0, 5, qty=28, billed=25, disc=50.0)
    (ln,) = orders.capture(db, "b1", CUSTOMER, "28 ptks 400 mm tie closure")["lines"]
    assert ln["scheme"]["shipped"] == 28.0


def test_electricals_quotes_an_old_rate_flagged_not_withheld():
    db = _shop("electricals", ELEC_ITEMS)
    _billed(db, "c1", "WLC 26 MOTOR", 5500.0, 120)
    (ln,) = orders.capture(db, "b1", CUSTOMER, "1 nos wlc 26 motor")["lines"]
    assert (ln["rate"], ln["rate_stale"], ln.get("rate_hint")) == (5500.0, True, None)


def test_building_materials_flag_a_week_old_rate():
    db = _shop("building_materials", [{"name": "TMT BAR 12MM", "unit": "KGS", "group": "Steel"}])
    _billed(db, "c2", "TMT BAR 12MM", 62.0, 10)
    q = ratebook.price_line(db, "b1", "c1", "TMT BAR 12MM", None,
                            trade.profile("building_materials").fresh_days)
    assert q["list_stale"] is True and q["daily"] is False
