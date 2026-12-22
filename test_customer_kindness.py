"""Two things a shop's customer should never have to put up with.

1. A reminder for Rs 3 of rounding or TDS left in Tally. Below
   settings.min_reminder_amount the sweep stays silent (the owner can still
   send one by hand).
2. Having to type PAID after paying by cash or cheque. The pay page has an
   "I have already paid" button with exactly the effect of replying PAID:
   reminders pause for the grace days and the owner is told to check. One tap
   only rings the owner once; a link without a customer, a forged link, or a
   customer of another shop does nothing.
"""
import asyncio
import sys
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from fastapi.testclient import TestClient

from app.main import app
from app.routers import pay as pay_router
from app.services import upi
from test_sweep_consolidated import FakeDB as SweepDB

client = TestClient(app)
BIZ, CUST = "11111111-2222-3333-4444-555555555555", "66666666-7777-8888-9999-000000000000"


# ── 1. small leftovers ─────────────────────────────────────────────────────
def _sweep(monkeypatch, outstanding: float) -> list:
    from app.jobs import reminder_sweep as rs
    from app.services import bot as bot_svc
    today = date.today()
    cl = {"id": "c1", "name": "Round Off Traders", "whatsapp_number": "919812345678",
          "language": "hi", "reminders_enabled": True, "credit_days": 30, "reminder_batch": None,
          "reminder_anchor": None, "created_at": (today - timedelta(days=40)).isoformat()}
    bills = [{"id": "b1", "invoice_number": "S-1", "amount": 18400.0, "outstanding": outstanding,
              "status": "overdue", "due_date": (today - timedelta(days=10)).isoformat(),
              "invoice_date": (today - timedelta(days=40)).isoformat(),
              "business_id": "biz1", "client_id": "c1", "clients": cl}]
    biz = {"id": "biz1", "business_name": "TEST CO", "whatsapp_number": "919444294894",
           "plan": "pro", "blackout_dates": [], "reminders_enabled": True, "upi_vpa": "t@ok",
           "reminder_cadence": None, "weekly_off_day": None, "reminder_style": None,
           "reminder_custom_line": None, "reminder_hour": 0, "msg_language": "english",
           "discount_pct": 0, "overdue_repeat_days": 7, "overdue_max_repeats": 3,
           "plan_expires_on": None, "reminder_batches": None, "last_seen": today.isoformat()}
    fake = SweepDB({"businesses": [biz], "bills": bills, "messages": [],
                    "sweep_runs": [{"run_hour": 0}]})
    monkeypatch.setattr(rs, "require_db", lambda: fake)
    monkeypatch.setattr(rs.settings, "send_gap_min_s", 0.0)
    monkeypatch.setattr(rs.settings, "send_gap_max_s", 0.0)
    sends = []

    async def fake_send(b, entry):
        sends.append(entry)
        return True, "sent"
    monkeypatch.setattr(bot_svc, "_send_consolidated_reminder", fake_send)
    asyncio.run(rs.run())
    return sends


def test_no_automatic_reminder_for_a_rounding_leftover(monkeypatch):
    assert _sweep(monkeypatch, 3.0) == []
    assert len(_sweep(monkeypatch, 18400.0)) == 1


# ── 2. "I have already paid" ───────────────────────────────────────────────
class DB:
    def __init__(self, client_biz=BIZ, held=False):
        self.client_biz, self.held, self.promises = client_biz, held, []

    def table(self, name):
        db = self

        class Q:
            def __init__(self): self.f, self.row = {}, None
            def select(self, *a, **k): return self
            def eq(self, c, v): self.f[c] = v; return self
            def in_(self, *a): return self
            def gt(self, *a): return self
            def limit(self, *a): return self
            def update(self, *a): return self
            def insert(self, row): self.row = row; return self

            def execute(self):
                if name == "payment_promises" and self.row is not None:
                    db.promises.append(self.row)
                    return MagicMock(data=[self.row])
                if name == "payment_promises":
                    return MagicMock(data=[{"business_id": BIZ, "client_id": CUST}] if db.held else [])
                if name == "clients":
                    ok = self.f.get("business_id") == db.client_biz
                    return MagicMock(data=[{"name": "Ramesh Traders"}] if ok else [])
                return MagicMock(data=[])
        return Q()


def _tap(db, token):
    note = AsyncMock()
    with patch.object(pay_router, "get_client", return_value=db), \
         patch.object(pay_router.whatsapp, "notify_owner", note):
        r = client.post(f"/pay/{token}/paid")
    return r.json(), note


