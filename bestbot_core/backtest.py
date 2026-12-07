"""BestBot backtest and optimization (2026-12-07). PRE-REGISTERED here before the first run; selection uses training
data only.

The user asked: "get everything we learned so far, apply the best strategies ... give me the backtest leverage and
optimize everything".

SLEEVES: two fixed, tested rules. Their signal parameters are not re-optimized, because doing that on data already
studied would fit noise (see LEARNINGS.md).
  - US Tech 100 intraday momentum (HistData NSXUSD 1-minute), with or without the 1-sigma protective stop.
  - Bitcoin long-only trend, version B (Yahoo BTC-USD daily, the research snapshot plus forward days).
  Engines and costs are in bestbot_core/engines.py: 1 bp per side on US Tech 100, 10 bp on bitcoin, Capital.com's
  overnight fee on leveraged bitcoin, and margin stop-outs at a 50% margin level.
PORTFOLIO (bestbot_core/portfolio.py): a bitcoin sub-account with weight w and a US Tech 100 sub-account with 1 - w.
  Each runs at its own leverage, and both are reset to the weights on the first day of each month.
GRID (what is optimized): 1,056 combinations, of which 886 are distinct portfolios (corrected after the run: an
  arithmetic slip had said 1,031; the grid itself is as registered).
  - w in {0, 0.1, ..., 1};
  - bitcoin leverage in {1, 2, 3, 5, 10, 20};
  - US Tech 100 leverage in {1, 2, 3, 5, 10, 20, 50, 100};
  - the US stop {none, 1 sigma}.
SPLIT, on calendar days with both sleeves present:
  - TRAINING 2015-06-01..2020-12-31;
  - VALIDATION 2021-01-01..2022-12-31;
  - OUT-OF-SAMPLE 2023-01-01..2026-11-30.
SELECTION on training only, three risk profiles (ties go to the lower total leverage):
  - CONSERVATIVE: the highest training CAGR with a training max drawdown no worse than -20%;
  - BALANCED: the same with -35%;
  - AGGRESSIVE: the highest training CAGR with no drawdown limit (growth-optimal).
REPORTED for each profile, with no pass/fail:
  - CAGR, Sharpe, max drawdown and worst day in each window;
  - over monthly start dates 2015-06..2026-10, the share that lost 50% or 90% at some point;
  - the unleveraged 50/50 account (with the stop) for comparison;
  - the leverage curve of each sleeve alone.
CAVEATS
  - Both strategies were developed on this data, so even the out-of-sample window has been seen. The paper test
    from 2026-12-07 is the real test.
  - The costs are Capital.com-like assumptions.
  - EU retail accounts cap leverage at 20:1 on major indices and 2:1 on crypto.

  python -m bestbot_core.backtest      # writes BACKTEST_REPORT.md, results/backtest.json, config/profiles.json
"""
from __future__ import annotations

import itertools
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import engines as EN
from bestbot_core import portfolio as PF
from bot import crypto_trend_paper as CT
from qtr import intraday as I
from qtr import registry as REG

SPLIT = {"training": ("2015-06-01", "2020-12-31"), "validation": ("2021-01-01", "2022-12-31"),
         "out_of_sample": ("2023-01-01", "2026-11-30")}
FIRST, LAST = SPLIT["training"][0], SPLIT["out_of_sample"][1]
WEIGHTS = [round(x, 1) for x in np.linspace(0, 1, 11)]
LEV_BTC = [1, 2, 3, 5, 10, 20]
LEV_US = [1, 2, 3, 5, 10, 20, 50, 100]
STOPS = [0.0, 1.0]
PROFILES = {"conservative": -0.20, "balanced": -0.35, "aggressive": None}
REPORT = ROOT / "BACKTEST_REPORT.md"
OUT = ROOT / "results" / "backtest.json"
PROFILE_FILE = ROOT / "config" / "profiles.json"


def sleeves():
    """Daily returns of every sleeve version on the backtest window."""
    d, _ = I.quality_filter(I.load_histdata("NSXUSD"))
    inp = EN.us_inputs(d)
    us = {(lev, stop): PF.window(EN.us_daily(d, inp, lev, stop or None), FIRST, LAST) for lev in LEV_US for stop in STOPS}
    df, _ = EN.btc_inputs(CT.fetch_forward("BTC-USD", refresh=False)[0])
    btc = {}
    for lev in LEV_BTC:
        r, held = EN.btc_daily(df, lev, with_held=True)
        btc[lev] = (PF.window(r, FIRST, LAST), PF.window(held, FIRST, LAST))
    return us, btc


