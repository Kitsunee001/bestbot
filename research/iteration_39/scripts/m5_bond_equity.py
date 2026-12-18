"""Module 5: do bond returns or yield changes predict US index returns beyond the index's own momentum?
Weekly decisions at the week's last close, long or flat. Pre-registered in RESEARCH_PLAN.md section 4.
Run: python research/iteration_39/scripts/m5_bond_equity.py"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import data as D, evaluate as E  # noqa: E402
from lib.hold import close_to_close, weekly  # noqa: E402
from lib.markets import index_frame  # noqa: E402

HS = (21, 63, 126, 252)
BONDS = ("SHY", "IEF", "TLT")


def px(sym, idx):
    return D.yahoo_daily(sym)["adjclose"].reindex(idx).ffill()


def bond_family(sym, fr):
    cfg, names = {}, {}
    for b in BONDS:
        p = px(b, fr.index)
        for h in HS:
            n = f"{b}_h={h}"
            sig = weekly((p.pct_change(h) > 0).astype(float).where(p.pct_change(h).notna(), 0.0))
            cfg[n] = (lambda s: (lambda m: close_to_close(fr, s, m)))(sig)
    nbm = {}
    for i, b in enumerate(BONDS):
        for j, h in enumerate(HS):
            nn = [f"{b}_h={HS[k]}" for k in (j - 1, j + 1) if 0 <= k < len(HS)]
            nn += [f"{BONDS[k]}_h={h}" for k in (i - 1, i + 1) if 0 <= k < len(BONDS)]
            nbm[f"{b}_h={h}"] = nn
    return E.Family(f"F5.1-{sym}", "hold the index when bond momentum is positive", cfg, nbm)


def curve_family(sym, fr):
    tnx = D.yahoo_daily("^TNX")["close"].reindex(fr.index).ffill()
    irx = D.yahoo_daily("^IRX")["close"].reindex(fr.index).ffill()
    spread = tnx - irx
    cfg, order = {}, []
    for d, s in (("steepening", 1), ("flattening", -1)):
        for h in (21, 63, 126):
            ch = spread.diff(h)
            n = f"{d}_h={h}"
            cfg[n] = (lambda q: (lambda m: close_to_close(fr, q, m)))(weekly((s * ch > 0).astype(float)))
            order.append(n)
    nbm = {n: [m for m in order if m.split("_")[0] == n.split("_")[0] and m != n and
               abs(order.index(m) - order.index(n)) == 1] for n in order}
    return E.Family(f"F5.2-{sym}", "hold the index after the yield curve steepens / flattens", cfg, nbm)


def benchmarks(sym, fr):
    out = {"buy_and_hold": close_to_close(fr, pd.Series(1.0, index=fr.index))[0]}
    for h in HS:
        out[f"own_momentum_h={h}"] = close_to_close(fr, weekly((fr["close"].pct_change(h) > 0).astype(float)))[0]
    return {k: {p: E.stats(E.window(v, *w)) for p, w in E.SPLIT.items()} for k, v in out.items()}


def regressions(sym, fr):
    """Information: next-21-day index log return on each bond/yield feature plus the index's own same-window
    momentum. Newey-West (21 lags) t-stat of the bond coefficient on training; OOS R2 of the two-variable model vs
    own momentum alone."""
    from qtr.montecarlo import newey_west_alpha  # noqa: F401  (same HAC convention as the project)
    y = np.log(fr["close"]).diff(21).shift(-21)
    feats = {}
    for b in BONDS + ("ZN=F",):
        p = px(b, fr.index)
        for h in (1, 5, 21, 63, 126, 252):
            feats[f"{b}_ret_{h}"] = np.log(p).diff(h)
    for yv in ("^IRX", "^FVX", "^TNX", "^TYX"):
        q = D.yahoo_daily(yv)["close"].reindex(fr.index).ffill()
        for h in (1, 5, 21, 63, 126, 252):
            feats[f"{yv}_chg_{h}"] = q.diff(h)
    rows = {}
    for k, x in feats.items():
        h = int(k.rsplit("_", 1)[1])
        own = np.log(fr["close"]).diff(h)
        df = pd.concat([y.rename("y"), x.rename("x"), own.rename("own")], axis=1).dropna()
        tr = df.loc[:"2020-12-31"]
        X = np.column_stack([np.ones(len(tr)), tr["x"], tr["own"]])
        beta, *_ = np.linalg.lstsq(X, tr["y"], rcond=None)
        e = tr["y"].values - X @ beta
        L = 21
        Xe = X * e[:, None]
        S = Xe.T @ Xe
        for l in range(1, L + 1):
            G = Xe[l:].T @ Xe[:-l]
            S += (1 - l / (L + 1)) * (G + G.T)
        XtXi = np.linalg.inv(X.T @ X)
        se = np.sqrt(np.diag(XtXi @ S @ XtXi))
        oos = df.loc["2023-01-01":]
        Xo = np.column_stack([np.ones(len(oos)), oos["x"], oos["own"]])
        b0 = np.linalg.lstsq(np.column_stack([np.ones(len(tr)), tr["own"]]), tr["y"], rcond=None)[0]
        e1 = oos["y"] - Xo @ beta
        e0 = oos["y"] - np.column_stack([np.ones(len(oos)), oos["own"]]) @ b0
        rows[k] = {"train_beta": float(beta[1]), "train_t_nw": float(beta[1] / se[1]),
                   "oos_mse_ratio_vs_own_momentum": float((e1 ** 2).mean() / (e0 ** 2).mean())}
    return rows


if __name__ == "__main__":
    res, bench, reg = [], {}, {}
    for sym in ("QQQ", "SPY"):
        fr = index_frame(sym).loc["2002-07-30":]           # bond ETFs start 2002-07-30
        res += [E.run_family(bond_family(sym, fr)), E.run_family(curve_family(sym, fr))]
        bench[sym] = benchmarks(sym, fr)
        reg[sym] = regressions(sym, fr)
    for r in res:
        sym = r["family"].split("-")[1]
        h = r["pick"].split("h=")[1]
        o = r["configs"][r["pick"]]["out_of_sample"]["sharpe"]
        r["checks"]["M5_beats_buy_and_hold_and_own_momentum_oos"] = bool(
            o > bench[sym]["buy_and_hold"]["out_of_sample"]["sharpe"] and
            o > bench[sym].get(f"own_momentum_h={h}", bench[sym]["own_momentum_h=21"])["out_of_sample"]["sharpe"])
    E.log_trials("m5_bond_equity", res)
    E.save("m5_bond_equity", {"families": res, "benchmarks": bench, "regressions": reg})
    for r in res:
        p = r["configs"][r["pick"]]
        print(r["family"], r["pick"], {k: round(p[k].get("sharpe", np.nan), 2) for k in p}, "p",
              round(r["oos_p_value"], 3), [k[:2] for k, v in r["checks"].items() if v])
    for s, b in bench.items():
        print(s, {k: {p: round(v[p]["sharpe"], 2) for p in v} for k, v in b.items()})
    for s, rg in reg.items():
        sig = {k: (round(v["train_t_nw"], 2), round(v["oos_mse_ratio_vs_own_momentum"], 3)) for k, v in rg.items()
               if abs(v["train_t_nw"]) > 2}
        print(s, "train |t|>2:", sig)
