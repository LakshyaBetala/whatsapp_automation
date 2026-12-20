"""Buying a plan from tryasva.com/pricing (app/routers/buy.py, the /pay page).

What must hold: the server picks the price (the browser cannot), GST is added
only when GST_RATE_PCT is set and the site, the pay page and the UPI amount all
show the same total; bad input is refused with a plain message; the order is
recorded for the operator; no personal detail ever goes into a URL; the order
number rides in the UPI note; and one IP cannot flood the orders.
"""
import sys
from unittest.mock import MagicMock, patch
from urllib.parse import unquote

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from fastapi.testclient import TestClient

from app import main
from app.config import settings
from app.routers import buy

client = TestClient(main.app)
FORM = {"plan": "growth", "business_name": "Gupta Electricals", "whatsapp_number": "98123 45678",
        "owner_name": "Ramesh"}


@pytest.fixture(autouse=True)
def pay_setup(monkeypatch):
    monkeypatch.setattr(settings, "operator_upi_id", "asva@ybl")
    monkeypatch.setattr(settings, "gst_rate_pct", 0)
    main._rl_hits.clear()


def test_price_list_for_the_site(monkeypatch):
    r = client.get("/api/prices", headers={"origin": "https://tryasva.com"})
    body = r.json()
    assert [p["label"] for p in body["plans"]] == ["Lite", "Collect", "Recover"]
    assert [p["total"] for p in body["plans"]] == [5999, 10999, 14999]      # 20 Dec 2026 launch: Lite 5,999
    assert body["plans"][0]["monthly"]["total"] == 549 and body["plans"][0]["messages"] == 300
    assert r.headers["access-control-allow-origin"] == "https://tryasva.com"
    assert "access-control-allow-origin" not in client.get(
        "/api/prices", headers={"origin": "https://evil.example"}).headers
    monkeypatch.setattr(settings, "gst_rate_pct", 18)
    collect = client.get("/api/prices").json()["plans"][1]
    assert (collect["price"], collect["gst"], collect["total"]) == (10999, 1980, 12979)
    lite = client.get("/api/prices").json()["plans"][0]["monthly"]
    assert (lite["price"], lite["gst"], lite["total"]) == (549, 99, 648)


def test_the_email_plan_goes_on_sale_only_when_mail_works(monkeypatch):
    monkeypatch.setattr(buy.mailer, "configured", lambda: True)
    got = client.get("/api/prices").json()["plans"]
    assert [(p["price"], p["monthly"]["price"], p["messages"]) for p in got] == [(4999, 499, 0), (6999, 699, 1000), (9999, 999, 2000)]


class _Paid:
    """businesses, with n shops that paid at the founder prices; the filters it was asked with are kept."""
    def __init__(self, n):
        self.n, self.asked, self.rows = n, {}, []

    def table(self, name):
        return self

    def select(self, *a, **k):
        return self

    def in_(self, col, v):
        self.asked[col] = sorted(v)
        return self

    def eq(self, col, v):
        self.asked[col] = v
        return self

    def limit(self, n):
        return self

    def execute(self):
        if self.n is None:
            raise RuntimeError("database down")
        return type("R", (), {"count": self.n, "data": []})()


def test_the_first_50_shops_pay_the_founder_price(monkeypatch):
    from app.models import Plan, is_yearly, plan_limits
    from app.services import plans
    monkeypatch.setattr(buy.mailer, "configured", lambda: True)

    def ask(n):
        db = _Paid(n)
        monkeypatch.setattr(plans, "get_client", lambda: db)
        plans._left["at"] = float("-inf")
        return db, client.get("/api/prices").json()
    monkeypatch.setitem(plans._left, "n", 50)
    db, got = ask(49)
    assert db.asked == {"price_version": ["2026-12b", "2026-12by"], "plan": ["growth", "pro"], "subscription_status": "active"}
    assert got["founder"] == {"left": 1, "of": 50}
    assert [(p["price"], p["regular"]["price"], p["regular"]["monthly"]) for p in got["plans"]] == [
        (4999, 4999, 499), (6999, 7999, 799), (9999, 12999, 1299)]
    _, got = ask(50)
    assert "founder" not in got and [(p["price"], p["monthly"]["price"]) for p in got["plans"]] == [
        (4999, 499), (7999, 799), (12999, 1299)]
    assert plans.on_sale() == ("2026-12c", "2026-12cy") and is_yearly("2026-12cy") and not is_yearly("2026-12c")
    assert plan_limits(Plan.pro, "2026-12by")["price"] == 9999                      # a founder renews at their price
    assert {k: v for k, v in plan_limits(Plan.pro, "2026-12cy").items() if k != "price"} == {
        k: v for k, v in plan_limits(Plan.pro, "2026-12by").items() if k != "price"}
    _, got = ask(None)                                                              # not counted: the last number stands
    assert got["plans"][1]["price"] == 7999


