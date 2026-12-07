"""Repairs for the HistData 1-minute index panels (problems found on 2026-12-05, iteration 21).

What is wrong in the raw HistData files (not in this project's loaders):
  - GRXEUR (DAX) holds Euro Stoxx 50 prices from mid-June 2020 to early December 2023 (about 3,000-4,400
    instead of 11,000-17,000);
  - ETXEUR (Euro Stoxx 50) switches to another index (about 8,900) in mid-December 2018;
  - several panels miss weeks or months of sessions, which the engines chained as if they were one overnight gap.

The repair, applied identically to the built sessions ("raw") and to the quality-filtered sessions ("d"):
  1. LEVEL CHECK. A session is dropped when its last close, divided by the reference close of the same date (the
     closest earlier reference date within 3 days), is more than 10% away from the panel's median ratio. That
     marks another instrument. References (local Yahoo files, unadjusted closes): ^GDAXI, ^FTSE, ^N225,
     ^STOXX50E; SPY and QQQ for the two US panels. A session without a reference close is kept.
  2. BREAKS. A gap of more than 7 calendar days between consecutive quality-filtered sessions is missing data,
     not a weekend or holiday. All prices before a break are multiplied by (first open after the break / last
     close before it). No position earns a return across missing data, every return inside a stretch is
     unchanged, and indicators see a continuous series (the same idea as back-adjusting futures at a roll).
     Every rule here is scale-invariant (percent moves, ratios, bp costs), so no decision changes because of the
     scaling, and nothing uses future returns. Built sessions lying inside a break are dropped as well, so the
     first session after a break has no "previous session" for pivots.
  3. RETURN CHECK (report only). Close-to-close returns that differ from the reference's by more than 5 points.

Use through research/user20/01_twenty_strategies.load_raw (environment QTR_PANELS=repaired); the original
panels stay the default, so every earlier result can still be reproduced.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from qtr import intraday as I

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = {"SPXUSD": "SPY", "NSXUSD": "QQQ", "GRXEUR": "IDX_GDAXI", "UKXGBP": "IDX_FTSE",
             "JPXJPY": "IDX_N225", "ETXEUR": "IDX_STOXX50E"}
LEVEL_TOL = 0.10
RETURN_TOL = 0.05
MAX_GAP_DAYS = 7
MAX_REF_LAG_DAYS = 3


def reference_close(symbol: str) -> pd.Series:
    df = pd.read_csv(ROOT / "data" / "raw" / f"yahoo_{REFERENCE[symbol]}.csv", index_col=0, parse_dates=True)
    s = (df["raw_close"] if "raw_close" in df.columns else df["close"]).astype(float)
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s[np.isfinite(s) & (s > 0)]


def level_check(dates: pd.DatetimeIndex, close: np.ndarray, ref: pd.Series) -> pd.DataFrame:
    """Each session's close relative to the reference close of the same date (or the closest earlier one within
    3 days), normalised by the median ratio."""
    dates = pd.DatetimeIndex(dates)
    idx = ref.index.searchsorted(dates, side="right") - 1
    has = idx >= 0
    j = np.clip(idx, 0, None)
    lag = np.where(has, (dates.values - ref.index.values[j]).astype("timedelta64[D]").astype(int), 99)
    rc = np.where(has & (lag <= MAX_REF_LAG_DAYS), ref.values[j], np.nan)
    ratio = np.asarray(close, float) / rc
    rel = ratio / np.nanmedian(ratio)
    return pd.DataFrame({"close": close, "ref_close": rc, "rel_level": rel,
                         "bad_level": np.abs(rel - 1) > LEVEL_TOL}, index=dates)


def return_check(dates: pd.DatetimeIndex, close: np.ndarray, ref: pd.Series) -> pd.DataFrame:
    """Close-to-close returns of consecutive sessions vs the reference over the same dates (both dates needed)."""
    rc = ref.reindex(pd.DatetimeIndex(dates)).to_numpy()
    m = np.isfinite(rc)
    d_, c_, r_ = pd.DatetimeIndex(dates)[m], np.asarray(close, float)[m], rc[m]
    rp, rr = c_[1:] / c_[:-1] - 1, r_[1:] / r_[:-1] - 1
    return pd.DataFrame({"panel_ret": rp, "ref_ret": rr, "diff": rp - rr}, index=d_[1:])


def _take(x: I.IntradayData, mask) -> I.IntradayData:
    m = np.asarray(mask, bool)
    return I.IntradayData(x.dates[m], x.O[m], x.H[m], x.L[m], x.C[m], x.V[m], x.prev_close[m],
                          None if x.quality is None else x.quality[m])


def breaks(dates: pd.DatetimeIndex, max_gap_days: int = MAX_GAP_DAYS) -> np.ndarray:
    """Positions i (i >= 1) where the gap from session i-1 to session i exceeds max_gap_days calendar days."""
    gap = np.diff(pd.DatetimeIndex(dates).values).astype("timedelta64[D]").astype(int)
    return np.flatnonzero(gap > max_gap_days) + 1


def repair(raw: I.IntradayData, d: I.IntradayData, symbol: str, ref: pd.Series | None = None):
    """raw: all built sessions; d: the quality-filtered subset. Returns (raw2, d2, report)."""
    ref = reference_close(symbol) if ref is None else ref
    lv = level_check(raw.dates, raw.C[:, -1], ref)
    # a session without a reference close inside a wrong-instrument stretch (bad on both sides) is bad too
    checked = lv["bad_level"].where(np.isfinite(lv["ref_close"]))
    inherit = (checked.ffill().fillna(False).astype(bool) & checked.bfill().fillna(False).astype(bool)
               & ~np.isfinite(lv["ref_close"]))
    lv["bad_level"] = lv["bad_level"] | inherit
    bad = set(lv.index[lv["bad_level"]])
    raw1 = _take(raw, ~raw.dates.isin(bad))
    d1 = _take(d, ~d.dates.isin(bad))

    br = breaks(d1.dates)
    inside = np.zeros(len(raw1), bool)
    for i in br:
        inside |= (raw1.dates > d1.dates[i - 1]) & (raw1.dates < d1.dates[i])
    raw2 = _take(raw1, ~inside)

    f = np.array([d1.O[i, 0] / d1.C[i - 1, -1] for i in br]) if len(br) else np.array([])
    bdates = d1.dates[br] if len(br) else pd.DatetimeIndex([])

    def factor(dates):
        out = np.ones(len(dates))
        for fk, bk in zip(f, bdates):
            out *= np.where(dates < bk, fk, 1.0)
        return out

    def scaled(x: I.IntradayData, prev_from: I.IntradayData) -> I.IntradayData:
        k = factor(x.dates)[:, None]
        y = I.IntradayData(x.dates, x.O * k, x.H * k, x.L * k, x.C * k, x.V, np.full(len(x), np.nan), x.quality)
        src_close = prev_from.C[:, -1] * factor(prev_from.dates)
        pos = prev_from.dates.get_indexer(x.dates)
        y.prev_close = np.where(pos >= 1, src_close[np.clip(pos - 1, 0, None)], np.nan)
        return y

    raw2s = scaled(raw2, raw2)
    d2 = scaled(d1, raw2)

    def stretches(ds):
        """Consecutive runs of dropped dates in the raw calendar, as (first, last, sessions)."""
        if not ds:
            return []
        pos = np.sort(raw.dates.get_indexer(pd.DatetimeIndex(sorted(ds))))
        runs, start = [], 0
        for k in range(1, len(pos) + 1):
            if k == len(pos) or pos[k] != pos[k - 1] + 1:
                runs.append((str(raw.dates[pos[start]].date()), str(raw.dates[pos[k - 1]].date()), int(k - start)))
                start = k
        return runs

    unscaled = d2.C[:, -1] / factor(d2.dates)
    after = level_check(d2.dates, unscaled, ref)
    seg = np.split(np.arange(len(d2)), breaks(d2.dates))         # return check within each stretch only
    rc = pd.concat([return_check(d2.dates[s], unscaled[s], ref) for s in seg if len(s) > 1])
    flags = rc[np.abs(rc["diff"]) > RETURN_TOL]
    gaps = (np.diff(d2.dates.values).astype("timedelta64[D]").astype(int))
    report = {
        "symbol": symbol, "reference": REFERENCE[symbol],
        "raw_sessions": [len(raw), len(raw2)], "kept_sessions": [len(d), len(d2)],
        "dropped_wrong_instrument": stretches(bad),
        "dropped_wrong_instrument_kept_sessions": int(len(d) - len(d1)),
        "breaks": [{"after": str(d1.dates[i - 1].date()), "before": str(d1.dates[i].date()),
                    "gap_days": int((d1.dates[i] - d1.dates[i - 1]).days), "factor": float(fk)} for i, fk in zip(br, f)],
        "raw_sessions_dropped_inside_breaks": int(inside.sum()),
        "max_level_deviation_after": float(np.nanmax(np.abs(after["rel_level"] - 1))) if len(after) else None,
        "sessions_without_reference": int(np.isnan(after["ref_close"]).sum()),
        "return_flags_after": [(str(k.date()), float(v)) for k, v in flags["diff"].items()][:20],
        "n_return_flags_after": int(len(flags)),
        "return_corr_with_reference": float(np.corrcoef(rc["panel_ret"], rc["ref_ret"])[0, 1]) if len(rc) > 2 else None,
        "max_gap_days_after": int(gaps.max()) if len(gaps) else 0,
        "max_abs_gap_return_at_breaks": float(max((abs(d2.O[i, 0] / d2.C[i - 1, -1] - 1)
                                                    for i in breaks(d2.dates)), default=0.0)),
    }
    return raw2s, d2, report
