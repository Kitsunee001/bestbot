"""Portfolio construction for a library of strategy return streams (walk-forward, long-only weights).

Allocators (each maps a trailing window of daily returns -> weights summing to 1):
  equal, inverse_vol, erc (equal risk contribution with correlations), min_variance (long-only),
  hrp (hierarchical risk parity, Lopez de Prado 2016), mean_variance (long-only, Ledoit-Wolf-style
  shrinkage of the covariance, means shrunk 50% to zero), drawdown_aware (inverse vol x (1 - DD/DDmax)).
Overlay: optional volatility targeting with a leverage cap.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import linkage, leaves_list
from scipy.optimize import minimize
from scipy.spatial.distance import squareform


def _shrunk_cov(X: np.ndarray, delta: float = 0.3) -> np.ndarray:
    S = np.cov(X, rowvar=False)
    target = np.diag(np.diag(S))
    return (1 - delta) * S + delta * target


def equal(X):
    return np.ones(X.shape[1]) / X.shape[1]


def inverse_vol(X):
    iv = 1 / X.std(axis=0)
    return iv / iv.sum()


def erc(X, iters=500):
    C = _shrunk_cov(X)
    w = inverse_vol(X)
    for _ in range(iters):
        mrc = C @ w
        rc = w * mrc
        w = w * (rc.mean() / np.maximum(rc, 1e-18)) ** 0.5
        w = w / w.sum()
    return w


def min_variance(X):
    C = _shrunk_cov(X) * 252 * 100          # annualised, in %^2: daily variances (~1e-6) stall SLSQP
    n = C.shape[0]
    res = minimize(lambda w: w @ C @ w, np.ones(n) / n, bounds=[(0, 1)] * n, jac=lambda w: 2 * C @ w,
                   constraints=({"type": "eq", "fun": lambda w: w.sum() - 1},), method="SLSQP",
                   options={"ftol": 1e-12, "maxiter": 500})
    return res.x if res.success else inverse_vol(X)


def hrp(X):
    C = np.cov(X, rowvar=False)
    sd = np.sqrt(np.diag(C))
    corr = C / np.outer(sd, sd)
    dist = np.sqrt(np.clip((1 - corr) / 2, 0, None))
    np.fill_diagonal(dist, 0)
    order = leaves_list(linkage(squareform(dist, checks=False), "single"))
    w = np.ones(len(order))
    clusters = [list(order)]
    while clusters:
        new = []
        for c in clusters:
            if len(c) < 2:
                continue
            a, b = c[: len(c) // 2], c[len(c) // 2:]
            va = _cluster_var(C, a)
            vb = _cluster_var(C, b)
            alpha = 1 - va / (va + vb)
            w[a] *= alpha
            w[b] *= 1 - alpha
            new += [a, b]
        clusters = new
    return w / w.sum()


def _cluster_var(C, idx):
    sub = C[np.ix_(idx, idx)]
    iv = 1 / np.diag(sub)
    iv /= iv.sum()
    return iv @ sub @ iv


def mean_variance(X, risk_aversion=10.0):
    C = _shrunk_cov(X) * 252                 # annualised
    mu = 0.5 * X.mean(axis=0) * 252
    n = C.shape[0]
    res = minimize(lambda w: -(w @ mu) + 0.5 * risk_aversion * w @ C @ w, np.ones(n) / n, bounds=[(0, 1)] * n,
                   jac=lambda w: -mu + risk_aversion * C @ w,
                   constraints=({"type": "eq", "fun": lambda w: w.sum() - 1},), method="SLSQP",
                   options={"ftol": 1e-12, "maxiter": 500})
    return res.x if res.success else inverse_vol(X)


def drawdown_aware(X, dd_max=0.20):
    w = inverse_vol(X)
    wealth = np.cumprod(1 + X, axis=0)
    dd = 1 - wealth[-1] / wealth.max(axis=0)
    w = w * np.clip(1 - dd / dd_max, 0.0, 1.0)
    return w / w.sum() if w.sum() > 0 else inverse_vol(X)


ALLOCATORS = {"equal": equal, "inverse_vol": inverse_vol, "erc": erc, "min_variance": min_variance,
              "hrp": hrp, "mean_variance": mean_variance, "drawdown_aware": drawdown_aware}


def walk_forward(R: pd.DataFrame, allocator, lookback=252, target_vol=None, max_lev=2.0, borrow=0.01) -> tuple[pd.Series, pd.DataFrame]:
    """Monthly re-weighting from the trailing `lookback` days; weights applied from the next day."""
    me = pd.Series(R.index.to_period("M"), index=R.index)
    reb = np.flatnonzero(me.ne(me.shift(-1)).values)
    W = pd.DataFrame(np.nan, index=R.index, columns=R.columns)
    for t in reb:
        if t < lookback:
            continue
        X = R.iloc[t - lookback + 1: t + 1].values
        w = allocator(X)
        if target_vol is not None:
            pv = np.sqrt(w @ np.cov(X, rowvar=False) @ w * 252)
            w = w * min(max_lev, target_vol / pv)
        W.iloc[t] = w
    W = W.shift(1).ffill().dropna()
    port = (R.loc[W.index] * W).sum(axis=1) - (W.sum(axis=1) - 1).clip(lower=0) * borrow / 252
    return port, W
