"""Paper test: gold and silver on bitcoin's trend rule (2026-12-18, the user's request: "both", backtest and paper).

WHY: iteration 38 (pre-registered, 10 trials) found it the best near miss: Sharpe 0.42 in 2016-26 at a 3% a year fee,
not significant after the multiple-test correction. At Capital.com's published long overnight fee (0.0161% a night,
read 2026-12-18; another snapshot showed 0.0401%) it falls to 0.34 (0.09). Added as 10% of the account to BestBot's
crypto part, 2018-26: +0.4% a year, the same worst drop. Not traded: one minimum gold step (0.01 oz, about $36) or
silver step (1 oz, about $42) is far above 10% of a $20 or $100 account.
FROZEN RULE: BestBot's version B, unchanged, on GLD and SLV (Yahoo daily, total return, as in the backtest), half each,
1:1, 3 bp a side, 0.0161% a night on the position. Results count from START.
PAPER ONLY: nothing is traded and no live setting changes.

  python -m bestbot_core.metals_paper
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FORWARD = ROOT / "data" / "raw" / "forward"
START = pd.Timestamp("2026-12-18")          # results from the next session on
TICKERS = ("GLD", "SLV")
COST, FEE_NIGHT = 3e-4, 0.000161


def sleeve(df: pd.DataFrame) -> pd.Series:
    """Daily net return of version B on one market: the share decided at each close, held from the next day."""
    from bestbot_core.allstrats import share_b, sleeve_returns
    s = share_b(df, "metal")
    nights = pd.Series(df.index, index=df.index).diff().dt.days.fillna(1)
    return sleeve_returns(df, s, COST) - s.shift(1).fillna(0.0) * FEE_NIGHT * nights


def compute(frames: dict | None = None) -> dict:
    """{return, worst_drop, sessions, share} of the half-and-half basket since START (share: today's targets)."""
    from bestbot_core.allstrats import share_b
    from bestbot_core.health import drawdown
    if frames is None:
        from qtr.data import download_yahoo
        frames = {t: download_yahoo(t, start="2005-01-01", refresh=True, cache_dir=FORWARD) for t in TICKERS}
    rets = {t: sleeve(df[["open", "high", "low", "close", "volume"]].fillna(0.0)) for t, df in frames.items()}
    r = pd.concat(rets, axis=1).mean(axis=1).fillna(0.0)
    r = r[r.index > START]
    return {"return": float((1 + r).prod() - 1), "worst_drop": drawdown(r), "sessions": int(len(r)),
            "share": {t: float(share_b(df, "metal").iloc[-1]) for t, df in frames.items()}}


def summary_line(res: dict | None = None) -> str:
    res = compute() if res is None else res
    if not res or res["sessions"] == 0:
        return "Paper test, gold and silver trend: starts after 18 December."
    held = ", ".join(f"{t} {s:.0%}" for t, s in res["share"].items())
    return (f"Paper test since 18 Dec, gold and silver trend (1:1, with fees): {res['return']:+.2%} over "
            f"{res['sessions']} sessions, worst drop {res['worst_drop']:+.2%}; now holding {held}.")


def main(argv=None) -> None:
    print(summary_line())
    print("  Paper only: nothing is traded. This is research, not investment advice.")


if __name__ == "__main__":
    main()
