"""Causal market-regime features and a filtered (real-time) 2-state Gaussian HMM.

Every label at day t uses data up to the close of t-1 only.
Rule-based states (transparent):
  trend   : SPY above / below its 200-day average
  vol     : 20-day realised vol above / below its trailing 1-year median
  rates   : 10-year yield (^TNX) up / down over 3 months
  credit  : high-yield (HYG) minus Treasuries (IEF) 3-month return negative = credit stress
HMM: 2-state Gaussian on daily SPY returns, re-estimated monthly by EM on all past data; the regime
probability used on day t is the FILTERED probability through t-1 (forward algorithm only, no smoothing).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def rule_states(spy: pd.Series, tnx: pd.Series, hyg: pd.Series, ief: pd.Series) -> pd.DataFrame:
    r = spy.pct_change()
    rv = r.rolling(20).std()
    df = pd.DataFrame({
        "trend_up": spy > spy.rolling(200).mean(),
        "high_vol": rv > rv.rolling(252).median(),
        "rates_rising": tnx.reindex(spy.index).ffill().diff(63) > 0,
        "credit_stress": (hyg.reindex(spy.index).pct_change(63) - ief.reindex(spy.index).pct_change(63)) < 0,
    })
    return df.shift(1)


def _em(x, iters=60):
    """Fit a 2-state Gaussian HMM by EM (Baum-Welch). Returns (pi, A, mu, sd)."""
    mu = np.array([x.mean() + x.std() * 0.2, x.mean() - x.std() * 0.5])
    sd = np.array([x.std() * 0.7, x.std() * 1.6])
    A = np.array([[0.98, 0.02], [0.05, 0.95]])
    pi = np.array([0.8, 0.2])
    n = len(x)
    for _ in range(iters):
        B = np.exp(-0.5 * ((x[:, None] - mu) / sd) ** 2) / (sd * np.sqrt(2 * np.pi)) + 1e-300
        alpha = np.zeros((n, 2)); c = np.zeros(n)
        alpha[0] = pi * B[0]; c[0] = alpha[0].sum(); alpha[0] /= c[0]
        for t in range(1, n):
            alpha[t] = (alpha[t - 1] @ A) * B[t]; c[t] = alpha[t].sum(); alpha[t] /= c[t]
        beta = np.ones((n, 2))
        for t in range(n - 2, -1, -1):
            beta[t] = (A @ (B[t + 1] * beta[t + 1])) / c[t + 1]
        g = alpha * beta
        g /= g.sum(axis=1, keepdims=True)
        xi = (alpha[:-1, :, None] * A[None] * (B[1:] * beta[1:])[:, None, :]) / c[1:, None, None]
        A = xi.sum(axis=0) / g[:-1].sum(axis=0)[:, None]
        pi = g[0]
        mu = (g * x[:, None]).sum(axis=0) / g.sum(axis=0)
        sd = np.sqrt((g * (x[:, None] - mu) ** 2).sum(axis=0) / g.sum(axis=0)) + 1e-8
    if sd[0] > sd[1]:                                          # state 0 = calm, state 1 = turbulent
        mu, sd, A, pi = mu[::-1], sd[::-1], A[::-1, ::-1], pi[::-1]
    return pi, A, mu, sd


def hmm_turbulent_prob(spy: pd.Series, min_obs: int = 750, window: int = 2520) -> pd.Series:
    """Real-time filtered probability of the turbulent state, known at the previous close.
    Re-estimated at each year end on the trailing `window` days (EM), then filtered forward."""
    r = spy.pct_change().dropna()
    x = r.values
    out = pd.Series(np.nan, index=r.index)
    yr = pd.Series(r.index.year, index=r.index)
    refit = set(np.flatnonzero(yr.ne(yr.shift(-1)).values))
    params = None
    a = None
    for t in range(len(x)):
        if t >= min_obs and (params is None or t - 1 in refit):
            params = _em(x[max(0, t - window):t], iters=40)
            pi, A, mu, sd = params
            a = pi.copy()
            for s in range(max(0, t - window), t):                                  # re-filter through t-1 with new parameters
                b = np.exp(-0.5 * ((x[s] - mu) / sd) ** 2) / sd
                a = (a @ A) * b
                a /= a.sum()
        if params is not None and a is not None:
            out.iloc[t] = (a @ params[1])[1]                    # one-step-ahead prob. of turbulence for day t
            pi, A, mu, sd = params
            b = np.exp(-0.5 * ((x[t] - mu) / sd) ** 2) / sd     # then update with day t's return
            a = (a @ A) * b
            a /= a.sum()
    return out
