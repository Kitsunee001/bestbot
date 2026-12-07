"""Data-quality gate: a market enters the strategy library only after passing these checks."""
from __future__ import annotations

import numpy as np
import pandas as pd


def assess(close: pd.Series, reference: pd.Series | None = None, min_years: float = 8.0,
           ann_factor: int = 252) -> dict:
    """close: daily closes. reference: an independent series for the same exposure (optional)."""
    c = close.dropna()
    r = c.pct_change().dropna()
    years = len(c) / ann_factor
    sd = r.std()
    nonpos = int((close <= 0).sum())
    # one-day bad print: a jump of >= max(3%, 5 x rolling daily vol) away from BOTH neighbours in the same
    # direction, while the neighbours agree with each other within half the jump (volatility-relative)
    roll_sd = r.rolling(60, min_periods=20).std().reindex(c.index).shift(1)
    a, b = c / c.shift(1) - 1, c / c.shift(-1) - 1
    thr = np.maximum(0.03, 5 * roll_sd)
    spikes = int(((a.abs() > thr) & (b.abs() > thr) & (np.sign(a) == np.sign(b))
                  & ((c.shift(-1) / c.shift(1) - 1).abs() < 0.5 * np.minimum(a.abs(), b.abs()))).sum())
    out = {"years": round(years, 1), "missing_pct": float(close.isna().mean() * 100), "nonpositive_prices": nonpos,
           "one_day_spikes": spikes, "max_abs_daily_move": float(r.abs().max()), "moves_gt_8sd": int((r.abs() > 8 * sd).sum())}
    if reference is not None:
        j = pd.concat([r, reference.pct_change()], axis=1).dropna()
        out["corr_with_reference"] = float(j.corr().iloc[0, 1])
        resid = j.iloc[:, 0] - j.iloc[:, 1]
        out["reference_tracking_sd_ann"] = float(resid.std() * np.sqrt(ann_factor))
        out["days_resid_gt_3pct"] = int((resid.abs() > 0.03).sum())     # roll gaps / bad prints show up here
    problems = []
    if years < min_years: problems.append("short history")
    if nonpos: problems.append("non-positive prices (returns undefined)")
    if spikes > 3: problems.append("bad prints")
    if out.get("corr_with_reference", 1) < 0.9: problems.append("disagrees with reference")
    if out.get("days_resid_gt_3pct", 0) > 10: problems.append("roll gaps / jumps vs reference")
    out["verdict"] = "ADMIT" if not problems else ("ADMIT-WITH-CAVEATS" if problems == ["short history"] else "REJECT")
    out["problems"] = "; ".join(problems)
    return out
