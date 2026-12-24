"""Iteration 47, E1: does a faster entry earn more than today's 381 s? Paired, trade by trade, on real ticks. See PLAN.md.

  python research/iteration_47/03_tick_pairs.py <the cache folder of research/engineering/02_tick_delays.py, with trades.csv>
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

x = pd.read_csv(Path(sys.argv[1]) / "trades.csv", parse_dates=["date"])
rng, out = np.random.default_rng(47), {}
for period, g in (("2023-26", x[x.date >= "2023"]), ("2019-22", x[x.date < "2023"]), ("2019-26", x)):
    months = list(g.reset_index(drop=True).groupby(g.date.dt.to_period("M").to_numpy()).indices.values())
    draws = [np.concatenate([months[q] for q in rng.integers(len(months), size=len(months))]) for _ in range(10_000)]
    for kind, name in (("std", "1 bp a side"), ("spr", "tick spread")):
        late, tab = g[f"{kind}_381"].to_numpy() * 1e4, {}
        for dl in (5, 10, 20, 30, 60):
            v = g[f"{kind}_{dl}"].to_numpy() * 1e4 - late
            tab[f"{dl} s minus 381 s"] = [round(float(q), 2) for q in (v.mean(), *np.percentile([v[d].mean() for d in draws], [2.5, 97.5]))]
        out[f"{period}, {name}"] = {"trades": len(g), **tab}
by = x.assign(diff=(x.std_20 - x.std_381) * 1e4).groupby(x.date.dt.year)["diff"].mean().round(2)
out["20 s minus 381 s by year, bp a trade"] = {int(k): float(v) for k, v in by.items()}
(Path(__file__).parent / "results" / "tick_pairs.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
