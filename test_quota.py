"""Yearly plans with WhatsApp messages included: allowances, add-ons, trial cap,
alerts, and the money messages (migration 066, decided 5 Nov 2026).

What must hold: existing shops keep their monthly list; owner messages never use
a shop's allowance; add-ons are spent only after the allowance; a yearly trial
gets 500 messages in total; the owner hears once at 80% and once at 100%; every
renewal and trial-end message quotes the shop's own price; GST is added only once
it is switched on; and nothing breaks before the migration runs.
"""
import asyncio
import datetime as dt
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.models import (MessageType, Plan, PRICE_YEARLY, plan_limits, price_text)
from app.services import subscription as subs
from app.services import whatsapp

client = TestClient(app)
BIZ = "11111111-2222-3333-4444-555555555555"
FUTURE = (dt.date.today() + dt.timedelta(days=200)).isoformat()


class _R:
    def __init__(self, data):
        self.data = data


class FakeDB:
    """Just enough Supabase for the send gate: a businesses row, usage rows, inserts, rpcs."""

    def __init__(self, biz, rpc_result=None, usage=None, consume_missing=False):
        self.biz, self.rpc_result, self.usage = biz, rpc_result, usage or {}
        self.consume_missing = consume_missing
        self.rpcs, self.inserts = [], []

    def rpc(self, name, args):
        self.rpcs.append((name, args))
        if name == "consume_message_quota" and self.consume_missing:
            raise RuntimeError("function consume_message_quota does not exist")
        return MagicMock(execute=lambda: _R(self.rpc_result))

    def table(self, name):
        db, filters = self, {}

        class Q:
            def select(self, *a, **k):
                return self

            def eq(self, col, val):
                filters[col] = val
                return self

            def limit(self, *a):
                return self

            def insert(self, row):
                db.inserts.append((name, row))
                return self

            def execute(self):
                if name == "businesses":
                    return _R([db.biz])
                if name == "usage":
                    n = db.usage.get(filters.get("period_month"))
                    return _R([{"message_count": n}] if n is not None else [])
                return _R([{"id": "m1"}])
        return Q()


@pytest.fixture(autouse=True)
def gate(monkeypatch):
    monkeypatch.setattr(settings, "send_via_outbox", True)
    monkeypatch.setattr(subs, "free_pilot_active", lambda *a, **k: False)


def send(db, plan=Plan.growth, mtype=MessageType.reminder):
    with patch.object(whatsapp, "require_db", return_value=db):
        return asyncio.run(whatsapp.send_message(
            business_id=BIZ, to_number="919812345678", message_text="Reminder",
            plan=plan, message_type=mtype, channel="shop"))


def biz(**kw):
    return {"plan_expires_on": FUTURE, "subscription_status": "active", **kw}


# ── price lists ─────────────────────────────────────────────────────────────
def test_price_lists():
    assert plan_limits(Plan.growth)["messages"] == 2250 and plan_limits(Plan.growth)["price"] == 999
    y = {p: plan_limits(p, PRICE_YEARLY) for p in (Plan.starter, Plan.growth, Plan.pro)}
    assert [y[p]["messages"] for p in y] == [500, 1500, 3000]
    assert [y[p]["price"] for p in y] == [7999, 10999, 14999]
    assert [y[p]["debtors"] for p in y] == [100, 250, 500]
    assert price_text(Plan.growth) == "Rs 999 a month"
    assert price_text(Plan.growth, PRICE_YEARLY) == "Rs 10,999 a year + GST"
    assert price_text(Plan.max, PRICE_YEARLY) == ""


# ── the send gate ───────────────────────────────────────────────────────────
def test_owner_messages_never_use_the_allowance():
    db = FakeDB(biz(price_version=PRICE_YEARLY))
    out = send(db, mtype=MessageType.eod_digest)
    assert out.get("queued") and db.rpcs == []


