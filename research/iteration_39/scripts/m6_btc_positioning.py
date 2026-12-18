"""Module 6: bitcoin derivatives positioning (Binance USD-M funding, open interest, basis, long/short ratio).
Pre-registered in RESEARCH_PLAN.md section 4. Run: python research/iteration_39/scripts/m6_btc_positioning.py"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import btc as B, costs as C, evaluate as E  # noqa: E402
from lib.predict import compare  # noqa: E402

S = E.POSITIONING_SPLIT


def train_q(x: pd.Series, q: float) -> float:
    return float(x.loc[S["training"][0]:S["training"][1]].quantile(q))


def hold_after(flag: pd.Series, H: int) -> pd.Series:
    """1 on the flagged decision day and the next H-1 decision days."""
    return flag.astype(float).rolling(H, min_periods=1).max().fillna(0.0)


def long_sleeve(df: pd.DataFrame, pos: pd.Series, cost_mult: float) -> tuple[pd.Series, pd.Series]:
    """Long bitcoin at 1:1 while pos = 1 (decided at the close, held the next day)."""
    r = B.sleeve(df, pos, cost_mult)
    p = pos.reindex(df.index).fillna(0).shift().fillna(0)
    spell = (p != p.shift()).cumsum()
    t = (1 + r[p > 0]).groupby(spell[p > 0]).prod() - 1
    return r, pd.Series(t.values, index=r[p > 0].groupby(spell[p > 0]).apply(lambda x: x.index[-1]).values)


if __name__ == "__main__":
    df = B.trend_b()
    x = B.binance_daily().reindex(df.index)
    base = B.sleeve(df)
    base_stats = {k: E.stats(E.window(base, *v), ppy=365) for k, v in S.items()}

    # F6.A crowded longs: version B goes flat for H days
    cfgA, nbA = {}, {}
    for q in (0.8, 0.9):
        flag = (x["ret7"] > train_q(x["ret7"], q)) & (x["funding"] > train_q(x["funding"], q)) & (x["doi7"] > 0)
        for H in (3, 7):
            share = df["share"] * (1 - hold_after(flag, H))
            cfgA[f"q={q}_H={H}"] = (lambda s: (lambda m: (B.sleeve(df, s, m), None)))(share)
    names = list(cfgA)
    for n in names:
        q, H = n.split("_")
        nbA[n] = [m for m in names if m != n and (m.startswith(q) or m.endswith(H))]
    famA = E.Family("F6.A", "version B goes flat after crowded-long days", cfgA, nbA, split=S, ppy=365)

    # F6.B leverage flush: long bitcoin for H days
    cfgB, nbB = {}, {}
    for q in (0.1, 0.2):
        flag = (x["ret3"] < train_q(x["ret3"], q)) & (x["doi3"] < train_q(x["doi3"], q)) & (x["funding"] < 0)
        for H in (3, 7):
            pos = hold_after(flag, H)
            cfgB[f"q={q}_H={H}"] = (lambda p: (lambda m: long_sleeve(df, p, m)))(pos)
    for n in cfgB:
        q, H = n.split("_")
        nbB[n] = [m for m in cfgB if m != n and (m.startswith(q) or m.endswith(H))]
    famB = E.Family("F6.B", "buy bitcoin after a leverage flush", cfgB, nbB, split=S, ppy=365)

    res = [E.run_family(famA), E.run_family(famB)]
    # overlay rule: must beat plain version B in validation and OOS
    pa = res[0]["configs"][res[0]["pick"]]
    res[0]["checks"]["overlay_beats_version_B_val_and_oos"] = bool(
        pa["validation"]["sharpe"] > base_stats["validation"]["sharpe"] and
        pa["out_of_sample"]["sharpe"] > base_stats["out_of_sample"]["sharpe"])
    n_events = {}
    for q in (0.1, 0.2):
        flag = (x["ret3"] < train_q(x["ret3"], q)) & (x["doi3"] < train_q(x["doi3"], q)) & (x["funding"] < 0)
        n_events[f"flush q={q}"] = {k: int(flag.loc[a:b].sum()) for k, (a, b) in S.items()}
    for q in (0.8, 0.9):
        flag = (x["ret7"] > train_q(x["ret7"], q)) & (x["funding"] > train_q(x["funding"], q)) & (x["doi7"] > 0)
        n_events[f"crowded q={q}"] = {k: int(flag.loc[a:b].sum()) for k, (a, b) in S.items()}

    # C6: version B's next-day return by funding tercile (training terciles) and OI direction, when B holds bitcoin
    nxt = base.shift(-1)
    held = df["share"] > 0
    t1, t2 = train_q(x["funding"], 1 / 3), train_q(x["funding"], 2 / 3)
    terc = pd.cut(x["funding"], [-np.inf, t1, t2, np.inf], labels=["low", "mid", "high"])
    c6 = {}
    for k, (a, b) in S.items():
        w = pd.DataFrame({"r": nxt, "t": terc, "oi_up": x["doi7"] > 0})[held].loc[a:b].dropna()
        c6[k] = {f"funding_{g}": {"days": int(len(v)), "mean_bp": round(float(v.mean() * 1e4), 2),
                                  "t": round(float(v.mean() / v.std() * np.sqrt(len(v))), 2) if len(v) > 2 else None}
                 for g, v in w.groupby("t", observed=True)["r"]}
        c6[k].update({f"oi7_{'up' if g else 'down'}": {"days": int(len(v)), "mean_bp": round(float(v.mean() * 1e4), 2)}
                      for g, v in w.groupby("oi_up")["r"]})

    # V6: does positioning predict next-7-day realised volatility beyond HAR?
    rv2 = x["rv2"]
    y = np.log(sum(rv2.shift(-j) for j in range(1, 8)))
    har = pd.DataFrame({"log_rv_1d": np.log(rv2), "log_rv_7d": np.log(rv2.rolling(7).mean()),
                        "log_rv_30d": np.log(rv2.rolling(30).mean())})
    extra = pd.DataFrame({"funding": x["funding"], "abs_funding": x["funding"].abs(), "doi7": x["doi7"],
                          "basis": x["basis"], "ls_ratio": x["ls_ratio"]})
    v6 = compare(y, har, extra, S, lag=7)
    wk = x.index.day_of_week >= 5
    weekend = {"abs_funding_bp_weekend": float(x["funding"].abs()[wk].mean() * 1e4),
               "abs_funding_bp_weekday": float(x["funding"].abs()[~wk].mean() * 1e4),
               "rv_weekend_over_weekday": float(np.sqrt(rv2[wk].mean() / rv2[~wk].mean()))}

    E.log_trials("m6_btc_positioning", res)
    E.save("m6_btc_positioning", {"families": res, "version_B_benchmark": base_stats, "event_counts": n_events,
                                  "trend_confirmation": c6, "volatility_prediction": v6, "weekend": weekend,
                                  "data_coverage": {"funding_first": str(x["funding"].first_valid_index()),
                                                    "oi_first": str(x["oi"].first_valid_index())}})
    print("B", {k: round(v["sharpe"], 2) for k, v in base_stats.items()})
    for r in res:
        p = r["configs"][r["pick"]]
        print(r["family"], r["pick"], {k: round(p[k].get("sharpe", np.nan), 2) for k in p}, "p",
              round(r["oos_p_value"], 3), [k[:2] for k, v in r["checks"].items() if v])
        for n, c in r["configs"].items():
            print("   ", n, {k: round(c[k].get("sharpe", np.nan), 2) for k in c})
    print(n_events)
    print(c6)
    print({k: (round(v["r2_base"], 3), round(v["r2_augmented"], 3), round(v["p_new_not_better"], 3))
           for k, v in v6.items() if isinstance(v, dict) and "r2_base" in v}, v6["pass"], v6["coef_augmented"])
    print(weekend)
