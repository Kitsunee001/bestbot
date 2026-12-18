"""Module 3: does the European (DAX) opening, known before 09:30 New York, predict the US session?
Daily bars only (the intraday European-session parts need the PC's CFD minute data). Pre-registered in
RESEARCH_PLAN.md section 4. Run: python research/iteration_39/scripts/m3_european_session.py"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import data as D, evaluate as E  # noqa: E402
from lib.intraday import open_to_close  # noqa: E402
from lib.markets import index_frame  # noqa: E402
from lib.predict import compare  # noqa: E402


def foreign(sym: str) -> pd.DataFrame:
    """Same-date signals: open gap (open / previous close - 1) and close-to-close return, each z-scored by the sd of
    the 20 previous daily returns. Same-date European opens and Asian closes come before 09:30 New York."""
    d = D.yahoo_daily(sym)
    cc = d["close"].pct_change()
    sd = cc.rolling(20).std().shift()
    gap = d["open"] / d["close"].shift() - 1
    stale = (d["open"] - d["close"].shift()).abs() < 1e-9 * d["close"]
    rng = (d["high"] / d["low"] - 1).shift()
    return pd.DataFrame({"gap": gap.mask(stale), "z_gap": (gap / sd).mask(stale), "z_cc": cc / sd,
                         "prev_range": rng})


def nb(names):
    return {n: [names[j] for j in (i - 1, i + 1) if 0 <= j < len(names)] for i, n in enumerate(names)}


def fam(fid, hyp, us, sides: dict) -> E.Family:
    cfg = {k: (lambda s: (lambda m: open_to_close(us, s, m)))(s.reindex(us.index).fillna(0.0)) for k, s in sides.items()}
    return E.Family(fid, hyp, cfg, nb(list(cfg)))


if __name__ == "__main__":
    dax, nik = foreign("^GDAXI"), foreign("^N225")
    res, pred, diag = [], {}, {}
    for sym in ("QQQ", "SPY"):
        us = index_frame(sym).loc["1999-03-10":]
        z = dax["z_gap"].reindex(us.index)
        res.append(fam(f"F3.1-{sym}", "trade the US session in the direction of the DAX opening gap", us,
                       {f"k={k}": np.sign(z) * (z.abs() > k) for k in (0.5, 1.0, 1.5)}))
        res.append(fam(f"F3.2-{sym}", "trade the US session against the DAX opening gap", us,
                       {f"k={k}": -np.sign(z) * (z.abs() > k) for k in (0.5, 1.0, 1.5)}))
        zu = us["gap"] / us["sd20"]
        div = (np.sign(z) != np.sign(zu)) & (z.abs() > 0.5) & (zu.abs() > 0.5)
        res.append(fam(f"F3.3-{sym}", "Europe and US gaps disagree: follow one of them", us,
                       {"follow_europe": np.sign(z) * div, "follow_us_gap": np.sign(zu) * div}))
        za = nik["z_cc"].reindex(us.index)
        res.append(fam(f"F3.4-{sym}", "Nikkei's same-date return predicts the US session", us,
                       {f"{d}_k={k}": s * np.sign(za) * (za.abs() > k) for d, s in (("momentum", 1), ("reversal", -1))
                        for k in (0.5, 1.0)}))
        y = us["oc"].abs()
        base = pd.DataFrame({"sd20": us["sd20"], "abs_us_gap": us["gap"].abs()})
        extra = pd.DataFrame({"abs_dax_gap": dax["gap"].abs().reindex(us.index),
                              "dax_prev_range": dax["prev_range"].reindex(us.index)})
        pred[f"V3-{sym}"] = compare(y, base, extra, E.SPLIT)
        diag[sym] = {k: round(float(z.loc[a:c].corr(us["oc"].loc[a:c])), 4) for k, (a, c) in E.SPLIT.items()}
    res = [E.run_family(f) for f in res]
    E.log_trials("m3_european_session", res)
    E.save("m3_european_session", {"families": res, "volatility_prediction": pred,
                                   "corr_dax_gap_z_vs_us_open_to_close": diag})
    for r in res:
        p = r["configs"][r["pick"]]
        print(r["family"], r["pick"], {k: round(p[k].get("sharpe", np.nan), 2) for k in p},
              "n_oos", p["out_of_sample"].get("n_trades"), "p", round(r["oos_p_value"], 3),
              [k[:2] for k, v in r["checks"].items() if v])
    for k, v in pred.items():
        print(k, {a: (round(b["r2_base"], 3), round(b["r2_augmented"], 3), round(b["p_new_not_better"], 3))
                  for a, b in v.items() if isinstance(b, dict) and "r2_base" in b}, v["pass"])
    print(diag)
