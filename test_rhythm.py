"""When a customer usually pays, from their Tally receipts (app/services/rhythm.py).

What must hold: a clear monthly or weekly habit is found and named in plain
words; a scattered or thin history says nothing (a wrong pay day would only make
ASVA look wrong); and "days until" counts to the next pay day correctly,
including a window that wraps over the month end.
"""
import datetime as dt

from app.services import rhythm

TODAY = dt.date(2026, 11, 6)


def _monthly(days, months=8):
    out = []
    for m in range(months):
        y, mo = 2026, 11 - m
        while mo < 1:
            y, mo = y - 1, mo + 12
        out += [dt.date(y, mo, d) for d in days if dt.date(y, mo, d) <= TODAY]
    return out


def test_a_first_week_payer_is_found():
    r = rhythm.find(_monthly([2, 4]), TODAY)
    assert r["kind"] == "month" and r["label"] == "1st to 7th of the month"
    assert r["hits"] == r["of"]


def test_a_monday_payer_is_found():
    mondays = [dt.date(2026, 8, 3) + dt.timedelta(weeks=k) for k in range(13)]
    r = rhythm.find(mondays, TODAY)
    assert r["kind"] == "weekday" and r["label"] == "Mondays"


def test_a_month_end_window_wraps_into_the_next_month():
    dates = []
    for mo in (6, 7, 8, 9, 10):
        dates += [dt.date(2026, mo, 29), dt.date(2026, mo + 1, 2)]
    r = rhythm.find(dates, TODAY)
    assert r["kind"] == "month" and r["label"] == "27th to 2nd of the month"


def test_scattered_or_thin_history_says_nothing():
    scattered = [dt.date(2026, 5, 3), dt.date(2026, 6, 19), dt.date(2026, 7, 11),
                 dt.date(2026, 8, 27), dt.date(2026, 9, 8), dt.date(2026, 10, 22),
                 dt.date(2026, 10, 30)]
    assert rhythm.find(scattered, TODAY) is None
    assert rhythm.find(_monthly([3], months=5), TODAY) is None           # 5 payment days
    two_months = [dt.date(2026, 10, d) for d in (1, 2, 3)] + [dt.date(2026, 9, d) for d in (1, 2, 3)]
    assert rhythm.find(two_months, TODAY) is None                       # 2 months only
    old = [dt.date(2024, mo, 3) for mo in range(1, 13)]
    assert rhythm.find(old, TODAY) is None                              # over a year ago


def test_days_until_the_next_pay_day():
    first_week = {"kind": "month", "start": 1}
    assert rhythm.days_until(first_week, dt.date(2026, 11, 3)) == 0      # inside it
    assert rhythm.days_until(first_week, dt.date(2026, 11, 28)) == 3     # 1 Dec
    assert rhythm.days_until({"kind": "month", "start": 27}, dt.date(2026, 12, 1)) == 0
    assert rhythm.days_until({"kind": "weekday", "weekday": 0}, TODAY) == 3   # Fri -> Mon


def test_a_window_on_the_31st_opens_on_the_1st_in_a_short_month():
    # "31st to 6th": in November (30 days) the 1st is the next day of it
    assert rhythm.days_until({"kind": "month", "start": 31}, dt.date(2026, 11, 29)) == 2


def test_a_reminder_waits_only_for_a_pay_day_two_to_six_days_out():
    monday = {"kind": "weekday", "weekday": 0}
    waits = {d: rhythm.should_wait(monday, TODAY + dt.timedelta(days=d)) for d in range(7)}
    # TODAY is a Friday: Fri 3 days out waits, Sun (1 day) and Mon (0) go
    assert waits == {0: True, 1: True, 2: False, 3: False, 4: True, 5: True, 6: True}