def _buy(form, **kw):
    db = MagicMock()
    with patch.object(buy, "get_client", return_value=db), \
         patch("app.services.alerts.send_email", return_value=False) as mail:
        r = client.post("/buy", data=form, follow_redirects=False, **kw)
    return r, db, mail


def test_an_order_goes_to_the_pay_page_with_only_plan_and_order_number():
    r, db, mail = _buy(FORM)
    assert r.status_code == 303
    loc = r.headers["location"]
    assert loc.startswith("/pay?plan=growth&v=2026-12y&ref=")
    ref = loc.rsplit("=", 1)[1]
    assert buy.REF.match(ref)
    assert "Gupta" not in loc and "98123" not in loc                      # nothing personal
    row = db.table.return_value.insert.call_args.args[0]
    assert row["kind"] == "order" and ref in row["title"] and "+919812345678" in row["body"]
    assert row["resolved_at"]                                              # never a watchdog problem
    assert mail.call_args.args[0].startswith(f"[ASVA order] New order {ref}")


def test_a_monthly_order_is_on_the_monthly_list():
    r, db, mail = _buy(dict(FORM, plan="starter", period="monthly"))
    assert r.headers["location"].startswith("/pay?plan=starter&v=2026-12&ref=")
    assert "monthly" in mail.call_args.args[0] and "Rs 549" in mail.call_args.args[0]


def test_shops_on_the_old_lists_keep_their_price_and_allowance():
    from app.models import Plan, messages_included, plan_limits, price_text
    assert plan_limits(Plan.starter, "2026-11")["price"] == 7999 and plan_limits(Plan.starter, "2026-11")["messages"] == 500
    assert plan_limits(Plan.starter, "2026-10")["price"] == 699 and not messages_included("2026-10")
    assert plan_limits(Plan.starter, None)["price"] == 699
    assert price_text(Plan.starter, "2026-12") == "Rs 549 a month + GST"
    assert price_text(Plan.starter, "2026-12y") == "Rs 5,999 a year + GST"


@pytest.mark.parametrize("field,value,says", [
    ("plan", "max", "three plans"),
    ("plan", "free", "three plans"),
    ("business_name", "", "business name"),
    ("whatsapp_number", "12345", "10-digit"),
    ("whatsapp_number", "5812345678", "10-digit"),                         # not a mobile
])
def test_bad_input_is_refused_plainly(field, value, says):
    r, db, _ = _buy({**FORM, field: value})
    assert r.status_code == 400 and says in r.text
    db.table.assert_not_called()


def test_pay_page_shows_the_order_and_puts_it_in_the_upi_note():
    page = client.get("/pay", params={"plan": "growth", "v": "2026-11", "ref": "A1B2C3"}).text
    assert "Order A1B2C3" in page and "am=10999" in page
    assert "ASVA Collect A1B2C3" in unquote(page)
    assert "No GST is charged yet" in page and "data:image/png;base64," in page    # QR for computers
    assert "Order " not in client.get("/pay", params={"plan": "growth", "v": "2026-11",
                                                      "ref": "<script>"}).text


def test_with_gst_on_the_pay_page_charges_price_plus_gst(monkeypatch):
    monkeypatch.setattr(settings, "gst_rate_pct", 18)
    page = client.get("/pay", params={"plan": "growth", "v": "2026-11", "ref": "A1B2C3"}).text
    assert "am=12979" in page and "GST 18%" in page and "&#8377;1,980" in page


def test_one_ip_cannot_flood_orders():
    codes = [_buy(FORM, headers={"cf-connecting-ip": "1.2.3.4"})[0].status_code for _ in range(6)]
    assert codes[:5] == [303] * 5 and codes[5] == 429


def test_pay_page_for_the_monthly_launch_price(monkeypatch):
    monkeypatch.setattr(settings, "operator_upi_id", "asva@upi")
    monkeypatch.setattr(settings, "gst_rate_pct", 18)
    page = client.get("/pay", params={"plan": "starter", "v": "2026-12", "ref": "A1B2C3"}).text
    assert "1 month" in page and "&#8377;549" in page and "&#8377;648" in page and "am=648" in page
