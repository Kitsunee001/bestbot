"""Paper test: US Tech 100 brackets out at 15:30 instead of 16:00 (2026-12-14, the user's go-ahead).

WHY: iteration 34 (quant-trend-research IT34_REPORT.md) ran 101 exit variants of the live brackets. Being flat at
15:30 did better than the live 16:00 exit in every period: no entry at the 15:30 check, and open trades closed at
15:30. Sharpe 1.09 / 1.58 / 0.92 against 1.09 / 1.37 / 0.75 for 2010-18 / 2019-22 / 2023-26. But the pre-registered
pick was another variant, so the backtest alone can't justify a switch. This forward test decides.
FROZEN RULE: both versions run the live bracket rule (engines.us_bracket_trades): stop 1 sigma, target 3R, the
opening-gap filter, 1:1, Capital.com costs. They use BestBot's saved QQQ minutes (bot/variant_paper.load_panel).
Results count from 2026-12-15. The rule code's fingerprint is saved in state/flat1530_paper/config.json.
DECISION (fixed now): the live exit moves to 15:30 on 2027-12-15 only if the 15:30 version made more over the year
AND its worst drop was no deeper. Otherwise 16:00 stays. There's an interim look on 2027-06-15, but no switch then.
The two versions differ only in the last half hour, so a year may show little.
LIVE ALERTS ARE UNCHANGED: this is paper only.

  python -m bestbot_core.flat1530_paper      # the comparison so far
"""
from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
START = pd.Timestamp("2026-12-15")
REVIEWS = ("2027-06-15", "2027-12-15")
LAST_BAR = 359                       # the 15:29 bar: its close is the 15:30 exit
CONFIG = ROOT / "state" / "flat1530_paper" / "config.json"
VERSIONS = (("16:00 (live)", None), ("15:30", LAST_BAR))


def fingerprint() -> str:
    from bestbot_core import engines as EN
    return hashlib.sha256(inspect.getsource(EN.us_bracket_trades).encode()).hexdigest()[:16]


def config(path: Path = CONFIG) -> dict:
    """The frozen settings, written once at the start."""
    if path.exists():
        return json.loads(path.read_text())
    cfg = {"start": str(START.date()), "reviews": list(REVIEWS), "last_bar": LAST_BAR, "fingerprint": fingerprint(),
           "rule": "on 2027-12-15 switch the live exit to 15:30 only if 15:30 made more over the year and its worst "
                   "drop was no deeper; otherwise 16:00 stays"}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=1))
    return cfg


def compute(panel=None) -> dict:
    """{version: {return, worst_drop, sessions, trades}} from START on, at 1:1."""
    from bestbot_core import brackets
    from bestbot_core import engines as EN
    from bestbot_core.health import drawdown
    if panel is None:
        from bot import variant_paper as VP
        panel, _bad = VP.load_panel()
    if panel is None:
        return {}
    inp = EN.us_inputs(panel)
    keep = pd.DatetimeIndex(panel.dates) >= START
    out = {}
    for name, lb in VERSIONS:
        tr = EN.us_bracket_trades(panel, inp, 3.0, 1.0, gap_min=brackets.GAP_MIN, last_bar=lb)
        r = pd.Series([float(np.prod([1 + x for x in t]) - 1) if t else 0.0 for t in tr],
                      index=pd.DatetimeIndex(panel.dates))[keep]
        out[name] = {"return": float(np.prod(1 + r.to_numpy()) - 1), "worst_drop": drawdown(r), "sessions": int(len(r)),
                     "trades": int(sum(len(t) for t, k in zip(tr, keep) if k))}
    return out


def summary_line(res: dict | None = None) -> str:
    res = compute() if res is None else res
    if not res or res["16:00 (live)"]["sessions"] == 0:
        return "Paper test, US Tech 100 out at 15:30 vs 16:00: starts 15 December."
    a, b = res["16:00 (live)"], res["15:30"]
    return (f"Paper test since 15 Dec, US Tech 100 out at 15:30 vs 16:00 (1:1): {b['return']:+.2%} vs "
            f"{a['return']:+.2%} over {a['sessions']} sessions (decision 2027-12-15).")


def main(argv=None) -> None:
    cfg = config()
    res = compute()
    print("Paper test: US Tech 100 brackets out at 15:30 vs the live 16:00 (since "
          f"{cfg['start']}, 1:1, saved QQQ minutes)")
    if fingerprint() != cfg["fingerprint"]:
        print("  WARNING: the bracket rule's code changed since the test started; the comparison is no longer frozen.")
    if not res:
        print("  No saved QQQ minutes yet.")
        return
    for name, r in res.items():
        print(f"  {name:13s} {r['return']:+7.2%}   worst drop {r['worst_drop']:+7.2%}   {r['trades']:3d} trades over "
              f"{r['sessions']} sessions")
    print(f"  Decision on {cfg['reviews'][1]} (look on {cfg['reviews'][0]}): {cfg['rule']}.")
    print("  Live alerts are unchanged. This is research, not investment advice.")


if __name__ == "__main__":
    main()
