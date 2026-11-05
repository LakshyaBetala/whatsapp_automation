"""When a dispute's pause ends (promise_followup).

What must hold: a dispute is closed 'cancelled', never 'kept' or 'broken', so
it never moves the customer's reliability grade; the owner hears that reminders
resumed only if the customer still owes; nothing is ever sent to the customer.
"""
import asyncio
import sys
from unittest.mock import MagicMock

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from app.jobs import promise_followup as pf


class NoDB:
    def table(self, name):
        raise RuntimeError("not needed")


@pytest.mark.parametrize("still_owes", [True, False])
def test_dispute_closes_cancelled_and_resumes_quietly(monkeypatch, still_owes):
    marks, told = [], []
    monkeypatch.setattr(pf.settings, "enable_promise_capture", True)
    monkeypatch.setattr(pf, "require_db", lambda: NoDB())
    monkeypatch.setattr(pf.promises, "due_followups", lambda db: [
        {"id": "p1", "business_id": "b1", "client_id": "c1", "kind": "dispute"}])
    monkeypatch.setattr(pf.promises, "mark", lambda db, pid, status, **k: marks.append(status))
    monkeypatch.setattr(pf, "_has_open_bills", lambda *a: still_owes)
    monkeypatch.setattr(pf, "_client_name", lambda *a: "Ramesh Traders")

    async def notify(bid, text, **k):
        told.append((bid, text))
    monkeypatch.setattr(pf.whatsapp, "notify_owner", notify)
    asyncio.run(pf.run())
    assert marks == ["cancelled"]
    if still_owes:
        (bid, text), = told
        assert bid == "b1" and "dispute" in text and "resumed" in text
    else:
        assert told == []
