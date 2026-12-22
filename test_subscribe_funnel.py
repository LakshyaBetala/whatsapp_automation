"""Trial -> paid, the step every new customer goes through.

What must hold: marking a shop paid ends its trial (a yearly shop left on
'trial' would keep the 500-message trial cap and later be told its "free trial
ends"); a yearly-price shop is renewed for a year by default; every signup path
gives the 14-day trial the website promises; the pay page names the plan and
period being paid for.
"""
import datetime as dt
import sys
from unittest.mock import MagicMock

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.models import PRICE_YEARLY
from app.routers import businesses as biz_router
from app.routers import license as lic_router

client = TestClient(app)
BIZ = "11111111-2222-3333-4444-555555555555"


class DB:
    def __init__(self, row=None):
        self.row, self.updates, self.inserts = row, [], []

    def table(self, name):
        db = self

        class Q:
            def __init__(self): self.patch = self.new = None
            def select(self, *a, **k): return self
            def eq(self, *a): return self
            def order(self, *a, **k): return self
            def limit(self, *a): return self
            def update(self, patch): self.patch = patch; return self
            def insert(self, row): self.new = row; return self

            def execute(self):
                if self.patch is not None:
                    db.updates.append((name, self.patch))
                    return MagicMock(data=[{"id": BIZ}])
                if self.new is not None:
                    db.inserts.append((name, self.new))
                    return MagicMock(data=[{"id": BIZ, **self.new}])
                return MagicMock(data=[db.row] if db.row else [])
        return Q()


@pytest.fixture(autouse=True)
def ops_key(monkeypatch):
    monkeypatch.setattr(settings, "admin_api_key", "opskey")
    monkeypatch.setattr(lic_router.lic, "build_heartbeat", lambda db, b: {"plan": b.get("plan")})


def _renew(row, **body):
    db = DB(row)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(lic_router, "require_db", lambda: db)
        r = client.post("/license/renew", json={"admin_key": "opskey", "business_id": BIZ, **body})
    assert r.status_code == 200, r.text
    return db.updates[0][1]


def test_paying_ends_the_trial():
    patch = _renew({"id": BIZ, "plan": "pro", "plan_expires_on": None, "price_version": "2026-10"})
    assert patch["subscription_status"] == "active"
    assert patch["plan_expires_on"] == (dt.date.today() + dt.timedelta(days=30)).isoformat()


def test_yearly_shop_renews_for_a_year_by_default():
    patch = _renew({"id": BIZ, "plan": "growth", "plan_expires_on": None,
                    "price_version": PRICE_YEARLY})
    assert patch["plan_expires_on"] == (dt.date.today() + dt.timedelta(days=365)).isoformat()
    # an explicit months still wins
    patch = _renew({"id": BIZ, "plan": "growth", "plan_expires_on": None,
                    "price_version": PRICE_YEARLY}, months=1)
    assert patch["plan_expires_on"] == (dt.date.today() + dt.timedelta(days=30)).isoformat()


def test_renew_until_also_ends_the_trial(monkeypatch):
    db = DB()
    monkeypatch.setattr(lic_router, "require_db", lambda: db)
    r = client.post("/license/renew-until", json={"admin_key": "opskey", "business_id": BIZ,
                                                  "until": "2027-11-05"})
    assert r.status_code == 200 and db.updates[0][1]["subscription_status"] == "active"


def test_register_gives_the_14_day_trial(monkeypatch):
    db = DB()
    monkeypatch.setattr(biz_router, "require_db", lambda: db)
    r = client.post("/businesses/register", json={
        "owner_name": "Ramesh", "business_name": "Gupta Electricals",
        "whatsapp_number": "9812345678", "plan": "pro"})
    assert r.status_code == 201, r.text
    row = [r for t, r in db.inserts if t == "businesses"][0]
    assert row["plan_expires_on"] == (dt.date.today()
                                      + dt.timedelta(days=settings.trial_days)).isoformat()
    assert settings.trial_days == 14


def test_pay_page_names_the_plan_and_period(monkeypatch):
    monkeypatch.setattr(settings, "operator_upi_id", "asva@ybl")
    yearly = client.get("/pay", params={"plan": "growth", "v": PRICE_YEARLY}).text
    assert "Voice + ASVA app plan, 1 year" in yearly and "am=10999" in yearly
    assert "1 month" in client.get("/pay", params={"plan": "growth"}).text
