"""New shops start with festival no-reminder days; the Monday digest names the
parties too small to remind.

What must hold: every festival date is real ISO and only future ones are
pre-filled; both signup paths fill blackout_dates; the digest note lists the
parties under settings.min_reminder_amount (biggest first, three named, the
rest counted) and says nothing when there are none.
"""
import sys
from datetime import date
from unittest.mock import MagicMock

sys.modules.setdefault("weasyprint", MagicMock())

from fastapi.testclient import TestClient

from app.jobs import eod_digest
from app.main import app
from app.routers import businesses as biz_router
from app.services import festivals
from app.services import license as lic
from test_subscribe_funnel import DB as SignupDB


def test_festival_dates_are_real_and_only_future_ones_are_used():
    for d, name in festivals.FESTIVALS.items():
        assert date.fromisoformat(d) and name
    assert {"Diwali", "Holi", "Pongal"} <= set(festivals.FESTIVALS.values())
    assert any("Id-ul" in n for n in festivals.FESTIVALS.values())
    assert festivals.upcoming(date(2026, 11, 5))[0] == "2026-11-08"
    assert "2026-11-08" not in festivals.upcoming(date(2026, 11, 9))
    assert festivals.upcoming(date(2030, 1, 1)) == []


def test_both_signup_paths_pre_fill_the_festivals(monkeypatch):
    db = SignupDB()
    monkeypatch.setattr(lic, "generate_agent_token", lambda: "tok")
    lic.create_business(db, owner_name="Ramesh", whatsapp_number="9812345678",
                        months=0, today=date(2026, 11, 5))
    row = [r for t, r in db.inserts if t == "businesses"][0]
    assert row["blackout_dates"] == festivals.upcoming(date(2026, 11, 5))

    db2 = SignupDB()
    monkeypatch.setattr(biz_router, "require_db", lambda: db2)
    r = TestClient(app).post("/businesses/register", json={
        "owner_name": "Ramesh", "business_name": "Gupta Electricals",
        "whatsapp_number": "9812345679", "plan": "pro"})
    assert r.status_code == 201, r.text
    row2 = [r for t, r in db2.inserts if t == "businesses"][0]
    assert row2["blackout_dates"] == festivals.upcoming()


class BillsDB:
    def __init__(self, rows):
        self.rows = rows

    def table(self, name):
        rows = self.rows

        class Q:
            def select(self, *a, **k): return self
            def eq(self, *a): return self
            def in_(self, *a): return self
            def execute(self): return MagicMock(data=rows)
        return Q()


def _bill(cid, name, out):
    return {"client_id": cid, "outstanding": out, "clients": {"name": name}}


def test_digest_names_the_parties_too_small_to_remind():
    rows = [_bill("a", "Sharma Traders", 3), _bill("a", "Sharma Traders", 2),     # Rs 5 in all
            _bill("b", "Big Buyer", 18400), _bill("c", "Gupta & Sons", 45),
            _bill("d", "Mehta Stores", 99), _bill("e", "Rao Agencies", 12)]
    note = eod_digest.small_balance_note(BillsDB(rows), "biz")
    assert "NOT REMINDED (under ₹100 each)" in note
    assert "Mehta Stores ₹99, Gupta & Sons ₹45, Rao Agencies ₹12 and 1 more" in note
    assert "Big Buyer" not in note and "clear it in Tally" in note


def test_digest_says_nothing_when_no_one_is_that_small():
    assert eod_digest.small_balance_note(BillsDB([_bill("b", "Big Buyer", 18400)]), "biz") == ""
    assert eod_digest.small_balance_note(BillsDB([]), "biz") == ""
