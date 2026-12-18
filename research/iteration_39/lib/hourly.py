"""Hour-by-hour bitcoin positions on Binance BTCUSDT hourly bars (UTC) with Capital.com costs."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import costs as C, data as D


def bars() -> pd.DataFrame:
    h = D.binance_klines("spot", "BTCUSDT", "1h", "2017-08", "2026-11")
    h = h.tz_convert("UTC").tz_localize(None)
    full = pd.date_range(h.index[0].ceil("D"), h.index[-1], freq="h")
    h = h.reindex(full)
    h["ret"] = h["close"].ffill().pct_change().fillna(0.0)    # missing hours earn 0 (documented: 170 of 81k)
    return h


def run(h: pd.DataFrame, pos: pd.Series, cost_mult: float = 1.0) -> tuple[pd.Series, pd.Series]:
    """pos: position held during each hour (decided before it starts). Shorts pay the overnight fee at the 22:00
    UTC roll. Returns (daily net returns by UTC day, per-spell net returns)."""
    p = pos.reindex(h.index).fillna(0.0)
    chg = p.diff().abs().fillna(p.abs())
    roll = (h.index.hour == 22) & (p < 0)
    r = p * h["ret"] - chg * C.BTC_SIDE * cost_mult - roll * C.BTC_SHORT_NIGHT * cost_mult
    daily = (1 + r).groupby(r.index.floor("D")).prod() - 1
    live = p != 0
    spell = (p != p.shift()).cumsum()
    t = (1 + r[live]).groupby(spell[live]).prod() - 1
    ends = r[live].groupby(spell[live]).apply(lambda x: x.index[-1].floor("D"))
    return daily, pd.Series(t.values, index=pd.DatetimeIndex(ends.values))


def window_mask(idx: pd.DatetimeIndex, start: tuple[int, int], end: tuple[int, int]) -> pd.Series:
    """True for hours inside a weekly window [start, end), each (weekday 0=Mon, hour)."""
    w = idx.day_of_week * 24 + idx.hour
    a, b = start[0] * 24 + start[1], end[0] * 24 + end[1]
    m = (w >= a) & (w < b) if a < b else (w >= a) | (w < b)
    return pd.Series(m, index=idx)
