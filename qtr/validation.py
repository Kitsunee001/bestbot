"""Data quality checks run before any backtest or live decision."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import MarketData


def check_ticker(md: MarketData, t: str, jump_threshold: float = 0.20,
                 stale_days: int = 5) -> dict:
    c = md.close[t]
    first = c.first_valid_index()
    live = c.index >= first
    o, h, l = md.open[t][live], md.high[t][live], md.low[t][live]
    cl = c[live]
    v = md.volume[t][live]
    ret = cl.pct_change()
    tol = 1e-6 * cl
    bad_hl = ((h + tol) < np.maximum(o, cl)) | ((l - tol) > np.minimum(o, cl)) | (h < l)
    runs = (cl.diff() == 0).astype(int)
    stale_run = runs.groupby((runs == 0).cumsum()).cumsum().max()
    jumps = ret[ret.abs() > jump_threshold]
    return {
        "ticker": t,
        "first_date": first.date() if first is not None else None,
        "last_date": cl.index[-1].date(),
        "bars": int(live.sum()),
        "nan_close": int(cl.isna().sum()),
        "filled_bars": int(md.filled[t][live].sum()),
        "nonpositive_prices": int(((cl <= 0) | (o <= 0) | (l <= 0)).sum()),
        "ohlc_inconsistent": int(bad_hl.sum()),
        "zero_volume_days": int((v == 0).sum()),
        "max_stale_run": int(stale_run) if pd.notna(stale_run) else 0,
        "abs_return_gt_20pct": int(len(jumps)),
        "largest_abs_return": float(ret.abs().max()),
        "largest_return_date": ret.abs().idxmax().date() if ret.notna().any() else None,
    }


def quality_report(md: MarketData, **kw) -> pd.DataFrame:
    return pd.DataFrame([check_ticker(md, t, **kw) for t in md.tickers]).set_index("ticker")


def repair_ohlc(md: MarketData) -> MarketData:
    """Clamp high/low so that low <= min(open, close) <= max(open, close) <= high.

    Vendor OHLC occasionally violates this by rounding after dividend adjustment.
    Only the envelope is widened; closes (which drive signals and P&L) are untouched.
    """
    hi = np.maximum(md.high, np.maximum(md.open, md.close))
    lo = np.minimum(md.low, np.minimum(md.open, md.close))
    md.high = hi.where(md.close.notna())
    md.low = lo.where(md.close.notna())
    return md


def assert_fresh(md: MarketData, expected_last: pd.Timestamp, max_filled_last: int = 0) -> None:
    """Live guard: refuse to trade on stale or gappy data."""
    last = md.index[-1]
    if last.normalize() != pd.Timestamp(expected_last).normalize():
        raise RuntimeError(f"stale data: last bar {last.date()} != expected {expected_last}")
    filled_last = int(md.filled.iloc[-1].sum())
    if filled_last > max_filled_last:
        bad = list(md.filled.columns[md.filled.iloc[-1].values])
        raise RuntimeError(f"last bar forward-filled for {bad}")
    if md.close.iloc[-1].isna().any():
        bad = list(md.close.columns[md.close.iloc[-1].isna().values])
        raise RuntimeError(f"missing last close for {bad}")
