"""NYSE trading calendar for the live P0 runner (regular sessions 09:30-16:00 New York time).

Source: NYSE Group holiday and early-closings announcements (2024-2028 calendars). Past years are
cross-checked in tests against the SPY daily bars. Extend the tables before 2028: any date outside them
raises, so the runner stops with an alert instead of trading on a guessed calendar.
"""
from __future__ import annotations

import pandas as pd

HOLIDAYS = {
    2024: ["01-01", "01-15", "02-19", "03-29", "05-27", "06-19", "07-04", "09-02", "11-28", "12-25"],
    2025: ["01-01", "01-09", "01-20", "02-17", "04-18", "05-26", "06-19", "07-04", "09-01", "11-27", "12-25"],
    2026: ["01-01", "01-19", "02-16", "04-03", "05-25", "06-19", "07-03", "09-07", "11-26", "12-25"],
    2027: ["01-01", "01-18", "02-15", "03-26", "05-31", "06-18", "07-05", "09-06", "11-25", "12-24"],
}
EARLY_CLOSES = {           # 13:00 close; the research minute panels contain none of these sessions
    2024: ["07-03", "11-29", "12-24"],
    2025: ["07-03", "11-28", "12-24"],
    2026: ["11-27", "12-24"],
    2027: ["11-26"],
}
_HOL = {pd.Timestamp(f"{y}-{d}") for y, ds in HOLIDAYS.items() for d in ds}
_EARLY = {pd.Timestamp(f"{y}-{d}") for y, ds in EARLY_CLOSES.items() for d in ds}


def _day(d) -> pd.Timestamp:
    d = pd.Timestamp(d)
    if d.tzinfo is not None:
        d = d.tz_localize(None)
    d = d.normalize()
    if d.year not in HOLIDAYS:
        raise ValueError(f"NYSE calendar has no data for {d.year}: extend bot/nyse.py")
    return d


def is_session(d) -> bool:
    d = _day(d)
    return d.weekday() < 5 and d not in _HOL


def is_early_close(d) -> bool:
    return _day(d) in _EARLY


def sessions(start, end) -> list[pd.Timestamp]:
    return [d for d in pd.date_range(_day(start), _day(end), freq="D") if is_session(d)]


def previous_session(d) -> pd.Timestamp:
    d = _day(d) - pd.Timedelta(days=1)
    while not is_session(d):
        d -= pd.Timedelta(days=1)
    return d


def next_session(d) -> pd.Timestamp:
    """First session on or after d."""
    d = _day(d)
    while not is_session(d):
        d += pd.Timedelta(days=1)
    return d