def test_already_paid_pauses_and_tells_the_owner_once():
    token = upi.pay_token(BIZ, Decimal("18400"), CUST)
    db = DB()
    out, note = _tap(db, token)
    assert out == {"ok": True}
    (row,) = db.promises
    assert row["kind"] == "paid_claim" and row["source"] == "pay_page" and row["client_id"] == CUST
    assert "Ramesh Traders" in note.await_args.args[1] and "CHASE" in note.await_args.args[1]
    out, note = _tap(DB(held=True), token)                     # second tap during the hold
    assert out == {"ok": True}
    note.assert_not_awaited()


@pytest.mark.parametrize("token,db", [
    (upi.pay_token(BIZ, Decimal("18400")), DB()),                       # no customer in the link
    ("garbage", DB()),                                                  # forged
    (upi.pay_token(BIZ, Decimal("18400"), CUST), DB(client_biz="x")),   # customer of another shop
])
def test_already_paid_refuses_what_it_cannot_tie_to_a_customer(token, db):
    out, note = _tap(db, token)
    assert out == {"ok": False} and db.promises == []
    note.assert_not_awaited()


# ── 3. "I will pay on this date" ───────────────────────────────────────────
def _later(db, token, d):
    note = AsyncMock()
    with patch.object(pay_router, "get_client", return_value=db), \
         patch.object(pay_router.whatsapp, "notify_owner", note):
        r = client.post(f"/pay/{token}/later", params={"d": d})
    return r.json(), note


def test_picking_a_date_is_a_promise_until_that_day():
    token = upi.pay_token(BIZ, Decimal("18400"), CUST)
    lo, hi = pay_router._later_window()
    when = lo + timedelta(days=4)
    db = DB()
    out, note = _later(db, token, when.isoformat())
    assert out == {"ok": True}
    (row,) = db.promises
    assert row["kind"] == "promise" and row["promise_date"] == when.isoformat()
    assert row["hold_until"][:10] >= when.isoformat()          # held through that day
    assert f"{when.day} " in note.await_args.args[1] and "CHASE" in note.await_args.args[1]


@pytest.mark.parametrize("offset", ["today", "past", "too_far", "junk"])
def test_only_tomorrow_to_the_max_hold_is_accepted(offset):
    lo, hi = pay_router._later_window()
    d = {"today": (lo - timedelta(days=1)).isoformat(), "past": "2020-01-01",
         "too_far": (hi + timedelta(days=1)).isoformat(), "junk": "next week"}[offset]
    db = DB()
    out, note = _later(db, upi.pay_token(BIZ, Decimal("18400"), CUST), d)
    assert out == {"ok": False} and db.promises == []
    note.assert_not_awaited()


def test_the_button_shows_only_on_a_customer_link():
    biz = {"business_name": "Gupta Electricals", "upi_vpa": "gupta@ybl"}

    class PageDB(DB):
        def table(self, name):
            q = super().table(name)
            if name == "businesses":
                q.execute = lambda: MagicMock(data=[biz])
            return q
    with patch.object(pay_router, "get_client", return_value=PageDB()), \
         patch.object(pay_router, "_log_event", lambda *a, **k: None):
        with_cust = client.get(f"/pay/{upi.pay_token(BIZ, Decimal('18400'), CUST)}").text
        without = client.get(f"/pay/{upi.pay_token(BIZ, Decimal('18400'))}").text
    assert "I have already paid" in with_cust and "I have already paid" not in without
    lo, hi = pay_router._later_window()
    assert f'min="{lo.isoformat()}" max="{hi.isoformat()}"' in with_cust
    assert "Pick a date" not in without


def test_the_amount_is_not_right_is_a_dispute_the_owner_hears_now(monkeypatch):
    """22 Dec: a disputed bill is the slowest bill; the pay page lets the customer say so in one tap."""
    from app.services import replies
    monkeypatch.setattr(replies, "require_db", lambda: object())
    db, note = DB(), AsyncMock()
    tok = upi.pay_token(BIZ, Decimal("18400"), CUST)
    with patch.object(pay_router, "get_client", return_value=db), \
         patch.object(pay_router.whatsapp, "notify_owner", note):
        r = client.post(f"/pay/{tok}/wrong?why=  rate  was 90 not 120 <b>")
    assert r.json() == {"ok": True}
    assert db.promises[0]["kind"] == "dispute" and "rate was 90 not 120" in db.promises[0]["raw_text"]
    msg = note.await_args.args[1]
    assert "Ramesh Traders says the amount on your pay link is not right" in msg and "CHASE Ramesh Traders" in msg