def test_a_metered_reply_uses_the_allowance():
    """'Order noted' past the month's included replies (orders.REPLIES_INCLUDED)."""
    db = FakeDB(biz(price_version=PRICE_YEARLY), {"allowed": True, "count": 10, "source": "plan"})
    with patch.object(whatsapp, "require_db", return_value=db):
        out = asyncio.run(whatsapp.send_message(
            business_id=BIZ, to_number="919812345678", message_text="Order noted",
            plan=Plan.growth, message_type=MessageType.bot_reply, channel="shop", metered=True))
    assert out.get("queued") and db.rpcs[0][0] == "consume_message_quota"


def test_yearly_shop_gets_its_yearly_allowance():
    db = FakeDB(biz(price_version=PRICE_YEARLY), {"allowed": True, "count": 10, "source": "plan"})
    assert send(db).get("queued")
    assert db.rpcs == [("consume_message_quota", {"p_business_id": BIZ, "p_limit": 1500})]


def test_existing_monthly_shop_is_unchanged():
    db = FakeDB(biz(), {"allowed": True, "count": 10, "source": "plan"})
    send(db)
    assert db.rpcs[0][1]["p_limit"] == 2250


def test_yearly_trial_is_capped_at_100():
    db = FakeDB(biz(price_version=PRICE_YEARLY, subscription_status="trial",
                    plan_expires_on=(dt.date.today() + dt.timedelta(days=15)).isoformat()),
                {"allowed": True, "count": 1, "source": "plan"})
    send(db, plan=Plan.pro)
    assert db.rpcs[0][1]["p_limit"] == 100              # 23 Dec 2026: 100 WhatsApp messages in the trial


def test_trial_that_began_last_month_counts_last_month(monkeypatch):
    class Nov5(dt.date):
        @classmethod
        def today(cls):
            return dt.date(2026, 11, 5)
    monkeypatch.setattr(whatsapp, "date", Nov5)
    monkeypatch.setattr(subs, "date", Nov5)
    db = FakeDB(biz(price_version=PRICE_YEARLY, subscription_status="trial",
                    plan_expires_on="2026-11-10"),          # started 26 Oct
                {"allowed": True, "count": 1, "source": "plan"}, usage={"2026-10-01": 40})
    assert send(db, plan=Plan.pro).get("queued")
    assert db.rpcs == [("consume_message_quota", {"p_business_id": BIZ, "p_limit": 60})]


def test_addon_message_sends_once_the_allowance_is_used():
    db = FakeDB(biz(price_version=PRICE_YEARLY), {"allowed": True, "count": 1500, "source": "addon"})
    with patch.object(whatsapp, "notify_owner", AsyncMock()) as alert:
        assert send(db).get("queued")
    alert.assert_not_awaited()


def test_hard_stop_when_allowance_and_addons_are_gone():
    db = FakeDB(biz(price_version=PRICE_YEARLY), {"allowed": False, "count": 1500, "source": "none"})
    out = send(db)
    assert out == {"sent": False, "reason": "limit_reached"}
    assert any(t == "messages" and r["delivery_status"] == "limit_reached" for t, r in db.inserts)


@pytest.mark.parametrize("count,fires,text", [
    (1200, True, "1,200 of your 1,500"),
    (1500, True, "all 1,500"),
    (1201, False, None),
    (1499, False, None),
])
def test_owner_is_told_once_at_80_and_100_percent(count, fires, text):
    db = FakeDB(biz(price_version=PRICE_YEARLY), {"allowed": True, "count": count, "source": "plan"})
    with patch.object(whatsapp, "notify_owner", AsyncMock()) as alert:
        send(db)
    assert alert.await_count == (1 if fires else 0)
    if fires:
        assert text in alert.await_args.args[1] and "Rs 199 + GST" in alert.await_args.args[1]


def test_monthly_shops_get_no_allowance_alerts():
    db = FakeDB(biz(), {"allowed": True, "count": 1800, "source": "plan"})   # 80% of 2,250
    with patch.object(whatsapp, "notify_owner", AsyncMock()) as alert:
        send(db)
    alert.assert_not_awaited()


def test_works_before_migration_066():
    db = FakeDB(biz(), {"allowed": True, "count": 3}, consume_missing=True)
    assert send(db).get("queued")
    assert [n for n, _ in db.rpcs] == ["consume_message_quota", "increment_usage_if_allowed"]


