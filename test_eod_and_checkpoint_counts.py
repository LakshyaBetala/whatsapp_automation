"""20 Dec 2026, RISHAB TRADING: the evening digest said 10 bills on a day Tally had 5, and the morning checkpoint
said "I plan to remind" far more parties than the sweep then sent. Both now count what really happens."""
import asyncio
import datetime as dt
import sys
from unittest.mock import MagicMock

sys.modules.setdefault("weasyprint", MagicMock())

from app.jobs import eod_digest, reminder_checkpoint, reminder_sweep


def test_a_bill_synced_twice_is_one_bill():
    rows = []
    for i, amt in enumerate([1200.0, 560.0, 9800.0, 300.0, 4410.0]):
        rows.append({"amount": amt, "client_id": f"c{i}", "invoice_number": f"2627RTC028{i}",
                     "tally_voucher_number": f"2627RTC028{i}"})
        rows.append({"amount": amt, "client_id": f"c{i}", "invoice_number": f"2627RTC028{i}",
                     "tally_voucher_number": f"TB-c{i}-2627RTC028{i}"})
    assert len(eod_digest.todays_bills(rows)) == 5


def test_a_bill_only_the_snapshot_knows_still_counts_and_lumps_do_not():
    rows = [{"amount": 700.0, "client_id": "c1", "invoice_number": "R-9", "tally_voucher_number": "TB-c1-R-9"},
            {"amount": 5000.0, "client_id": "c2", "invoice_number": "Balance", "tally_voucher_number": "LB-c2"},
            {"amount": 300.0, "client_id": "c3", "invoice_number": "OB", "tally_voucher_number": "OB-X"}]
    assert [r["invoice_number"] for r in eod_digest.todays_bills(rows)] == ["R-9"]


class _Q:
    def __init__(self, rows): self.rows = rows
    def select(self, *a, **k): return self
    def in_(self, *a): return self
    def eq(self, *a): return self
    def gte(self, *a): return self
    def execute(self): return type("R", (), {"data": self.rows})()


class _DB:
    def __init__(self, bills): self.bills = bills
    def table(self, name): return _Q(self.bills if name == "bills" else [])


def _bill(i, cid, inv, due, out=5000):
    return {"id": f"b{i}", "outstanding": out, "status": "overdue", "invoice_date": inv, "due_date": due,
            "client_id": cid, "clients": {"id": cid, "name": cid.upper(), "whatsapp_number": "919800000000",
                                          "credit_days": 30, "reminder_anchor": "2026-01-01"}}


def test_the_morning_list_is_exactly_who_the_sweep_would_send(monkeypatch):
    today = dt.date(2026, 12, 19)
    sent_points = {("b1", d) for d in range(0, 400)}      # the driving bill of A had today's point already
    async def already(bill_id, day): return (bill_id, day) in sent_points
    monkeypatch.setattr(reminder_sweep, "_already_sent", already)
    monkeypatch.setattr(reminder_sweep, "_last_real_send", lambda *a: {})
    monkeypatch.setattr(reminder_checkpoint.promises, "held_now", lambda db, ids: {"biz": {"c"}})
    from app.services import rhythm, tally_freshness
    monkeypatch.setattr(rhythm, "for_businesses", lambda *a: {})
    monkeypatch.setattr(tally_freshness, "stale_ids", lambda *a: set())
    bills = [_bill(1, "a", "2026-10-01", "2026-10-31"),           # A: driving bill, its point already sent
             _bill(2, "a", "2026-11-12", "2026-12-12"),           #    a later bill reaching a point today
             _bill(3, "b", "2026-11-12", "2026-12-12"),           # B: genuinely due today
             _bill(4, "c", "2026-11-12", "2026-12-12")]           # C: promised to pay: on hold
    biz = {"id": "biz", "plan": "pro", "created_at": "2026-01-01", "reminder_cadence": None}
    got = asyncio.run(reminder_checkpoint._due_parties(_DB(bills), biz, today))
    assert [g["id"] for g in got] == ["b"]


def test_no_morning_list_on_the_weekly_off_day():
    biz = {"id": "biz", "plan": "pro", "weekly_off_day": dt.date(2026, 12, 20).weekday()}
    assert asyncio.run(reminder_checkpoint._due_parties(_DB([]), biz, dt.date(2026, 12, 20))) == []
