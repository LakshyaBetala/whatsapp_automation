"""Festival days a new shop starts with as no-reminder days (blackout_dates).

Nobody wants a payment reminder on Diwali. The owner sees these in Settings
and can remove any of them; bills still go out on these days, only reminders
wait.

Dates from the Government of India holiday lists (DoPT OM of 3 July 2025 for
2026, OM of 16 July 2026 for 2027). Both Eids follow the moon and can move by a
day. shortcut: a fixed list; add the next year's dates each July, when DoPT
publishes them.
"""
from __future__ import annotations

from datetime import date
from typing import Optional

FESTIVALS = {
    "2026-11-08": "Diwali",
    "2027-01-15": "Pongal",
    "2027-03-10": "Id-ul-Fitr",
    "2027-03-23": "Holi",
    "2027-05-17": "Id-ul-Zuha (Bakrid)",
    "2027-10-29": "Diwali",
}


def upcoming(today: Optional[date] = None) -> list[str]:
    """The festival dates from today on, for a new shop's blackout_dates."""
    today = today or date.today()
    return sorted(d for d in FESTIVALS if d >= today.isoformat())
