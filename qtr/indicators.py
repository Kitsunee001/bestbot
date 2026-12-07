"""Causal technical indicators. The value at row t uses data from rows <= t only.

None of these repaint: a value, once computed for bar t, never changes when later bars
arrive (verified by tests/test_no_lookahead.py).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(x: pd.DataFrame, n: int) -> pd.DataFrame:
    return x.rolling(n, min_periods=n).mean()


def total_return(close: pd.DataFrame, n: int) -> pd.DataFrame:
    return close / close.shift(n) - 1.0


def excess_return(close: pd.DataFrame, rf_daily: pd.Series, n: int) -> pd.DataFrame:
    """Lookback return minus the cash return earned over the same window."""
    cash = (1.0 + rf_daily).cumprod()
    cash_ret = cash / cash.shift(n) - 1.0
    return total_return(close, n).sub(cash_ret, axis=0)


def daily_returns(close: pd.DataFrame) -> pd.DataFrame:
    return close.pct_change(fill_method=None)


def rolling_vol(close: pd.DataFrame, n: int, periods_per_year: int = 252) -> pd.DataFrame:
    return daily_returns(close).rolling(n, min_periods=max(10, n // 2)).std() * np.sqrt(periods_per_year)


def wilder(x: pd.DataFrame, n: int) -> pd.DataFrame:
    return x.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def atr(high: pd.DataFrame, low: pd.DataFrame, close: pd.DataFrame, n: int = 20) -> pd.DataFrame:
    prev = close.shift(1)
    tr = np.maximum(high - low, np.maximum((high - prev).abs(), (low - prev).abs()))
    tr = tr.where(prev.notna(), high - low)
    return wilder(tr, n)


def rsi(close: pd.DataFrame, n: int = 2) -> pd.DataFrame:
    d = close.diff()
    up = wilder(d.clip(lower=0.0), n)
    dn = wilder((-d).clip(lower=0.0), n)
    rs = up / dn.replace(0.0, np.nan)
    out = 100.0 - 100.0 / (1.0 + rs)
    return out.where(dn != 0.0, 100.0).where(close.notna())


def rolling_max(x: pd.DataFrame, n: int) -> pd.DataFrame:
    return x.rolling(n, min_periods=n).max()


def rolling_min(x: pd.DataFrame, n: int) -> pd.DataFrame:
    return x.rolling(n, min_periods=n).min()


def history_count(close: pd.DataFrame) -> pd.DataFrame:
    return close.notna().cumsum()


def _period_key(idx: pd.DatetimeIndex, freq: str) -> np.ndarray:
    if freq == "W":
        iso = idx.isocalendar()
        return iso.week.values.astype(int) + 100 * iso.year.values.astype(int)
    if freq == "M":
        return np.asarray(idx.year * 100 + idx.month)
    if freq == "Q":
        return np.asarray(idx.year * 10 + (idx.month - 1) // 3)
    raise ValueError(f"unknown rebalance freq {freq!r}")


def rebalance_mask(index: pd.DatetimeIndex, freq: str,
                   next_session: pd.Timestamp | None = None) -> pd.Series:
    """True on the last trading day of each period ('D', 'W' or 'M').

    Uses the (pre-published) exchange calendar to know a period ends, never prices.
    For the final bar the next session date decides; live trading must pass it
    (from the broker calendar). In a backtest the final bar defaults to True.
    """
    idx = pd.DatetimeIndex(index)
    if freq == "D":
        return pd.Series(np.ones(len(idx), bool), index=idx)
    key = _period_key(idx, freq)
    if next_session is not None:
        nxt = _period_key(pd.DatetimeIndex([next_session]), freq)[0]
        last = bool(key[-1] != nxt)
    else:
        last = True
    m = np.r_[key[1:] != key[:-1], last]
    return pd.Series(m, index=idx)
