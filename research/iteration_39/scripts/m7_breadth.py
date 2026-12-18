"""Module 7: breadth from ETFs (equal weight vs cap weight; semiconductors vs Nasdaq-100). Constituent-level breadth
is blocked (no point-in-time membership). Pre-registered in RESEARCH_PLAN.md section 4.
Run: python research/iteration_39/scripts/m7_breadth.py"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import data as D, evaluate as E  # noqa: E402
from lib.hold import close_to_close, weekly  # noqa: E402
from lib.markets import index_frame  # noqa: E402


def rel(a: str, b: str, idx, h: int) -> pd.Series:
    pa = D.yahoo_daily(a)["adjclose"].reindex(idx).ffill()
    pb = D.yahoo_daily(b)["adjclose"].reindex(idx).ffill()
    return pa.pct_change(h) - pb.pct_change(h)


def timing_family(fid, hyp, fr, a, b):
    cfg, names = {}, []
    for d, s in (("strong", 1), ("weak", -1)):
        for h in (21, 63):
            x = rel(a, b, fr.index, h)
            n = f"{d}_h={h}"
            cfg[n] = (lambda q: (lambda m: close_to_close(fr, q, m)))(weekly(((s * x) > 0).astype(float)))
            names.append(n)
    nb = {n: [m for m in names if m != n and (m.split("_")[0] == n.split("_")[0] or m.split("_")[1] == n.split("_")[1])]
          for n in names}
    return E.Family(fid, hyp, cfg, nb)


def breakout_family(fr):
    hi = fr["close"] >= fr["close"].rolling(63).max()
    cfg, weak, names = {}, {}, []
    for h in (21, 63):
        x = rel("QQQE", "QQQ", fr.index, h)
        for H in (5, 10):
            n = f"rel_h={h}_hold={H}"
            for good, store in ((True, cfg), (False, weak)):
                flag = hi & ((x > 0) if good else (x <= 0)) & x.notna()
                pos = flag.astype(float).rolling(H, min_periods=1).max().fillna(0.0)
                store[n] = (lambda q: (lambda m: close_to_close(fr, q, m)))(pos)
            names.append(n)
    nb = {n: [m for m in names if m != n and (m.split("_hold")[0] == n.split("_hold")[0] or m.endswith(n[-8:]))]
          for n in names}
    return E.Family("F7.3", "after a 63-day-high breakout in QQQ, hold only when breadth is strong", cfg, nb), weak


if __name__ == "__main__":
    spy = index_frame("SPY").loc["2003-05-01":]
    qqq_e = index_frame("QQQ").loc["2012-03-21":]
    qqq = index_frame("QQQ").loc["2000-06-05":]
    fams = [timing_family("F7.1-SPY", "hold SPY by equal-weight minus cap-weight momentum", spy, "RSP", "SPY"),
            timing_family("F7.1-QQQ", "hold QQQ by equal-weight minus cap-weight momentum", qqq_e, "QQQE", "QQQ"),
            timing_family("F7.2", "hold QQQ by semiconductors minus QQQ momentum", qqq, "SMH", "QQQ")]
    bo, weak = breakout_family(qqq_e)
    fams.append(bo)
    res = [E.run_family(f) for f in fams]
    weak_stats = {n: {k: E.stats(E.window(fn(1.0)[0], *v), E.window(fn(1.0)[1], *v)) for k, v in E.SPLIT.items()}
                  for n, fn in weak.items()}
    bh = {s: {k: E.stats(E.window(close_to_close(fr, pd.Series(1.0, index=fr.index))[0], *v)) for k, v in E.SPLIT.items()}
          for s, fr in (("SPY_from_2003", spy), ("QQQ_from_2012", qqq_e), ("QQQ_from_2000", qqq))}
    for r, key in zip(res, ("SPY_from_2003", "QQQ_from_2012", "QQQ_from_2000", "QQQ_from_2012")):
        o = r["configs"][r["pick"]]["out_of_sample"]["sharpe"]
        r["checks"]["M7_beats_buy_and_hold_oos"] = bool(o > bh[key]["out_of_sample"]["sharpe"])
    E.log_trials("m7_breadth", res)
    E.save("m7_breadth", {"families": res, "breakouts_with_weak_breadth": weak_stats, "buy_and_hold": bh})
    for r in res:
        p = r["configs"][r["pick"]]
        print(r["family"], r["pick"], {k: round(p[k].get("sharpe", np.nan), 2) for k in p}, "p",
              round(r["oos_p_value"], 3), [k[:2] for k, v in r["checks"].items() if v])
        for n, c in r["configs"].items():
            print("   ", n, {k: round(c[k].get("sharpe", np.nan), 2) for k in c}, round(c["out_of_sample"].get("exposure", 0), 2))
    print({n: {k: round(v[k].get("sharpe", np.nan), 2) for k in v} for n, v in weak_stats.items()})
    print({s: {k: round(v[k]["sharpe"], 2) for k in v} for s, v in bh.items()})
