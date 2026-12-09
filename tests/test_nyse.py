"""The NYSE calendar (bot/nyse.py): the official 2024-2028 tables, and the rules that compute later years."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bot import nyse

ONE_OFF = {pd.Timestamp("2025-01-09")}           # national day of mourning: announced, not a rule


@pytest.mark.parametrize("year", sorted(nyse.HOLIDAYS))
def test_rules_give_the_official_tables(year):
    hol, early = nyse.computed(year)
    official_hol = {pd.Timestamp(f"{year}-{d}") for d in nyse.HOLIDAYS[year]} - ONE_OFF
    official_early = {pd.Timestamp(f"{year}-{d}") for d in nyse.EARLY_CLOSES[year]}
    assert set(hol) == official_hol and set(early) == official_early


def test_official_2028_from_nyse_com():
    assert nyse.is_session("2028-01-03")                           # Jan 1 2028 is a Saturday: not observed
    assert [str(d.date()) for d in nyse.sessions("2027-12-30", "2028-01-04")] == ["2027-12-30", "2027-12-31",
                                                                                  "2028-01-03", "2028-01-04"]
    assert not nyse.is_session("2028-04-14") and not nyse.is_session("2028-07-04")
    assert nyse.is_early_close("2028-07-03") and nyse.is_early_close("2028-11-24")
    assert not nyse.is_early_close("2028-12-22")


def test_computed_years():
    assert not nyse.is_session("2029-03-30")                       # Good Friday (Easter 2029-04-01)
    assert not nyse.is_session("2029-11-22") and nyse.is_early_close("2029-11-23")
    assert nyse.is_early_close("2029-07-03") and nyse.is_early_close("2029-12-24")
    assert nyse.is_session("2033-01-03") and nyse.is_session("2032-12-31")    # Jan 1 2033 is a Saturday
    assert not nyse.is_session("2034-06-19") and not nyse.is_session("2039-12-26")   # Christmas 2039 is a Sunday
    assert len(nyse.sessions("2030-01-01", "2030-12-31")) == 251    # 261 weekdays - 10 weekday holidays


def test_before_the_tables_raises():
    with pytest.raises(ValueError, match="no data for 2023"):
        nyse.is_session("2023-06-01")
