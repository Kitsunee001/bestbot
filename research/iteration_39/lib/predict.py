"""Out-of-sample forecast comparison: OLS fitted on training, MSE on later periods, Diebold-Mariano (HAC) test."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats as sps


def ols(y: pd.Series, X: pd.DataFrame) -> np.ndarray:
    A = np.column_stack([np.ones(len(X)), X.values])
    return np.linalg.lstsq(A, y.values, rcond=None)[0]


def predict(beta: np.ndarray, X: pd.DataFrame) -> pd.Series:
    return pd.Series(np.column_stack([np.ones(len(X)), X.values]) @ beta, index=X.index)


def dm_test(e_base: pd.Series, e_new: pd.Series, lag: int = 7) -> dict:
    """Diebold-Mariano on squared errors; one-sided p that the new model is NOT better."""
    d = (e_base ** 2 - e_new ** 2).dropna().values
    n = len(d)
    m = d.mean()
    dc = d - m
    v = dc @ dc / n
    for k in range(1, lag + 1):
        v += 2 * (1 - k / (lag + 1)) * (dc[k:] @ dc[:-k]) / n
    t = m / np.sqrt(v / n) if v > 0 else 0.0
    return {"dm_t": float(t), "p_new_not_better": float(1 - sps.norm.cdf(t)), "n": int(n)}


def compare(y: pd.Series, base: pd.DataFrame, extra: pd.DataFrame, split: dict, lag: int = 7) -> dict:
    df = pd.concat([y.rename("y"), base, extra], axis=1).dropna()
    tr = df.loc[split["training"][0]:split["training"][1]]
    bcols, acols = list(base.columns), list(base.columns) + list(extra.columns)
    b0, b1 = ols(tr["y"], tr[bcols]), ols(tr["y"], tr[acols])
    out = {"base_features": bcols, "added_features": list(extra.columns),
           "coef_augmented": dict(zip(["const"] + acols, map(float, b1)))}
    for k, (a, c) in split.items():
        w = df.loc[a:c]
        if len(w) < 30:
            continue
        e0, e1 = w["y"] - predict(b0, w[bcols]), w["y"] - predict(b1, w[acols])
        sst = ((w["y"] - tr["y"].mean()) ** 2).sum()
        out[k] = {"n": int(len(w)), "r2_base": float(1 - (e0 ** 2).sum() / sst), "r2_augmented": float(1 - (e1 ** 2).sum() / sst),
                  "mse_ratio_aug_over_base": float((e1 ** 2).mean() / (e0 ** 2).mean()), **dm_test(e0, e1, lag)}
    v, o = out.get("validation", {}), out.get("out_of_sample", {})
    out["pass"] = bool(v.get("mse_ratio_aug_over_base", 2) < 1 and o.get("mse_ratio_aug_over_base", 2) < 1
                       and o.get("p_new_not_better", 1) < 0.05)
    return out
