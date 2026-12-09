"""NYSE trading calendar for the live P0 runner (regular sessions 09:30-16:00 New York time).

Source: NYSE Group holiday and early-closings announcements (2024-2028 calendars; 2028 read from
nyse.com/markets/hours-calendars on 2026-12-09). Past years are cross-checked in tests against the SPY daily bars.

Years after the official tables (2029 on) are computed from NYSE's standing rules: New Year's Day (not observed when
it falls on a Saturday), Martin Luther King Jr. Day, Washington's Birthday, Good Friday, Memorial Day, Juneteenth,
Independence Day, Labor Day, Thanksgiving and Christmas, with Saturday holidays observed on Friday and Sunday ones on
Monday; early closes (13:00) on the day after Thanksgiving, and on July 3 and December 24 when they fall Monday to
Thursday. tests/test_nyse.py checks that these rules give exactly the official 2024-2028 tables (apart from the one-off
closure of 2025-01-09). Add each new official calendar to the tables when NYSE publishes it: one-off closures can't be
computed. Years before the tables raise.
"""
from __future__ import annotations

from functools import lru_cache

import pandas as pd

HOLIDAYS = {
    2024: ["01-01", "01-15", "02-19", "03-29", "05-27", "06-19", "07-04", "09-02", "11-28", "12-25"],
    2025: ["01-01", "01-09", "01-20", "02-17", "04-18", "05-26", "06-19", "07-04", "09-01", "11-27", "12-25"],
    2026: ["01-01", "01-19", "02-16", "04-03", "05-25", "06-19", "07-03", "09-07", "11-26", "12-25"],
    2027: ["01-01", "01-18", "02-15", "03-26", "05-31", "06-18", "07-05", "09-06", "11-25", "12-24"],
    2028: ["01-17", "02-21", "04-14", "05-29", "06-19", "07-04", "09-04", "11-23", "12-25"],   # Jan 1 is a Saturday
}
EARLY_CLOSES = {           # 13:00 close; the research minute panels contain none of these sessions
    2024: ["07-03", "11-29", "12-24"],
    2025: ["07-03", "11-28", "12-24"],
    2026: ["11-27", "12-24"],
    2027: ["11-26"],
    2028: ["07-03", "11-24"],
}
FIRST_YEAR = min(HOLIDAYS)


def _easter(y: int) -> pd.Timestamp:
    """Western (Gregorian) Easter Sunday: the anonymous Gregorian algorithm (Meeus/Jones/Butcher)."""
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return pd.Timestamp(year=y, month=month, day=day)


def _nth(y: int, month: int, weekday: int, n: int) -> pd.Timestamp:
    first = pd.Timestamp(year=y, month=month, day=1)
    return first + pd.Timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _last(y: int, month: int, weekday: int) -> pd.Timestamp:
    end = pd.Timestamp(year=y, month=month, day=1) + pd.offsets.MonthEnd(0)
    return end - pd.Timedelta(days=(end.weekday() - weekday) % 7)


def _observed(d: pd.Timestamp) -> pd.Timestamp:
    return d - pd.Timedelta(days=1) if d.weekday() == 5 else d + pd.Timedelta(days=1) if d.weekday() == 6 else d


def computed(y: int) -> tuple[list[pd.Timestamp], list[pd.Timestamp]]:
    """Holidays and early closes of year y from NYSE's standing rules (no one-off closures)."""
    ts = lambda m, d: pd.Timestamp(year=y, month=m, day=d)
    hol = []
    if ts(1, 1).weekday() != 5:                       # a Saturday New Year's Day isn't observed
        hol.append(_observed(ts(1, 1)))
    thanksgiving = _nth(y, 11, 3, 4)
    hol += [_nth(y, 1, 0, 3), _nth(y, 2, 0, 3), _easter(y) - pd.Timedelta(days=2), _last(y, 5, 0),
            _observed(ts(6, 19)), _observed(ts(7, 4)), _nth(y, 9, 0, 1), thanksgiving, _observed(ts(12, 25))]
    early = [thanksgiving + pd.Timedelta(days=1)] + [d for d in (ts(7, 3), ts(12, 24)) if d.weekday() <= 3]
    return sorted(hol), sorted(early)


@lru_cache(maxsize=None)
def _year(y: int) -> tuple[frozenset, frozenset]:
    if y < FIRST_YEAR:
        raise ValueError(f"NYSE calendar has no data for {y}: extend bot/nyse.py")
    if y in HOLIDAYS:
        return (frozenset(pd.Timestamp(f"{y}-{d}") for d in HOLIDAYS[y]),
                frozenset(pd.Timestamp(f"{y}-{d}") for d in EARLY_CLOSES.get(y, [])))
    hol, early = computed(y)
    return frozenset(hol), frozenset(early)


def _day(d) -> pd.Timestamp:
    d = pd.Timestamp(d)
    if d.tzinfo is not None:
        d = d.tz_localize(None)
    d = d.normalize()
    _year(d.year)                                     # raises for years before the tables
    return d


def is_session(d) -> bool:
    d = _day(d)
    return d.weekday() < 5 and d not in _year(d.year)[0]


def is_early_close(d) -> bool:
    d = _day(d)
    return d in _year(d.year)[1]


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
