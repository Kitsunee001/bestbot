"""Module 2: overnight gap reversal on QQQ (US Tech 100 underlying) and SPY (US 500 underlying), daily bars.
Pre-registered in RESEARCH_PLAN.md section 4. Run: python research/iteration_39/scripts/m2_gap_reversal.py"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import evaluate as E  # noqa: E402
from lib.intraday import open_to_close  # noqa: E402
from lib.markets import index_frame  # noqa: E402

KS = (0.5, 1.0, 1.5, 2.0)


def nb(names):
    return {n: [names[j] for j in (i - 1, i + 1) if 0 <= j < len(names)] for i, n in enumerate(names)}


def fade_family(fid, frame, sign, stress=False):
    z = frame["gap"] / frame["sd20"]
    cfg = {}
    for k in KS:
        if sign > 0:
            side = -(z > k).astype(float)
        elif sign < 0:
            side = (z < -k).astype(float)
        else:
            side = -np.sign(z) * (z.abs() > k)
        if stress:
            side = side * (frame["vix_prev"] > 20)
        cfg[f"k={k}"] = (lambda s: (lambda m: open_to_close(frame, s, m)))(side)
    hyp = {1: "fade positive gaps (short at the open)", -1: "fade negative gaps (long at the open)",
           0: "fade either side, only when VIX > 20"}[sign]
    return E.Family(fid, hyp, cfg, nb(list(cfg)))


def diagnostics(frame):
    """Information: open-to-close return by gap-z bucket (all years), and overlap with the live 0.12% gap filter."""
    z = frame["gap"] / frame["sd20"]
    b = pd.cut(z, [-np.inf, -2, -1.5, -1, -0.5, 0.5, 1, 1.5, 2, np.inf])
    g = frame.groupby(b, observed=True)["oc"]
    out = {str(k): {"days": int(v.count()), "mean_oc_bp": round(float(v.mean() * 1e4), 2),
                    "t": round(float(v.mean() / v.std() * np.sqrt(v.count())), 2)} for k, v in g}
    per = {}
    for name, (a, c) in E.SPLIT.items():
        w = frame.loc[a:c]
        zz = (w["gap"] / w["sd20"])
        per[name] = {"corr_gap_z_vs_oc": round(float(zz.corr(w["oc"])), 3),
                     "share_big_gaps_also_past_0.12pct": round(float((w["gap"].abs() > 0.0012)[zz.abs() > 1].mean()), 3)}
    return {"by_gap_z": out, "by_period": per}


if __name__ == "__main__":
    res, diag = [], {}
    for sym in ("QQQ", "SPY"):
        fr = index_frame(sym).loc["1999-03-10":]
        diag[sym] = diagnostics(fr)
        res.append(E.run_family(fade_family(f"F2.1-{sym}", fr, +1)))
        res.append(E.run_family(fade_family(f"F2.2-{sym}", fr, -1)))
        if sym == "QQQ":
            res.append(E.run_family(fade_family("F2.3-QQQ", fr, 0, stress=True)))
    E.log_trials("m2_gap_reversal", res)
    E.save("m2_gap_reversal", {"families": res, "diagnostics": diag})
    for r in res:
        p = r["configs"][r["pick"]]
        print(r["family"], r["pick"], {k: round(p[k].get("sharpe", np.nan), 2) for k in p},
              "n_oos", p["out_of_sample"].get("n_trades"), "p", round(r["oos_p_value"], 3), r["checks"])
    print(diag)
