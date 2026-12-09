"""Backup crypto prices (bestbot_core/backup_prices.py): Coinbase fills the complete days Yahoo lacks, with volume
scaled to Yahoo's level. No network here: Coinbase's answers are faked."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import backup_prices as BP

TODAY = pd.Timestamp("2026-12-09")


def yahoo(last="2026-12-05", days=40):
    idx = pd.date_range(end=last, periods=days, freq="D")
    c = np.linspace(100, 120, days)
    return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": c * 50.0 * 40, "raw_close": c},
                        index=idx.rename("date"))


class Answer:
    def __init__(self, rows):
        self.rows = rows

    def raise_for_status(self):
        pass

    def json(self):
        return self.rows


def fake_coinbase(start="2026-10-01", end="2026-12-09"):
    days = pd.date_range(start, end, freq="D")                       # includes today's partial candle
    rows = [[int(d.timestamp()), 99.0, 130.0, 100.0 + i * 0.5, 100.0 + i * 0.5, 50.0]
            for i, d in enumerate(days)]
    return lambda url, params: Answer(rows[::-1])                     # newest first, like Coinbase


def test_fills_only_the_missing_complete_days():
    df, note = BP.extend(yahoo(), "BTC-USD", today=TODAY, get=fake_coinbase())
    added = df.index[df.index > pd.Timestamp("2026-12-05")]
    assert list(added) == list(pd.date_range("2026-12-06", "2026-12-08"))   # not today's partial day
    assert "3 day(s) from Coinbase" in note and set(df.columns) == {"open", "high", "low", "close", "volume", "raw_close"}
    shared = yahoo().index
    ratio = np.median(yahoo()["volume"] / (50.0 * pd.Series([100.0 + i * 0.5 for i in range(70)],
                      index=pd.date_range("2026-10-01", periods=70)).reindex(shared)))
    d = pd.Timestamp("2026-12-06")
    cb_close = 100.0 + (d - pd.Timestamp("2026-10-01")).days * 0.5
    assert abs(df.loc[d, "volume"] - 50.0 * cb_close * ratio) < 1e-6 and df.loc[d, "close"] == cb_close


def test_up_to_date_and_unknown_symbol_untouched():
    df = yahoo(last="2026-12-08")
    assert BP.extend(df, "BTC-USD", today=TODAY, get=fake_coinbase())[1] == "up to date"
    assert BP.extend(yahoo(), "DOGE-USD", today=TODAY)[1] == "no backup"


def test_wrapper_keeps_yahoo_when_the_backup_fails(monkeypatch):
    def broken(*a, **k):
        raise ConnectionError("down")
    monkeypatch.setattr(BP, "extend", broken)
    fetch = BP.with_backup(lambda sym, refresh: (yahoo(), "cached (update failed: HTTPError)"))
    df, note = fetch("BTC-USD", True)
    assert len(df) == 40 and note.endswith("Coinbase backup failed (ConnectionError)")
    assert fetch("BTC-USD", False)[1] == "cached (update failed: HTTPError)"     # no network when not refreshing