# ── what the owner is asked to pay ──────────────────────────────────────────
@pytest.fixture
def pay_setup(monkeypatch):
    monkeypatch.setattr(settings, "operator_upi_id", "asva@ybl")
    monkeypatch.setattr(settings, "public_base_url", "https://app.tryasva.com")


def test_renewal_line_quotes_the_shops_own_price(pay_setup, monkeypatch):
    assert "Rs 999 " in subs.renewal_payment_line("growth")
    yearly = subs.renewal_payment_line("growth", PRICE_YEARLY)
    assert "Rs 10,999" in yearly and "/pay?plan=growth&v=2026-11" in yearly
    monkeypatch.setattr(settings, "gst_rate_pct", 18)
    assert "Rs 12,979" in subs.renewal_payment_line("growth", PRICE_YEARLY)
    assert "Rs 999 " in subs.renewal_payment_line("growth")          # monthly list untouched


def test_pay_page_charges_the_yearly_amount(pay_setup):
    assert "am=10999" in client.get("/pay", params={"plan": "growth", "v": PRICE_YEARLY}).text
    assert "am=999" in client.get("/pay", params={"plan": "growth"}).text


def test_trial_end_message_quotes_the_yearly_price(pay_setup, monkeypatch):
    from app.jobs import subscription_check as job
    row = {"id": BIZ, "business_name": "Sharma Traders", "plan": "pro",
           "subscription_status": "trial", "price_version": PRICE_YEARLY,
           "plan_expires_on": (dt.date.today() + dt.timedelta(days=2)).isoformat()}
    db = MagicMock()
    db.table.return_value.select.return_value.execute.return_value = _R([row])
    monkeypatch.setattr(job, "require_db", lambda: db)
    with patch.object(job.whatsapp, "notify_owner", AsyncMock()) as note:
        asyncio.run(job.run())
    msg = note.await_args.args[1]
    assert "Tally Voice at Rs 2,999 a year + GST" in msg and "&v=2026-12vy" in msg    # the list on sale, not the old default


def test_heartbeat_reports_the_yearly_allowance_and_addons(monkeypatch):
    from app.services import license as lic
    for name, val in (("messages_used_this_month", 100), ("active_debtor_count", 120),
                      ("_latest_release", ("2.2.10", False)), ("ensure_license_key", "ASVA-X")):
        monkeypatch.setattr(lic, name, lambda *a, _v=val, **k: _v)
    hb = lic.build_heartbeat(None, {"id": BIZ, "plan": "growth", "plan_expires_on": FUTURE,
                                    "price_version": PRICE_YEARLY, "addon_messages": 1000})
    assert hb["messages_limit"] == 1500 and hb["messages_remaining"] == 2400
    assert hb["price"] == 10999 and hb["price_version"] == PRICE_YEARLY


# ── buying add-ons ──────────────────────────────────────────────────────────
def test_ops_addon_adds_packs_atomically(monkeypatch):
    from app.routers import ops
    monkeypatch.setattr(settings, "admin_api_key", "opskey")
    db = FakeDB(biz(), {"addon_messages": 2000, "expires_on": FUTURE})
    monkeypatch.setattr(ops, "require_db", lambda: db)
    bad = client.post("/ops/addon", json={"admin_key": "no", "business_id": BIZ})
    assert bad.status_code == 401
    assert client.post("/ops/addon", json={"admin_key": "opskey", "business_id": "x"}).status_code == 400
    assert client.post("/ops/addon", json={"admin_key": "opskey", "business_id": BIZ,
                                           "packs": 0}).status_code == 400
    ok = client.post("/ops/addon", json={"admin_key": "opskey", "business_id": BIZ, "packs": 2})
    assert ok.json()["addon_messages"] == 2000
    assert db.rpcs == [("add_message_addon", {"p_business_id": BIZ, "p_messages": 1000})]     # 2 packs of 500
    db.rpcs.clear()
    client.post("/ops/addon", json={"admin_key": "opskey", "business_id": BIZ, "item": "messages_2000"})
    assert db.rpcs == [("add_message_addon", {"p_business_id": BIZ, "p_messages": 2000})]
