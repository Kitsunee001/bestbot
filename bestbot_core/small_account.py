"""A $20 account (2026-12-07, user question: "calculate the best path from here for an account that only has 20
dollars"). Written before the run. DIAGNOSTIC: nothing is selected or tuned; the paths are BestBot's existing
profiles.

WHY: with $20, Capital.com's minimum trade sizes matter as much as the strategy.
  - US Tech 100: 0.001 contract. At about 26,900 that is a $26.91 position, more than the whole account.
  - Bitcoin: 0.0001 BTC, about $4.63 at $46,289.
  These are the minimums on Capital.com's market pages; the bot reads the exact values from the API.
PATHS (the same rules and signals as BestBot):
  0. cash: wait and paper-trade first ($20 stays $20);
  1. bitcoin trend only at 1:1;
  2. conservative: 70% bitcoin at 1:1, 30% US Tech 100 at 3:1 with the 1-sigma stop;
  3. balanced: 60% bitcoin at 2:1, 40% US Tech 100 at 5:1 with the stop;
  4. aggressive: 100% bitcoin at 3:1 (over the EU retail cap of 2:1 on crypto);
  5. 1:1 reference: 50/50 at 1:1 with the stop.
ACCOUNT MODEL, in dollars, with positions rounded DOWN to whole minimum lots:
  - Bitcoin: units = lots of 0.0001 BTC worth w x equity x leverage x share, chosen at each daily close. Costs: 10 bp
    per side on every change. Above 1:1, an overnight fee of (T-bill + 4%) / 360 per night on the position. Margin
    stop-out when equity falls to 50% of the position's margin (position / leverage), checked on the day's low.
  - US Tech 100: each trade is lots of 0.001 contract worth (1 - w) x equity x leverage, using the day's opening
    level and the day's starting equity. The trade's net return is the research engine's (1 bp per side, 1 bp slippage
    on stop fills).
  - Equity never goes below 0.
WINDOW: only data after the profiles were chosen.
  - Monthly starts 2021-01..2025-11 for 1 year; 2021-01..2023-11 for 3 years.
  - Overlapping windows, so the starts are not independent samples.
REPORTED per path:
  - the median, 10th and 90th percentile ending value;
  - the share of starts that ended below $20;
  - the share of starts that fell to $10 or less at some point;
  - how many days the US Tech 100 leg could not trade because its minimum was too big.
This is research, not investment advice.

  python -m bestbot_core.small_account
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import engines as EN
from bot import crypto_trend_paper as CT
from qtr import intraday as I

CASH = 20.0
LOT_US, LOT_BTC = 0.001, 0.0001
PATHS = {"cash (paper first)": None,
         "bitcoin trend only, 1:1": (1.0, 1, 0, 0.0),
         "conservative": (0.7, 1, 3, 1.0),
         "balanced": (0.6, 2, 5, 1.0),
         "aggressive (over EU cap)": (1.0, 3, 0, 0.0),
         "1:1 reference": (0.5, 1, 1, 1.0)}
OUT = ROOT / "results" / "small_account.json"
REPORT = ROOT / "SMALL_ACCOUNT.md"


def inputs():
    d, _ = I.quality_filter(I.load_histdata("NSXUSD"))
    inp = EN.us_inputs(d)
    trades = {stop: dict(zip(pd.DatetimeIndex(d.dates), EN.us_trades(d, inp, stop or None)))
              for stop in (0.0, 1.0)}
    opens = pd.Series(d.O[:, 0], index=pd.DatetimeIndex(d.dates))
    df, _ = EN.btc_inputs(CT.fetch_forward("BTC-USD", refresh=False)[0])
    return trades, opens, df


def run(path, start, months, trades, opens, df, cash=CASH):
    """(ending value, lowest value, US sessions skipped for size) of an account starting with `cash`."""
    if path is None:
        return cash, cash, 0
    w, lb, lu, stop = path
    end = start + pd.DateOffset(months=months) - pd.Timedelta(days=1)
    O, L, C, s, rf = (df[c].to_numpy(float) for c in ("O", "L", "C", "share", "rf"))
    idx = df.index
    i0, i1 = idx.searchsorted(start), idx.searchsorted(end, side="right")
    e, units, low, skipped = cash, 0.0, cash, 0
    tr = trades[stop]
    for i in range(i0, i1):
        day = idx[i]
        start_e = e
        if units > 0:                                   # bitcoin over the day
            c0 = C[i - 1]
            pos = units * c0
            fee = pos * (rf[i] + 0.04) / 360.0 if lb > 1 else 0.0
            p_stop = c0 - (e - 0.5 * pos / lb) / units  # equity at 50% of the position's margin
            if O[i] <= p_stop or L[i] <= p_stop:
                px = O[i] if O[i] <= p_stop else p_stop
                e += units * (px - c0) - 10e-4 * units * px - fee
                units = 0.0
            else:
                e += units * (C[i] - c0) - fee
        if lu and w < 1 and day in tr:                  # US Tech 100 trades during the session
            lot = LOT_US * opens[day]
            n = math.floor((1 - w) * start_e * lu / lot + 1e-9)
            if tr[day]:
                if n == 0:
                    skipped += 1
                for r in tr[day]:
                    e += n * lot * r
        e = max(e, 0.0)
        if w > 0 and e > 0:                             # bitcoin position for the next day, in whole lots
            lot_b = LOT_BTC * C[i]
            new = math.floor(w * e * lb * s[i] / lot_b + 1e-9) * LOT_BTC
            e -= 10e-4 * abs(new - units) * C[i]
            units = new
        elif e <= 0:
            units = 0.0
        low = min(low, e)
    return e, low, skipped


def summarize(rows, cash=CASH):
    ends = np.array([r[0] for r in rows]) * (CASH / cash)            # shown per $20 started
    lows = np.array([r[1] for r in rows]) * (CASH / cash)
    return {"starts": len(rows), "median": float(np.median(ends)), "p10": float(np.percentile(ends, 10)),
            "p90": float(np.percentile(ends, 90)), "worst": float(ends.min()), "best": float(ends.max()),
            "share_below_20": float((ends < CASH - 1e-9).mean()), "share_touched_10": float((lows <= 10.0).mean()),
            "us_sessions_skipped_avg": float(np.mean([r[2] for r in rows]))}


def main():
    trades, opens, df = inputs()
    starts = {12: pd.date_range("2021-01-01", "2025-11-01", freq="MS"), 36: pd.date_range("2021-01-01", "2023-11-01", freq="MS")}
    res = {str(h): {name: summarize([run(p, s, h, trades, opens, df) for s in st]) for name, p in PATHS.items()}
           for h, st in starts.items()}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    L = ["# A $20 account: what each path did (2021–2026)", "",
         "*From `bestbot_core/small_account.py` (written before the run; diagnostic, nothing tuned). Positions are "
         "rounded down to Capital.com's minimum lots: 0.001 US Tech 100 contract (about $26.91 today) and 0.0001 "
         "bitcoin (about $4.63). Only the 2021–2026 data the profiles weren't chosen on is used. The windows overlap, "
         "so they aren't independent. This is research, not investment advice.*", ""]
    for h in ("12", "36"):
        L += [f"## After {int(h) // 12} year{'s' if h == '36' else ''} ({res[h]['cash (paper first)']['starts']} monthly starts)",
              "| Path | Median ending value | Bad case (10th pct) | Good case (90th pct) | Ended below $20 | Fell to $10 at some point |",
              "|---|---|---|---|---|---|"]
        for name, s in res[h].items():
            L.append(f"| {name} | ${s['median']:,.2f} | ${s['p10']:,.2f} | ${s['p90']:,.2f} | "
                     f"{s['share_below_20']:.0%} | {s['share_touched_10']:.0%} |")
        L.append("")
    big = {str(h): {name: summarize([run(p, s, h, trades, opens, df, 100.0) for s in st], 100.0)
                    for name, p in PATHS.items()} for h, st in starts.items()}
    json.dump({"20": res, "100": big}, open(OUT, "w"), indent=1)
    L += ["## Does the small size hurt? Median ending value per $20 started",
          "| Path | 1 year, $20 account | 1 year, $100 account | 3 years, $20 account | 3 years, $100 account |",
          "|---|---|---|---|---|"]
    for name in PATHS:
        L.append(f"| {name} | ${res['12'][name]['median']:,.2f} | ${big['12'][name]['median']:,.2f} | "
                 f"${res['36'][name]['median']:,.2f} | ${big['36'][name]['median']:,.2f} |")
    L.append("")
    sk = res["12"]
    L += ["## The US Tech 100 minimum",
          f"- In the 1-year windows, the conservative path skipped about {sk['conservative']['us_sessions_skipped_avg']:.0f} "
          f"trading sessions a year with a signal, because its US Tech 100 position was smaller than one minimum lot. "
          f"The 1:1 reference skipped about {sk['1:1 reference']['us_sessions_skipped_avg']:.0f}.", ""]
    REPORT.write_text("\n".join(L), encoding="utf-8")
    print(REPORT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
