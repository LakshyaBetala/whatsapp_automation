"""Did money follow the promise? (promise_followup, promises.at_risk, the morning list)

What must hold: a promise is kept when receipts from the promise day to a day
after its deadline cover it, even if other bills are still open (a distributor's
customer always has some); a receipt posted a day late still turns it kept;
money from before the promise does not count; and the owner's morning message
names only the customers whose promises are usually broken. Nothing here is
ever sent to a customer.
"""
import asyncio
import copy
import datetime as dt
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from app.jobs import promise_followup as pf
from app.jobs import reminder_checkpoint as rc
from app.services import promises


class Q:
    def __init__(self, db, name):
        self.db, self.name, self.f, self.patch = db, name, [], None

    def select(self, *a, **k): return self
    def limit(self, *a): return self
    def eq(self, c, v): self.f.append(lambda r: str(r.get(c)) == str(v)); return self
    def in_(self, c, vs): vs = [str(x) for x in vs]; self.f.append(lambda r: str(r.get(c)) in vs); return self
    def gte(self, c, v): self.f.append(lambda r: str(r.get(c) or "") >= str(v)); return self
    def lte(self, c, v): self.f.append(lambda r: str(r.get(c) or "") <= str(v)); return self
    def gt(self, c, v): self.f.append(lambda r: str(r.get(c) or "") > str(v)); return self
    def is_(self, c, v): self.f.append(lambda r: r.get(c) is None); return self
    def update(self, patch): self.patch = patch; return self

    def execute(self):
        rows = [r for r in self.db.t.get(self.name, []) if all(f(r) for f in self.f)]
        if self.patch is not None:
            for r in rows:
                r.update(self.patch)
        return MagicMock(data=copy.deepcopy(rows))


class DB:
    def __init__(self, **tables):
        self.t = tables

    def table(self, name):
        return Q(self, name)


TODAY = dt.date(2026, 11, 20)
OPEN_BILL = {"business_id": "b1", "client_id": "c1", "status": "overdue", "id": "x"}


def promise(**kw):
    p = {"id": "p1", "business_id": "b1", "client_id": "c1", "kind": "promise", "status": "open",
         "amount": 10000, "promise_date": "2026-11-18", "created_at": "2026-11-10T09:00:00+00:00",
         "hold_until": "2026-11-18T18:29:00+00:00", "followup_sent_at": None}
    p.update(kw)
    return p


def receipt(amount, day):
    return {"business_id": "b1", "client_id": "c1", "amount": amount, "receipt_date": day}


# ── the outcome rule ───────────────────────────────────────────────────────
@pytest.mark.parametrize("receipts,expected", [
    ([receipt(10000, "2026-11-17")], True),                        # paid in time, other bills open
    ([receipt(10000, "2026-11-19")], True),                        # posted a day late
    ([receipt(6000, "2026-11-12"), receipt(4000, "2026-11-18")], True),
    ([receipt(4000, "2026-11-18")], False),                        # part of what was promised
    ([receipt(10000, "2026-11-05")], False),                       # paid before the promise
    ([receipt(10000, "2026-11-25")], False),                       # far too late
    ([], False),
])
def test_kept_means_the_money_came(receipts, expected):
    db = DB(bills=[OPEN_BILL], tally_receipts=receipts)
    assert pf._kept(db, promise()) is expected


def test_no_amount_named_means_any_payment_counts():
    db = DB(bills=[OPEN_BILL], tally_receipts=[receipt(500, "2026-11-15")])
    assert pf._kept(db, promise(amount=None)) is True


def test_everything_cleared_is_kept():
    assert pf._kept(DB(bills=[], tally_receipts=[]), promise()) is True


# ── the job ────────────────────────────────────────────────────────────────
def _run(monkeypatch, db):
    told = []

    async def notify(bid, text, **k):
        told.append(text)
    monkeypatch.setattr(pf.settings, "enable_promise_capture", True)
    monkeypatch.setattr(pf, "require_db", lambda: db)
    monkeypatch.setattr(pf.whatsapp, "notify_owner", notify)
    monkeypatch.setattr(pf, "_client_name", lambda *a: "Ramesh Traders")
    asyncio.run(pf.run())
    return told


def _past_promise(**kw):
    """A promise whose deadline passed two days ago (the job only looks at those)."""
    d = dt.date.today()
    return promise(created_at=(d - dt.timedelta(days=10)).isoformat() + "T09:00:00+00:00",
                   promise_date=(d - dt.timedelta(days=2)).isoformat(),
                   hold_until=(d - dt.timedelta(days=2)).isoformat() + "T18:29:00+00:00", **kw)


def _days_ago(n):
    return (dt.date.today() - dt.timedelta(days=n)).isoformat()


def test_a_kept_promise_with_other_bills_open_is_kept_quietly(monkeypatch):
    db = DB(payment_promises=[_past_promise()], bills=[OPEN_BILL],
            tally_receipts=[receipt(10000, _days_ago(3))], businesses=[])
    assert _run(monkeypatch, db) == []
    assert db.t["payment_promises"][0]["status"] == "kept"


def test_a_late_receipt_turns_a_broken_promise_kept(monkeypatch):
    recent = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat()
    db = DB(payment_promises=[_past_promise(status="broken", followup_sent_at=recent)],
            bills=[OPEN_BILL], tally_receipts=[receipt(10000, _days_ago(1))], businesses=[])
    _run(monkeypatch, db)
    assert db.t["payment_promises"][0]["status"] == "kept"


def test_a_truly_broken_promise_still_tells_the_owner(monkeypatch):
    db = DB(payment_promises=[_past_promise()], bills=[OPEN_BILL], tally_receipts=[], businesses=[])
    told = _run(monkeypatch, db)
    assert db.t["payment_promises"][0]["status"] == "broken" and "still unpaid" in told[0]


# ── the morning list ───────────────────────────────────────────────────────
def _history(cid, kept, broken):
    return ([{"business_id": "b1", "client_id": cid, "status": "kept", "kind": "promise"}] * kept
            + [{"business_id": "b1", "client_id": cid, "status": "broken", "kind": "promise"}] * broken)


def _due(cid, amount, day):
    return {"business_id": "b1", "client_id": cid, "status": "open", "kind": "promise",
            "amount": amount, "promise_date": day}


def test_only_customers_who_usually_break_promises_are_named():
    db = DB(payment_promises=(
        _history("gupta", 1, 3) + [_due("gupta", 40000, TODAY.isoformat())]          # 1 of 4: named
        + _history("sharma", 3, 1) + [_due("sharma", 9000, TODAY.isoformat())]       # keeps them
        + _history("new", 0, 1) + [_due("new", 5000, TODAY.isoformat())]             # too little history
        + _history("later", 0, 3) + [_due("later", 7000, "2026-11-25")]),            # not due yet
        clients=[{"id": "gupta", "name": "Gupta Electricals"}])
    lines = rc._at_risk_lines(db, "b1", TODAY)
    assert lines == ["Promises due that may not come (worth a call):",
                     "- Gupta Electricals ₹40,000, promised for today (kept 1 of 4 before)"]


def test_the_morning_message_carries_the_calls():
    items = [{"id": "c9", "name": "Mehta Stores", "amount": 1500.0, "days": 40}]
    msg = rc._message(items, ["Promises due that may not come (worth a call):", "- Gupta"])
    assert msg.index("Reply OK") < msg.index("worth a call")
    assert "worth a call" not in rc._message(items)
