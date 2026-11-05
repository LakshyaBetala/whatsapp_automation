"""When each customer usually pays, read from their own receipts in Tally.

The promise record (promises.track_record) needs months of replies before it
says anything. Receipts do not: the agent syncs the whole financial year on the
first run, so a customer's pay day is known the day a shop starts.

Two shapes cover how trade customers settle: a week of the month ("1st to 7th",
after their own customers pay them) and a weekday ("Mondays", the weekly round).
Anything less regular is None. A pattern seen by chance would only make ASVA
look wrong, so the bar is high: 6+ payment days across 3+ months, 60% of them
inside the pattern.
"""
from __future__ import annotations

import datetime as _dt
from collections import Counter

MIN_DAYS = 6          # distinct payment days in the last year
MIN_MONTHS = 3
SHARE = 0.6
SPAN = 7              # a "week of the month" window, in days
LOOKBACK = 365
_WEEKDAYS = ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays",
             "Saturdays", "Sundays"]


def _nth(d: int) -> str:
    return f"{d}{'th' if 10 <= d % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(d % 10, 'th')}"


def _month_window(start: int) -> set[int]:
    # days of the month, wrapping 31 -> 1 so "28th to 3rd" is one window
    return {(start - 1 + k) % 31 + 1 for k in range(SPAN)}


def find(dates, today: _dt.date) -> dict | None:
    """The customer's pay pattern from receipt dates, or None.

    {"kind": "month", "start": 1, "label": "1st to 7th of the month", "hits", "of"}
    {"kind": "weekday", "weekday": 0, "label": "Mondays", "hits", "of"}
    """
    days = sorted({d for d in dates if d and 0 <= (today - d).days <= LOOKBACK})
    if len(days) < MIN_DAYS or len({(d.year, d.month) for d in days}) < MIN_MONTHS:
        return None
    n = len(days)
    m_start, m_hits = max(((s, sum(d.day in _month_window(s) for d in days))
                           for s in range(1, 32)), key=lambda x: x[1])
    wd, wd_hits = Counter(d.weekday() for d in days).most_common(1)[0]
    best = None
    if m_hits >= SHARE * n:
        end = (m_start + SPAN - 2) % 31 + 1
        best = {"kind": "month", "start": m_start, "hits": m_hits, "of": n,
                "label": f"{_nth(m_start)} to {_nth(end)} of the month"}
    if wd_hits >= SHARE * n and (best is None or wd_hits > m_hits):
        best = {"kind": "weekday", "weekday": wd, "hits": wd_hits, "of": n,
                "label": _WEEKDAYS[wd]}
    return best


def days_until(r: dict, today: _dt.date) -> int:
    """Days from today to the pattern's next pay day; 0 while inside it."""
    if r["kind"] == "weekday":
        return (r["weekday"] - today.weekday()) % 7
    if today.day in _month_window(r["start"]):
        return 0
    for k in range(1, 32):
        if (today + _dt.timedelta(days=k)).day == r["start"]:
            return k
    return 0                     # start is 31st in a short month: treat as now


def for_client(db, business_id: str, client_id: str, today: _dt.date) -> dict | None:
    """find() over one party's receipts. Tolerant: None on any read error."""
    since = (today - _dt.timedelta(days=LOOKBACK)).isoformat()
    try:
        rows = (db.table("tally_receipts").select("receipt_date")
                .eq("business_id", business_id).eq("client_id", client_id)
                .gte("receipt_date", since).limit(2000).execute()).data or []
        dates = [_dt.date.fromisoformat(str(r["receipt_date"])[:10]) for r in rows
                 if r.get("receipt_date")]
    except Exception:
        return None
    return find(dates, today)
