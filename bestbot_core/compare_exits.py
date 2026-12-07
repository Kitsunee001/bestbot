"""Both strategies running together, before and after the US Tech 100 exit change (2026-12-07). Diagnostic: the
profiles are the ones already chosen in bestbot_core/backtest.py (on 2015-2020); nothing is re-tuned.

  - "rule exits": US Tech 100 exits on the rule's own signals, with the 1-sigma stop where the profile has one. This
    is what the profiles were chosen with.
  - "stop + 1:3 target": iteration 25's brackets, now used by the alerts. A 1-sigma stop-loss and a take-profit at
    3x, with exits only at either or at the close.
Bitcoin is the trend rule (version B) in both. The account model, costs, fees and margin stop-outs are those of the
backtest (bestbot_core/engines.py, bestbot_core/portfolio.py).

  python -m bestbot_core.compare_exits
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd

from bestbot_core import engines as EN
from bestbot_core import portfolio as PF
from bestbot_core.backtest import FIRST, LAST, SPLIT
from bot import crypto_trend_paper as CT
from qtr import intraday as I


def main():
    profiles = json.loads((ROOT / "config" / "profiles.json").read_text())["profiles"]
    d, _ = I.quality_filter(I.load_histdata("NSXUSD"))
    inp = EN.us_inputs(d)
    df, _ = EN.btc_inputs(CT.fetch_forward("BTC-USD", refresh=False)[0])
    out = {}
    for name, p in profiles.items():
        rb, held = EN.btc_daily(df, p["lev_btc"], with_held=True)
        rb, held = PF.window(rb, FIRST, LAST), PF.window(held, FIRST, LAST)
        stop = p["us_stop_sigma"] or None
        versions = {"rule exits": EN.us_daily(d, inp, p["lev_us"], stop),
                    "stop + 1:3 target": EN.us_daily(d, inp, p["lev_us"], stop or 1.0, target_r=3.0)}
        out[name] = {}
        for label, ru in versions.items():
            ru = PF.window(ru, FIRST, LAST)
            r = PF.combine(rb, ru, p["w_btc"], held, p["lev_btc"])
            rows = {w: PF.stats(PF.window(r, *SPLIT[w])) for w in SPLIT}
            rows["full"] = PF.stats(r)
            rows["start_risk"] = PF.start_risk(r, FIRST, "2026-10-31")
            us_alone = PF.stats(PF.combine(rb * 0, ru, 0.0))
            rows["us_leg_alone"] = us_alone
            rows["corr_btc_us"] = float(rb.reindex(r.index).fillna(0).corr(ru.reindex(r.index).fillna(0)))
            out[name][label] = rows
    names = {"conservative": "Conservative", "balanced": "Balanced", "aggressive": "Aggressive",
             "reference_1x": "1:1 reference"}
    print("Both strategies together, $100 from 2015-06 (yearly growth / worst drop / Sharpe per period)\n")
    for name, v in out.items():
        p = profiles[name]
        print(f"{names[name]}: {p['w_btc']:.0%} bitcoin at {p['lev_btc']}:1 + {1 - p['w_btc']:.0%} US Tech 100 at "
              f"{p['lev_us']}:1")
        for label, x in v.items():
            cells = "  ".join(f"{w[:5]} {x[w]['cagr']:+6.1%} {x[w]['max_drawdown']:+5.0%} {x[w]['sharpe']:4.2f}"
                              for w in SPLIT)
            print(f"  {label:18s} {cells}  | $100 -> ${100 * x['full']['final']:,.0f} | starts losing 50%: "
                  f"{x['start_risk']['share_lost_50']:.0%}")
        print()
    json.dump(out, open(ROOT / "results" / "compare_exits.json", "w"), indent=1, default=float)


if __name__ == "__main__":
    main()
