"""Reminders describe each bill against its DUE date, not its age.

"Rs 18,400 outstanding (3 days)" on day 3 of a 30-day credit period reads as
late to a buyer who is not. A bill before its due date says when it is due;
on the day it says due today; only after it says outstanding, N days overdue.
"""
import asyncio
import sys
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

sys.modules.setdefault("weasyprint", MagicMock())

from app.services import bot
from app.services.templates import due_status

TODAY = date.today()


def _text(due_in: int, lang: str = "english", n_bills: int = 1) -> str:
    inv = (TODAY - timedelta(days=10)).isoformat()
    bills = [{"id": f"b{i}", "invoice_number": f"INV{i}", "outstanding": 18400,
              "invoice_date": inv, "due_date": (TODAY + timedelta(days=due_in)).isoformat()}
             for i in range(n_bills)]
    biz = {"id": "biz1", "business_name": "ACME TRADERS", "plan": "pro", "upi_vpa": "acme@ybl",
           "msg_language": lang,
           "reminder_batches": [{"name": "B", "lang": lang, "upi": "", "hour": 11, "disc": 0}]}
    entry = {"client": {"id": "c1", "name": "Ramesh", "whatsapp_number": "919812345678",
                        "language": "hi", "reminder_batch": 0},
             "total": Decimal(18400 * n_bills), "bills": bills}
    return asyncio.run(bot._send_consolidated_reminder(biz, entry, dry_run=True))


def test_not_yet_due_is_a_heads_up_not_a_dues_notice():
    due = TODAY + timedelta(days=20)
    txt = _text(20)
    assert f"due {due.day} " in txt and "outstanding" not in txt and "overdue" not in txt


def test_due_today_and_overdue():
    assert "due today" in _text(0) and "outstanding" not in _text(0)
    late = _text(-12)
    assert "outstanding (12 days overdue)" in late


def test_hinglish_and_several_bills():
    assert "tak due hai" in _text(5, "hinglish")
    assert "(12 din se overdue)" in _text(-12, "hinglish")
    many = _text(-1, n_bills=2)
    assert many.count("(1 day overdue)") == 2


@pytest.mark.parametrize("bill,expected", [
    ({"due_date": "2026-11-20"}, "due 20 Nov"),
    ({"due_date": "2026-11-05"}, "due today"),
    ({"due_date": "2026-11-04"}, "1 day overdue"),
    ({"invoice_date": "2026-10-06"}, "30 days overdue"),      # no due date: due on the invoice date
    ({"due_date": "garbage"}, "due today"),                     # unreadable: never crash a send
])
def test_due_status(bill, expected):
    assert due_status(bill, date(2026, 11, 5)) == expected
