"""Position sizing and portfolio-level risk overlay (rules separate from execution).

risk_parity sizing
    Each eligible asset owns a 'slot' proportional to 1/volatility (equal risk
    budget; slot_scheme='inverse_vol') or 1/N (slot_scheme='equal'). Slots sum to
    100% of equity across the eligible universe and are capped at ``max_asset_weight``. Weight = strength x slot. An asset with no
    trend leaves its slot in cash (it is NOT redistributed to the others).
volatility overlay
    Ex-ante portfolio volatility from a trailing covariance matrix; weights are
    scaled down (never up unless max_scale > 1) to ``target_vol``.
gross cap
    Sum of |weights| <= max_gross (1.0 = cash account, no leverage).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import indicators as ind
from .data import MarketData
from .strategies import SignalSet


@dataclass
class SizingConfig:
    vol_lookback: int = 63
    cov_lookback: int = 126
    target_vol: float | None = 0.10
    max_asset_weight: float = 0.25
    max_gross: float = 1.0
    max_scale: float = 1.0
    vol_floor: float = 0.02
    slot_scheme: str = "inverse_vol"  # 'inverse_vol' (equal risk) | 'equal' (1/N capital)


def _cap_and_normalize(slots: np.ndarray, cap: float, iters: int = 20) -> np.ndarray:
    """Water-filling: cap each slot, redistribute the excess pro rata to the rest."""
    w = slots.copy()
    live = w > 0
    if live.sum() == 0:
        return w
    if cap * live.sum() < 1.0:  # cap infeasible with few assets -> equal weight
        return np.where(live, 1.0 / live.sum(), 0.0)
    for _ in range(iters):
        over = w > cap + 1e-12
        if not over.any():
            break
        excess = (w[over] - cap).sum()
        w[over] = cap
        free = live & ~over & (w < cap)
        if free.sum() == 0:
            break
        w[free] += excess * w[free] / w[free].sum()
    return w


def target_weights(sig: SignalSet, md: MarketData, cfg: SizingConfig) -> pd.DataFrame:
    """Target portfolio weights decided at each rebalance close (NaN elsewhere)."""
    close = md.close
    C = close.values
    s = sig.strength.reindex_like(close).fillna(0.0).values
    elig_all = (sig.eligible.reindex_like(close).fillna(False).values if sig.eligible is not None
                else close.notna().values)
    reb = sig.rebalance.reindex(close.index).fillna(False).values
    rets = ind.daily_returns(close).values
    vol = ind.rolling_vol(close, cfg.vol_lookback, md.periods_per_year).values
    out = np.full(s.shape, np.nan)
    ppy = md.periods_per_year

    for i in np.flatnonzero(reb):
        if sig.sizing == "risk_parity":
            v = vol[i]
            ok = np.isfinite(v) & np.isfinite(C[i])
            # slot universe = assets the strategy considers tradable (eligible) today
            elig = ok & elig_all[i]
            if cfg.slot_scheme == "equal":
                inv = elig.astype(float)
            else:
                inv = np.where(elig, 1.0 / np.maximum(np.nan_to_num(v, nan=1.0), cfg.vol_floor), 0.0)
            if inv.sum() == 0:
                out[i] = 0.0
                continue
            slots = _cap_and_normalize(inv / inv.sum(), cfg.max_asset_weight)
            w = s[i] * slots
        else:
            w = s[i].copy()
        w = np.nan_to_num(w)
        if cfg.target_vol is not None and np.abs(w).sum() > 0 and i >= cfg.cov_lookback:
            act = np.abs(w) > 0
            win = rets[i - cfg.cov_lookback + 1: i + 1][:, act]
            win = win[~np.isnan(win).any(axis=1)]
            if len(win) > 20:
                cov = np.atleast_2d(np.cov(win, rowvar=False)) * ppy
                pv = float(np.sqrt(max(w[act] @ cov @ w[act], 1e-12)))
                w = w * min(cfg.max_scale, cfg.target_vol / pv)
        gross = np.abs(w).sum()
        if gross > cfg.max_gross:
            w = w * cfg.max_gross / gross
        out[i] = w
    return pd.DataFrame(out, index=close.index, columns=close.columns)
