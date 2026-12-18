"""Shared, pre-registered evaluation protocol for iteration 39 (see RESEARCH_PLAN.md, written before any run).

A *family* is one hypothesis with a small pre-registered grid of configurations. For each family:
  1. every configuration is backtested net of costs on all three periods;
  2. the pick is the configuration with the best TRAINING net Sharpe (validation and out-of-sample are not used to
     choose);
  3. the pick is judged by the pass rules P1-P6 below; P7 (small account) and P8 (portfolio) are judged in the module.
Every configuration counts as a trial for the Deflated Sharpe Ratio; every family pick counts for the Holm correction.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
from qtr.metrics import max_consecutive  # noqa: E402
from qtr.montecarlo import deflated_sharpe, stationary_bootstrap_idx  # noqa: E402

RESULTS = Path(__file__).resolve().parents[1] / "results"
SEED = 39
# Project convention (bestbot_core/backtest.py): validation 2021-22, out-of-sample 2023-26. Training starts when the
# data does. Positioning data starts in 2020, so that module uses its own pre-registered split (POSITIONING_SPLIT).
SPLIT = {"training": ("1990-01-01", "2020-12-31"), "validation": ("2021-01-01", "2022-12-31"),
         "out_of_sample": ("2023-01-01", "2026-12-31")}
POSITIONING_SPLIT = {"training": ("2020-09-01", "2022-12-31"), "validation": ("2023-01-01", "2024-06-30"),
                     "out_of_sample": ("2024-07-01", "2026-12-31")}
OOS_SHARPE_MIN = 0.30          # P3
OOS_CAGR_MIN = 0.01            # P3: at least 1% a year on the capital the strategy uses, at 1:1
HOLM_ALPHA = 0.10              # P4


def window(x: pd.Series, a: str, b: str) -> pd.Series:
    i = x.index.tz_localize(None) if getattr(x.index, "tz", None) is not None else x.index
    return x[(i >= pd.Timestamp(a)) & (i <= pd.Timestamp(b))]


def stats(r: pd.Series, trades: pd.Series | None = None, ppy: int = 252) -> dict:
    """Net-return statistics. r: daily returns on a full calendar (zeros when flat). trades: per-trade returns."""
    r = r.dropna()
    if len(r) < 20 or r.std() == 0:
        return {"days": int(len(r)), "sharpe": float("nan"), "n_trades": int(0 if trades is None else len(trades))}
    w = (1 + r).cumprod()
    dd = w / w.cummax() - 1
    yrs = len(r) / ppy
    down = np.sqrt(np.mean(np.minimum(r.values, 0) ** 2))
    out = {"start": str(r.index[0].date()), "end": str(r.index[-1].date()), "days": int(len(r)),
           "sharpe": float(r.mean() / r.std() * np.sqrt(ppy)),
           "sortino": float(r.mean() * np.sqrt(ppy) / down) if down > 0 else float("nan"),
           "cagr": float(w.iloc[-1] ** (1 / yrs) - 1), "ann_vol": float(r.std() * np.sqrt(ppy)),
           "max_drawdown": float(dd.min()), "worst_day": float(r.min()),
           "exposure": float((r != 0).mean())}
    if trades is not None:
        t = trades.dropna().values
        if len(t):
            gw, gl = t[t > 0].sum(), -t[t <= 0].sum()
            out.update({"n_trades": int(len(t)), "trades_per_year": float(len(t) / yrs),
                        "win_rate": float((t > 0).mean()), "expectancy": float(t.mean()),
                        "profit_factor": float(gw / gl) if gl > 0 else float("inf"),
                        "worst_trade": float(t.min()), "best_trade": float(t.max()),
                        "max_consecutive_losses": max_consecutive(t <= 0)})
        else:
            out["n_trades"] = 0
    return out


def boot_p(r: pd.Series, block: int = 10, n: int = 2000, seed: int = SEED) -> float:
    """One-sided p-value that the mean daily return is <= 0 (stationary bootstrap of the centred series)."""
    x = r.dropna().values
    if len(x) < 20 or x.std() == 0:
        return 1.0
    rng = np.random.default_rng(seed)
    m = x.mean()
    xc = x - m
    hits = sum(xc[stationary_bootstrap_idx(len(x), block, rng)].mean() >= m for _ in range(n))
    return float((hits + 1) / (n + 1))


def holm(p: dict[str, float]) -> dict[str, float]:
    keys = sorted(p, key=p.get)
    m, out, run = len(keys), {}, 0.0
    for i, k in enumerate(keys):
        run = max(run, min(1.0, (m - i) * p[k]))
        out[k] = run
    return out


@dataclass
class Family:
    """configs: name -> fn(cost_mult) -> (daily net returns, per-trade net returns). neighbors: name -> [names]."""
    fid: str
    hypothesis: str
    configs: dict[str, Callable[[float], tuple[pd.Series, pd.Series]]]
    neighbors: dict[str, list[str]] = field(default_factory=dict)
    split: dict = field(default_factory=lambda: SPLIT)
    ppy: int = 252
    directional: bool = True


def run_family(f: Family) -> dict:
    rows, series = {}, {}
    for name, fn in f.configs.items():
        r, t = fn(1.0)
        series[name] = (r, t)
        rows[name] = {k: stats(window(r, *v), window(t, *v) if t is not None else None, f.ppy)
                      for k, v in f.split.items()}
    tr = {n: rows[n]["training"].get("sharpe", np.nan) for n in rows}
    pick = max(tr, key=lambda n: -np.inf if np.isnan(tr[n]) else tr[n])
    r, t = series[pick]
    oos = window(r, *f.split["out_of_sample"])
    r2, _ = f.configs[pick](2.0)
    nb = f.neighbors.get(pick, [])
    nb_ok = [n for n in nb if rows[n]["training"].get("sharpe", -1) > 0 and rows[n]["validation"].get("sharpe", -1) > 0]
    trial_sr = np.array([rows[n]["training"].get("sharpe", 0.0) for n in rows], float)
    trial_sr = np.nan_to_num(trial_sr)
    dsr = None
    if len(trial_sr) > 1 and np.var(trial_sr) > 0 and oos.std() > 0:
        d = deflated_sharpe(oos, pd.Series(0.0, index=oos.index), trial_sr, ppy=f.ppy)
        dsr = {k: float(v) for k, v in d.items()}
    pk = rows[pick]
    checks = {
        "P1_training_sharpe_gt_0": bool(pk["training"].get("sharpe", -1) > 0),
        "P2_validation_sharpe_gt_0": bool(pk["validation"].get("sharpe", -1) > 0),
        "P3_oos_sharpe_and_return": bool(pk["out_of_sample"].get("sharpe", -1) >= OOS_SHARPE_MIN
                                         and pk["out_of_sample"].get("cagr", -1) >= OOS_CAGR_MIN),
        "P5_oos_sharpe_gt_0_at_2x_costs": bool(stats(window(r2, *f.split["out_of_sample"]), None, f.ppy)
                                               .get("sharpe", -1) > 0),
        "P6_half_of_neighbors_positive_train_and_val": bool(len(nb) > 0 and len(nb_ok) * 2 >= len(nb)),
    }
    return {"family": f.fid, "hypothesis": f.hypothesis, "n_configs": len(rows), "pick": pick,
            "picked_on": "training net Sharpe", "configs": rows, "checks": checks,
            "oos_p_value": boot_p(oos), "dsr_oos_vs_trials": dsr, "neighbors": nb, "neighbors_ok": nb_ok,
            "directional": f.directional, "_series": {pick: r}}


def verdict(res: dict, holm_p: float | None) -> str:
    c = res["checks"]
    if not (c["P1_training_sharpe_gt_0"] and c["P2_validation_sharpe_gt_0"] and c["P3_oos_sharpe_and_return"]):
        return "Rejected"
    strong = c["P5_oos_sharpe_gt_0_at_2x_costs"] and c["P6_half_of_neighbors_positive_train_and_val"]
    if holm_p is not None and holm_p < HOLM_ALPHA and strong:
        return "Passed (statistics); see feasibility and portfolio checks"
    return "Promising, needs further testing"


def save(name: str, obj: dict) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    ser = RESULTS.parent / "data" / "series"
    ser.mkdir(parents=True, exist_ok=True)
    for f in obj.get("families", []):
        for k, v in f.get("_series", {}).items():          # each pick's daily net returns, for the portfolio check
            v.rename("r").to_csv(ser / f"{f['family']}.csv")
    p = RESULTS / f"{name}.json"
    strip = lambda o: ({k: strip(v) for k, v in o.items() if not str(k).startswith("_")} if isinstance(o, dict)
                       else [strip(v) for v in o] if isinstance(o, list) else o)
    clean = json.loads(json.dumps(strip(obj), default=_js))
    p.write_text(json.dumps(clean, indent=1))
    return p


def _js(o):
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, (pd.Timestamp,)):
        return str(o)
    if isinstance(o, dict):
        return {k: v for k, v in o.items() if not str(k).startswith("_")}
    return str(o)


def log_trials(module: str, results: list[dict]) -> None:
    """Append every family to results/trials.jsonl (the iteration's experiment registry; failures stay)."""
    RESULTS.mkdir(parents=True, exist_ok=True)
    with open(RESULTS / "trials.jsonl", "a") as fh:
        for r in results:
            fh.write(json.dumps({"ts": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"), "iteration": 39,
                                 "module": module, "family": r["family"], "n_configs": r["n_configs"],
                                 "pick": r["pick"], "checks": r["checks"], "oos_p": r["oos_p_value"],
                                 "oos": r["configs"][r["pick"]]["out_of_sample"]}, default=_js) + "\n")
