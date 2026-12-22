"""Quick setup: what is done and what is next, read live from the shop's own data."""
import datetime as dt
import sys
from unittest.mock import MagicMock

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from app.routers import admin, start  # noqa: E402
from app.services import mailer, plans  # noqa: E402
from test_team import DB  # noqa: E402


@pytest.fixture
def shop(monkeypatch):
    db = DB()
    biz = db.t["businesses"][0]
    biz.update(plan="growth", business_name="Test <Shop>", upi_vpa=None, wa_ready=None, wa_checked_at=None)
    db.t["tally_syncs"] = []
    for c in db.t["clients"]:
        c["reminders_enabled"] = False
    monkeypatch.setattr(start, "require_db", lambda: db)
    monkeypatch.setattr(admin, "require_db", lambda: db)
    monkeypatch.setattr(admin, "_biz_by_token", lambda t: dict(biz))
    monkeypatch.setattr(plans.subs, "free_pilot_active", lambda today=None: False)
    return db, biz


def finish(db, biz):
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    biz.update(upi_vpa="shop@ybl", wa_ready=True, wa_checked_at=now)
    db.t["tally_syncs"] = [{"business_id": biz["id"], "synced_at": now}]
    db.t["clients"][0]["reminders_enabled"] = True


def test_new_shop_sees_what_is_left(shop):
    db, biz = shop
    page = start.start_page("tok", "english", 0).body.decode()
    assert "4 steps to go" in page and "Test &lt;Shop&gt;" in page and "<Shop>" not in page
    assert start.left(db, biz) == 4 and "Finish setting up ASVA" in admin._setup_left("tok", "english")


def test_ready_shop_is_not_nagged(shop):
    db, biz = shop
    finish(db, biz)
    page = start.start_page("tok", "english", 0).body.decode()
    assert "Your shop is ready" in page and "location.reload" not in page
    assert start.left(db, biz) == 0 and admin._setup_left("tok", "english") == ""


def test_whatsapp_not_checked_lately_is_not_called_broken_but_a_dropped_one_is(shop):
    db, biz = shop
    finish(db, biz)
    biz["wa_checked_at"] = "2026-01-01T00:00:00+00:00"
    assert start.left(db, biz) == 0
    biz.update(wa_ready=False, wa_checked_at=dt.datetime.now(dt.timezone.utc).isoformat())
    assert start.left(db, biz) == 1


def test_email_plan_asks_for_addresses_not_whatsapp(shop, monkeypatch):
    db, biz = shop
    monkeypatch.setattr(plans, "mail_only", lambda d, ids: {biz["id"]})
    monkeypatch.setattr(mailer, "emails_for", lambda d, ids: {})
    keys = [s["key"] for s in start.steps(db, biz, "tok")]
    assert "mail" in keys and "wa" not in keys


def test_phone_view_has_no_code_to_scan(shop):
    db, biz = shop
    assert "phone" not in [s["key"] for s in start.steps(db, biz, "tok", 1)]


def test_a_database_fault_never_breaks_today(shop, monkeypatch):
    monkeypatch.setattr(admin, "_all_parties", lambda *a: 1 / 0)
    assert start.left(*shop) == 0


def test_setup_always_has_a_way_back(shop):
    assert 'href="/admin?token=tok&amp;lang=english" aria-label="Back to ASVA"' in start.start_page("tok", "english", 0).body.decode()
    assert 'href="/m" aria-label="Back to ASVA"' in start.start_page("tok", "english", 1).body.decode()
