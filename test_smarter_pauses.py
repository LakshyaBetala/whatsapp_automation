"""Smarter pauses (replies.pause_for, promises.track_record).

What must hold: a customer who kept fewer than half of at least 3 earlier
promises or "paid" claims gets a 2-day pause instead of the full one; nobody's
pause ever gets longer; too little history changes nothing; and the owner's
message always states the pause that was actually set.
"""
import asyncio
import datetime as dt
import sys
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from fastapi.testclient import TestClient

from app.main import app
from app.routers import pay as pay_router
from app.services import promises, replies, upi

NOW = dt.datetime.now(dt.timezone.utc)
FULL = NOW + dt.timedelta(days=3)
CLIENT = {"id": "c1", "name": "Ramesh Traders", "business_id": "b1"}


def record(kept, total):
    return lambda db, b, c: (kept, total)


@pytest.mark.parametrize("rec,short", [
    ((1, 4), True),          # kept 1 of 4: short pause
    ((0, 3), True),
    ((2, 4), False),         # half kept: full pause
    ((3, 4), False),
    ((0, 2), False),         # too little history
    ((0, 0), False),
])
def test_who_gets_the_short_pause(monkeypatch, rec, short):
    monkeypatch.setattr(replies, "require_db", lambda: object())
    monkeypatch.setattr(promises, "track_record", record(*rec))
    until, how = replies.pause_for("b1", "c1", FULL, "for 3 days")
    if short:
        assert (until - NOW).days in (1, 2) and how == f"for 2 days only (they kept {rec[0]} of {rec[1]} before)"
    else:
        assert until == FULL and how == "for 3 days"


def test_never_longer_than_the_full_pause(monkeypatch):
    monkeypatch.setattr(replies, "require_db", lambda: object())
    monkeypatch.setattr(promises, "track_record", record(0, 5))
    soon = NOW + dt.timedelta(hours=20)                         # a promise for tomorrow
    assert replies.pause_for("b1", "c1", soon, "till then") == (soon, "till then")


def test_the_owner_is_told_the_pause_that_was_set(monkeypatch):
    held, told = [], []
    monkeypatch.setattr(replies, "require_db", lambda: object())
    monkeypatch.setattr(promises, "track_record", record(1, 4))
    monkeypatch.setattr(replies.promises, "create", lambda db, b, c, **kw: held.append(kw))
    monkeypatch.setattr(replies, "_queue_payment", lambda *a, **k: False)

    async def notify(bid, text, **k):
        told.append(text)
    monkeypatch.setattr(replies.whatsapp, "notify_owner", notify)
    asyncio.run(replies.capture_reply(CLIENT, "PAID"))
    assert (held[0]["hold_until"] - NOW).days in (1, 2)
    assert "PAUSED their reminders for 2 days only (they kept 1 of 4 before)" in told[0]
    monkeypatch.setattr(promises, "track_record", record(4, 4))
    told.clear()
    asyncio.run(replies.capture_reply(CLIENT, "PAID"))
    assert f"PAUSED their reminders for {replies.settings.promise_grace_days} days" in told[0]


def test_track_record_counts_only_kept_and_broken():
    rows = [{"status": "kept"}, {"status": "broken"}, {"status": "broken"}]

    class DB:
        def table(self, name):
            class Q:
                def select(self, *a): return self
                def eq(self, *a): return self
                def in_(self, c, v):
                    assert v == ["kept", "broken"]
                    return self
                def execute(self): return MagicMock(data=rows)
            return Q()
    assert promises.track_record(DB(), "b1", "c1") == (1, 3)
    assert promises.track_record(DB(), "b1", None) == (0, 0)


def test_pay_page_button_uses_the_same_rule(monkeypatch):
    from test_customer_kindness import DB as PayDB, BIZ, CUST
    monkeypatch.setattr(replies, "require_db", lambda: object())
    monkeypatch.setattr(promises, "track_record", record(0, 3))
    db, note = PayDB(), AsyncMock()
    with patch.object(pay_router, "get_client", return_value=db), \
         patch.object(pay_router.whatsapp, "notify_owner", note):
        TestClient(app).post(f"/pay/{upi.pay_token(BIZ, Decimal('18400'), CUST)}/paid")
    assert "Reminders paused for 2 days only (they kept 0 of 3 before)" in note.await_args.args[1]
