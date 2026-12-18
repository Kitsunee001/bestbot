"""Close-to-close holding strategies on daily bars, with CFD financing for every night held."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import costs as C


def weekly(signal: pd.Series) -> pd.Series:
    """Sample a daily signal at each week's last trading day and hold it until the next one (decided at that close)."""
    s = signal.copy()
    wk = s.index.to_period("W-FRI")
    last = ~pd.Series(wk, index=s.index).duplicated(keep="last")
    return s.where(last.values).ffill()


def close_to_close(frame: pd.DataFrame, pos: pd.Series, cost_mult: float = 1.0) -> tuple[pd.Series, pd.Series]:
    """pos: position decided at close t (+1/0/-1), earned over day t+1. Costs: each side on changes; financing for
    the calendar nights between closes. Returns (daily net returns, per-holding-spell net returns)."""
    p = pos.reindex(frame.index).fillna(0.0).shift().fillna(0.0)       # held during day t
    fee = C.index_night_fee(frame["rf"], frame["nights"], p) * cost_mult
    trade = p.diff().abs().fillna(p.abs())
    r = p * frame["cc"].fillna(0.0) - trade * C.INDEX_SIDE * cost_mult - fee
    spell = (p != p.shift()).cumsum()
    t = (1 + r[p != 0]).groupby(spell[p != 0]).prod() - 1
    return r, pd.Series(t.values, index=r[p != 0].groupby(spell[p != 0]).apply(lambda x: x.index[-1]).values)
