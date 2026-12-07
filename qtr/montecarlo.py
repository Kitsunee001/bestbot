"""Monte Carlo and statistical-significance tools."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as sps

from .metrics import max_consecutive


def stationary_bootstrap_idx(n: int, mean_block: int, rng: np.random.Generator) -> np.ndarray:
    """Politis-Romano stationary bootstrap indices (preserves autocorrelation/vol clusters)."""
    idx = np.empty(n, dtype=int)
    p = 1.0 / mean_block
    idx[0] = rng.integers(n)
    jumps = rng.random(n) < p
    starts = rng.integers(n, size=n)
    for t in range(1, n):
        idx[t] = starts[t] if jumps[t] else (idx[t - 1] + 1) % n
    return idx


def bootstrap_paths(returns: pd.Series, rf: pd.Series, n_sims: int = 2000, mean_block: int = 21,
                    ppy: int = 252, seed: int = 7, benchmark: pd.Series | None = None) -> pd.DataFrame:
    """Resample daily returns in blocks; report the distribution of path statistics.

    If ``benchmark`` is given, the same indices are applied to it (paired bootstrap)
    and the Sharpe difference is recorded.
    """
    rng = np.random.default_rng(seed)
    r = returns.dropna()
    x = r.values
    f = rf.reindex(r.index).fillna(0.0).values
    b = benchmark.reindex(r.index).fillna(0.0).values if benchmark is not None else None
    n = len(x)
    rows = []
    for _ in range(n_sims):
        ii = stationary_bootstrap_idx(n, mean_block, rng)
        s = x[ii]
        ex = s - f[ii]
        w = np.cumprod(1 + s)
        dd = (w / np.maximum.accumulate(w) - 1).min()
        sr = ex.mean() / ex.std() * np.sqrt(ppy)
        row = {"cagr": w[-1] ** (ppy / n) - 1, "sharpe": sr, "max_drawdown": dd}
        if b is not None:
            bs = b[ii] - f[ii]
            row["sharpe_bench"] = bs.mean() / bs.std() * np.sqrt(ppy)
            row["sharpe_diff"] = sr - row["sharpe_bench"]
        rows.append(row)
    return pd.DataFrame(rows)


def trade_shuffle(trade_returns: np.ndarray, n_sims: int = 5000, seed: int = 11) -> pd.DataFrame:
    """Randomize the order of trade outcomes (per-trade return on equity) and
    measure drawdown and losing streaks of the compounded sequence."""
    rng = np.random.default_rng(seed)
    x = np.asarray(trade_returns, float)
    rows = []
    for _ in range(n_sims):
        s = rng.permutation(x)
        w = np.cumprod(1 + s)
        rows.append({
            "max_drawdown": (w / np.maximum.accumulate(w) - 1).min(),
            "max_consecutive_losses": max_consecutive(s <= 0),
            "final_multiple": w[-1],
        })
    return pd.DataFrame(rows)


def probabilistic_sharpe(sr_daily: float, n: int, skew: float, kurt: float, sr_ref_daily: float = 0.0) -> float:
    """PSR (Bailey & Lopez de Prado 2012). kurt = raw kurtosis (normal = 3)."""
    den = np.sqrt(1 - skew * sr_daily + (kurt - 1) / 4.0 * sr_daily ** 2)
    return float(sps.norm.cdf((sr_daily - sr_ref_daily) * np.sqrt(n - 1) / den))


def expected_max_sharpe(n_trials: int, var_sr: float) -> float:
    """E[max SR] among n_trials unskilled strategies (Bailey & Lopez de Prado 2014)."""
    g = 0.5772156649
    z1 = sps.norm.ppf(1 - 1.0 / n_trials)
    z2 = sps.norm.ppf(1 - 1.0 / (n_trials * np.e))
    return float(np.sqrt(var_sr) * ((1 - g) * z1 + g * z2))


def deflated_sharpe(returns: pd.Series, rf: pd.Series, trial_sharpes_annual: np.ndarray,
                    ppy: int = 252) -> dict:
    """Deflated Sharpe Ratio: probability that the true Sharpe > 0 after accounting
    for the number of strategy variants tried and for non-normal returns."""
    ex = (returns - rf.reindex(returns.index).fillna(0.0)).dropna()
    n = len(ex)
    sr = ex.mean() / ex.std()
    trials = np.asarray(trial_sharpes_annual, float) / np.sqrt(ppy)
    var_sr = float(np.var(trials, ddof=1))
    sr0 = expected_max_sharpe(len(trials), var_sr)
    skew = float(sps.skew(ex))
    kurt = float(sps.kurtosis(ex, fisher=False))
    return {
        "sharpe_annual": float(sr * np.sqrt(ppy)),
        "n_trials": int(len(trials)),
        "expected_max_sharpe_annual_under_null": float(sr0 * np.sqrt(ppy)),
        "psr_vs_zero": probabilistic_sharpe(sr, n, skew, kurt, 0.0),
        "deflated_sharpe_prob": probabilistic_sharpe(sr, n, skew, kurt, sr0),
    }


def newey_west_alpha(y: pd.Series, x: pd.DataFrame, lags: int = 10, ppy: int = 252) -> dict:
    """OLS of excess returns y on factor excess returns x, HAC (Newey-West) t-stats."""
    df = pd.concat([y, x], axis=1).dropna()
    Y = df.iloc[:, 0].values
    X = np.column_stack([np.ones(len(df)), df.iloc[:, 1:].values])
    beta = np.linalg.lstsq(X, Y, rcond=None)[0]
    e = Y - X @ beta
    n, k = X.shape
    XtX_inv = np.linalg.inv(X.T @ X)
    S = (X * e[:, None]).T @ (X * e[:, None])
    for L in range(1, lags + 1):
        w = 1 - L / (lags + 1)
        G = (X[L:] * e[L:, None]).T @ (X[:-L] * e[:-L, None])
        S += w * (G + G.T)
    V = XtX_inv @ S @ XtX_inv
    se = np.sqrt(np.diag(V))
    names = ["alpha"] + list(df.columns[1:])
    out = {f"{nm}": float(b) for nm, b in zip(names, beta)}
    out.update({f"t_{nm}": float(b / s) for nm, b, s in zip(names, beta, se)})
    out["alpha_annual"] = float(beta[0] * ppy)
    out["r2"] = float(1 - e.var() / Y.var())
    return out