def evaluate(r: pd.Series) -> dict:
    out = {k: PF.stats(PF.window(r, *v)) for k, v in SPLIT.items()}
    out["full"] = PF.stats(r)
    return out


def select(rows: list[dict], dd_limit) -> dict:
    ok = [x for x in rows if dd_limit is None or x["training"]["max_drawdown"] >= dd_limit]
    return max(ok, key=lambda x: (x["training"]["cagr"], -(x["lev_btc"] * x["w_btc"] + x["lev_us"] * (1 - x["w_btc"]))))


def pct(x, d=1):
    return f"{x:+.{d}%}"


def money(mult):
    return f"${100 * mult:,.0f}" if mult >= 0.01 else "wiped out"


def main():
    us, btc = sleeves()
    rows = []
    for w, lb, lu, st in itertools.product(WEIGHTS, LEV_BTC, LEV_US, STOPS):
        rb, held = btc[lb]
        r = PF.combine(rb, us[(lu, st)], w, held, lb)
        rows.append({"w_btc": w, "lev_btc": lb, "lev_us": lu, "us_stop_sigma": st, **evaluate(r)})
    distinct = len({(x["w_btc"], x["lev_btc"] if x["w_btc"] > 0 else 0, x["lev_us"] if x["w_btc"] < 1 else 0,
                     x["us_stop_sigma"] if x["w_btc"] < 1 else 0) for x in rows})
    chosen = {name: select(rows, lim) for name, lim in PROFILES.items()}
    ref = next(x for x in rows if x["w_btc"] == 0.5 and x["lev_btc"] == 1 and x["lev_us"] == 1 and x["us_stop_sigma"] == 1.0)
    picks = {**chosen, "reference_1x": ref}
    for name, x in picks.items():
        rb, held = btc[x["lev_btc"]]
        r = PF.combine(rb, us[(x["lev_us"], x["us_stop_sigma"])], x["w_btc"], held, x["lev_btc"])
        x["start_risk"] = PF.start_risk(r, FIRST, "2026-10-31")
    curves = {"US Tech 100 (no stop)": {}, "US Tech 100 (1-sigma stop)": {}, "Bitcoin trend": {}}
    for lev in LEV_US:
        for st, key in ((0.0, "US Tech 100 (no stop)"), (1.0, "US Tech 100 (1-sigma stop)")):
            r = PF.combine(btc[1][0] * 0, us[(lev, st)], 0.0)
            curves[key][lev] = {**PF.stats(r), **PF.start_risk(r, FIRST, "2026-10-31")}
    for lev in LEV_BTC:
        r = btc[lev][0]
        curves["Bitcoin trend"][lev] = {**PF.stats(r), **PF.start_risk(r, FIRST, "2026-10-31")}

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    json.dump({"created_utc": now, "split": SPLIT, "grid_size": len(rows), "distinct": distinct, "picks": picks,
               "curves": {k: {str(l): v for l, v in c.items()} for k, c in curves.items()}},
              open(OUT, "w"), indent=1, default=float)
    PROFILE_FILE.write_text(json.dumps({
        "created_utc": now, "selected_on": f"training {SPLIT['training'][0]}..{SPLIT['training'][1]}",
        "note": "Chosen by bestbot_core/backtest.py; see BACKTEST_REPORT.md. Paper results count from 2026-12-07.",
        "profiles": {k: {f: picks[k][f] for f in ("w_btc", "lev_btc", "lev_us", "us_stop_sigma")} for k in picks}},
        indent=1))
    write_report(picks, curves, len(rows), distinct, now)
    for name in PROFILES:
        x = chosen[name]
        REG.log_experiment("bestbot-opt", "portfolio-leverage", f"BestBot {name} profile",
                           {f: x[f] for f in ("w_btc", "lev_btc", "lev_us", "us_stop_sigma")},
                           "HistData NSXUSD 1-minute + Yahoo BTC-USD daily, 2015-06..2026-11",
                           {"is_sharpe": x["training"]["sharpe"], "validation_sharpe": x["validation"]["sharpe"],
                            "oos_sharpe": x["out_of_sample"]["sharpe"], "training_cagr": x["training"]["cagr"]},
                           "candidate", notes=f"chosen on training from {len(rows)} combinations ({distinct} distinct)")
    print(REPORT.read_text(encoding="utf-8"))


