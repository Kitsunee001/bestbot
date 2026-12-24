"""BestBot's account: two sleeves (bitcoin trend, US Tech 100 intraday momentum), each at its own leverage (2026-12-07).

The account holds two sub-accounts, bitcoin with weight w and US Tech 100 with 1 - w. Each compounds its own daily
returns. On the first day of each month both are reset to the weights. Moving money into or out of the bitcoin
sleeve resizes its position, which costs 10 bp on the notional moved. The US sleeve is flat overnight, so moving its
money is free.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from bestbot_core.engines import BTC_COST

PPY = 365                         # the account runs on calendar days (bitcoin trades every day)


def combine(r_btc: pd.Series, r_us: pd.Series, w: float, held_btc: pd.Series | None = None, lev_btc: float = 1.0,
            cost: float = BTC_COST) -> pd.Series:
    """Daily returns of the account (union of both calendars; a sleeve with no session that day returns 0)."""
    idx = r_btc.index.union(r_us.index)
    rb = r_btc.reindex(idx).fillna(0.0).to_numpy()
    ru = r_us.reindex(idx).fillna(0.0).to_numpy()
    h = held_btc.reindex(idx).fillna(0.0).to_numpy() if held_btc is not None else np.ones(len(idx))
    month = idx.to_period("M")
    first = np.r_[True, np.asarray(month[1:] != month[:-1])]
    eb, eu, prev = float(w), 1.0 - float(w), 1.0
    out = np.zeros(len(idx))
    for t in range(len(idx)):
        if first[t] and t > 0 and prev > 0:            # monthly reset to the weights, before the day's returns
            moved = abs(w * prev - eb)
            tot = prev - cost * lev_btc * h[t] * moved
            eb, eu = w * tot, (1.0 - w) * tot
        eb *= 1.0 + rb[t]
        eu *= 1.0 + ru[t]
        cur = eb + eu
        out[t] = cur / prev - 1.0 if prev > 0 else 0.0
        prev = cur
    return pd.Series(out, index=idx)


def stats(r: pd.Series, ppy: int = PPY) -> dict:
    r = r.fillna(0.0)
    if len(r) == 0:
        return {"cagr": 0.0, "sharpe": 0.0, "max_drawdown": 0.0, "final": 1.0, "worst_day": 0.0}
    eq = (1.0 + r).cumprod()
    final = float(eq.iloc[-1])
    years = len(r) / ppy
    sd = float(r.std())
    return {"cagr": final ** (1.0 / years) - 1.0 if final > 0 else -1.0,
            "sharpe": float(r.mean() / sd * np.sqrt(ppy)) if sd > 0 else 0.0,
            "max_drawdown": float((eq / eq.cummax().clip(lower=1.0) - 1.0).min()), "final": final, "worst_day": float(r.min())}


def window(r: pd.Series, lo: str, hi: str) -> pd.Series:
    return r[(r.index >= pd.Timestamp(lo)) & (r.index <= pd.Timestamp(hi))]


def start_risk(r: pd.Series, first: str, last: str) -> dict:
    """Over every start on the first day of a month between first and last, held to the end of the data: the share
    that lost 50% and 90% at some point, and the median yearly growth."""
    r = r.fillna(0.0)
    idx = r.index
    months = pd.Series(idx, index=idx).groupby([idx.year, idx.month]).first()
    starts = [d for d in months if pd.Timestamp(first) <= d <= pd.Timestamp(last)]
    lost50 = lost90 = 0
    growth = []
    vals = r.to_numpy()
    for s in starts:
        i = idx.get_loc(s)
        eq = np.cumprod(1.0 + vals[i:])
        low = eq.min()
        lost50 += low <= 0.5
        lost90 += low <= 0.1
        yrs = (len(eq)) / PPY
        growth.append(eq[-1] ** (1 / yrs) - 1 if eq[-1] > 0 else -1.0)
    n = len(starts)
    return {"starts": n, "share_lost_50": lost50 / n if n else 0.0, "share_lost_90": lost90 / n if n else 0.0,
            "median_cagr": float(np.median(growth)) if growth else 0.0}
