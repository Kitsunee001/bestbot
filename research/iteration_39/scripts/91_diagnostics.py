"""Diagnostics on the families that reached "promising" (run after 90_summary.py). Information only: nothing here
changes a verdict.
  1. Is the portfolio gain more than equity exposure? Compare a 10% buy-and-hold index slice with the candidate.
  2. Which positioning feature carries the volatility forecast (module 6, V6)? Drop one feature at a time."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import btc as B, evaluate as E  # noqa: E402
from lib.hold import close_to_close  # noqa: E402
from lib.markets import index_frame  # noqa: E402
from lib.predict import compare  # noqa: E402

if __name__ == "__main__":
    out = {}
    bench = B.sleeve(B.trend_b())
    a, b = E.SPLIT["out_of_sample"]
    idx = bench.loc[a:b].index
    for sym in ("QQQ", "SPY"):
        fr = index_frame(sym).loc["2002-07-30":]
        bh = close_to_close(fr, pd.Series(1.0, index=fr.index))[0].reindex(idx).fillna(0.0)
        out[f"10pct_buy_and_hold_{sym}"] = E.stats(0.9 * bench.loc[a:b] + 0.1 * bh, ppy=365)
    out["benchmark"] = E.stats(bench.loc[a:b], ppy=365)

    x = B.binance_daily()
    rv2 = x["rv2"]
    y = np.log(sum(rv2.shift(-j) for j in range(1, 8)))
    har = pd.DataFrame({"log_rv_1d": np.log(rv2), "log_rv_7d": np.log(rv2.rolling(7).mean()),
                        "log_rv_30d": np.log(rv2.rolling(30).mean())})
    feats = {"funding": x["funding"], "abs_funding": x["funding"].abs(), "doi7": x["doi7"], "basis": x["basis"],
             "ls_ratio": x["ls_ratio"]}
    abl = {}
    for k, v in feats.items():
        r = compare(y, har, pd.DataFrame({k: v}), E.POSITIONING_SPLIT)
        abl[f"only_{k}"] = {p: round(r[p]["mse_ratio_aug_over_base"], 4) for p in ("validation", "out_of_sample")}
    out["v6_single_feature_mse_ratio"] = abl
    E.save("diagnostics", out)
    print(json.dumps({k: (round(v["sharpe"], 3), round(v["cagr"], 4), round(v["max_drawdown"], 3)) if "sharpe" in v else v
                      for k, v in out.items()}, indent=1))