def write_report(picks, curves, n, distinct, now):
    names = {"conservative": "Conservative", "balanced": "Balanced", "aggressive": "Aggressive",
             "reference_1x": "1:1 reference"}
    L = [f"# BestBot backtest: leverage and optimization",
         "",
         f"*Generated {now} by `bestbot_core/backtest.py` (the method is pre-registered in its docstring). "
         "Backtests are not a forecast. Both strategies were developed on this data, so even the 2023–26 window has "
         "been seen; the paper test from 2026-12-07 is the real test. This is research, not investment advice.*",
         "",
         "## What was optimized",
         f"- **{n:,} combinations** ({distinct:,} distinct portfolios). The grid varies four things:",
         "  - the share of the account in bitcoin (0–100% in steps of 10%);",
         "  - bitcoin leverage (1–20x);",
         "  - US Tech 100 leverage (1–100x);",
         "  - the US Tech 100 stop (on or off).",
         "- **The signals themselves were not re-tuned.** Re-fitting them on data we've already studied would fit noise.",
         "- **Each profile was chosen on 2015–2020 only,** then checked on 2021–22 and 2023–26.",
         "- **Costs:** 1 bp per side on US Tech 100 and 10 bp on bitcoin, both multiplied by the leverage.",
         "- **Overnight fee:** Capital.com's fee applies to leveraged bitcoin, on the full position, at (T-bill + 4%) a year.",
         "- **Margin stop-outs:** a position closes when it loses half its margin, watched on minute data for US Tech 100.",
         "",
         "## The profiles",
         "| Profile | In bitcoin | Bitcoin leverage | US Tech 100 leverage | US Tech 100 stop |",
         "|---|---|---|---|---|"]
    for k, x in picks.items():
        L.append(f"| {names[k]} | {x['w_btc']:.0%} | {x['lev_btc']}:1 | {x['lev_us']}:1 | "
                 f"{'1 sigma' if x['us_stop_sigma'] else 'none'} |")
    L += ["", "## Results by period (yearly growth, worst drop, Sharpe)",
          "| Profile | 2015–20 (training) | 2021–22 (validation) | 2023–26 (out of sample) | $100 from 2015-06 |",
          "|---|---|---|---|---|"]
    for k, x in picks.items():
        cells = [f"{pct(x[w]['cagr'])}, {pct(x[w]['max_drawdown'], 0)}, {x[w]['sharpe']:.2f}"
                 for w in ("training", "validation", "out_of_sample")]
        L.append(f"| {names[k]} | {' | '.join(cells)} | {money(x['full']['final'])} |")
    L += ["", "## Risk across start dates (monthly starts 2015-06 to 2026-10, held to 2026-11)",
          "| Profile | Starts that lost 50% at some point | Starts that lost 90% | Median yearly growth |",
          "|---|---|---|---|"]
    for k, x in picks.items():
        s = x["start_risk"]
        L.append(f"| {names[k]} | {s['share_lost_50']:.0%} | {s['share_lost_90']:.0%} | {pct(s['median_cagr'])} |")
    L += ["", "## Each strategy alone at each leverage (2015-06 to 2026-11)",
          "| Strategy | Leverage | Yearly growth | Worst drop | $100 became | Starts that lost 90% |",
          "|---|---|---|---|---|---|"]
    for key, c in curves.items():
        for lev, s in c.items():
            L.append(f"| {key} | {lev}:1 | {pct(s['cagr'])} | {pct(s['max_drawdown'], 0)} | {money(s['final'])} | "
                     f"{s['share_lost_90']:.0%} |")
    L += ["", "## Read this before using leverage",
          "- **Leverage multiplies losses as well as gains.** The worst drops above are what actually happened in the "
          "backtest, and a live drop can be deeper.",
          "- **Your account may cap leverage.** EU retail accounts allow at most 20:1 on major indices and 2:1 on "
          "crypto.",
          "- **Overnight fees:** bitcoin above 1:1 pays them every night; US Tech 100 pays none, because it is flat "
          "every night.",
          "- **The profiles are chosen on 2015–2020.** How they did afterwards is the honest part of this report.",
          ""]
    REPORT.write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    main()
