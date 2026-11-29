"""Is a stored series up to date? A series is current until the next period should have been published (no I/O)."""

from __future__ import annotations

from datetime import date

PERIOD_DAYS = {"H": 4, "D": 5, "B": 5, "W": 10, "SM": 20, "M": 31, "Q": 92, "S": 184, "A": 366}  # daily: weekends
GRACE_DAYS = 10


def is_current(last: date, freq: str, lag_days: int, today: date) -> bool:
    """`last` is the end of the newest stored period; the source publishes `lag_days` after a period ends."""
    return (today - last).days <= PERIOD_DAYS.get(freq, 31) + max(lag_days, 0) + GRACE_DAYS
