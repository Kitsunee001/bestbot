"""Strategy health (2026-12-09; the user asked for a warning when a strategy looks broken).

Once a day (with the daily summary), each live strategy's drop since 2026-12-07 is compared with the worst drop of
its whole backtest, both at 1:1 (before leverage):
  - bitcoin trend: version B on the saved Yahoo daily bars vs backtest sleeve P1 (worst -37%);
  - ether + XRP trend (if alt_coins is set): the same rule on each coin, equal weights, vs P2 (worst -31%);
  - US Tech 100 brackets on the saved QQQ minutes, with the gap filter if it is on, vs Q2 (worst -7%; Q1 without it).
Backtest worsts: results/all_strategies_backtest.json (iteration 31, full period). A strategy past its worst backtest
drop is outside the range it was tested in: a sign it may have stopped working. Discord gets one warning when that
happens (again only after it has recovered and falls past it again). Nothing here changes a signal or places an order.

  python -m bestbot_core.health      # print the table
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
START = pd.Timestamp("2026-12-07")
BACKTEST = ROOT / "results" / "all_strategies_backtest.json"


def drawdown(r: pd.Series) -> float:
    """Largest fall of the compounded value from its peak, counting the starting value (1.0) as a peak."""
    if r is None or len(r) == 0:
        return 0.0
    eq = np.cumprod(1.0 + np.asarray(r, float))
    peak = np.maximum.accumulate(np.maximum(eq, 1.0))
    return float(min((eq / peak - 1.0).min(), 0.0))


def worst_in_backtest(sleeve: str, path: Path = BACKTEST) -> float:
    if sleeve == "slow_us":                                 # tested in iteration 48, not in this file
        from bestbot_core import slow_us
        return slow_us.WORST_DROP
    if sleeve == "stocks":
        from bestbot_core import stock_hold
        return stock_hold.WORST_DROP
    return float(json.loads(path.read_text())["sleeves"][sleeve]["full"]["max_dd"])


def forward_returns(s: dict) -> dict[str, tuple[str, str, pd.Series]]:
    """key -> (name, backtest sleeve, daily returns at 1:1 since START) for the strategies the settings run."""
    from bestbot_core import brackets
    from bestbot_core import engines as EN
    from bestbot_core import performance as PF
    from bot import crypto_trend_paper as CT
    from bot import variant_paper as VP
    since = lambda r: r[r.index >= START]
    out = {}
    fwd, _note = CT.fetch_forward("BTC-USD", refresh=False)
    df, _ = EN.btc_inputs(fwd)
    out["btc"] = ("Bitcoin trend", "P1 bitcoin trend", since(EN.btc_daily(df, 1.0)))
    coins = list((s.get("alt_coins") or {}).keys())
    if coins:
        rs = [since(EN.btc_daily(PF.coin_inputs(c), 1.0, cost=PF.coin_cost(c))) for c in coins]
        out["alts"] = (" + ".join(c.split("-")[0].replace("ETH", "Ether") for c in coins) + " trend",
                       "P2 ether + XRP trend", pd.concat(rs, axis=1).mean(axis=1, skipna=True))
    panel, _bad = VP.load_panel()
    if panel is not None:
        gap = s.get("us100_gap_filter")
        r = EN.us_daily(panel, EN.us_inputs(panel), 1.0, 1.0, float(s.get("us100_target_r", 3.0)),
                        gap_min=brackets.GAP_MIN if gap else None)
        out["us100"] = ("US Tech 100 brackets", "Q2 US100 brackets + gap filter (1x)" if gap else
                        "Q1 US100 brackets (1x)", since(r))
    if s.get("slow_us"):
        from bestbot_core import slow_us
        tomorrow = pd.Timestamp.now().normalize() + pd.Timedelta(days=1)
        out["slow_us"] = (slow_us.NAME, "slow_us", since(slow_us.returns(slow_us.closes(tomorrow, refresh=False))))
    if s.get("stocks"):
        from bestbot_core import stock_hold
        tomorrow = pd.Timestamp.now().normalize() + pd.Timedelta(days=1)
        out["stocks"] = (stock_hold.NAME, "stocks", since(stock_hold.returns(stock_hold.closes(tomorrow, refresh=False))))
    return out


def check(s: dict) -> list[dict]:
    rows = []
    for key, (name, sleeve, r) in forward_returns(s).items():
        dd, limit = drawdown(r), worst_in_backtest(sleeve)
        rows.append({"key": key, "name": name, "days": int(len(r)), "drop": dd, "worst_backtest": limit,
                     "breached": dd < limit})
    return rows


def summary_line(rows: list[dict]) -> str:
    parts = [f"{r['name']} {r['drop']:.0%} (backtest worst {r['worst_backtest']:.0%})" for r in rows]
    bad = [r["name"] for r in rows if r["breached"]]
    tail = "all inside their tested range." if not bad else "PAST its backtest worst: " + ", ".join(bad) + "."
    return "Strategy health, drop since 7 Dec at 1:1: " + "; ".join(parts) + f"; {tail}"


def new_breaches(rows: list[dict], st: dict) -> list[dict]:
    """The strategies to warn about now; updates st["health_warned"] (re-armed once a strategy recovers)."""
    warned = set(st.get("health_warned", []))
    new = [r for r in rows if r["breached"] and r["key"] not in warned]
    st["health_warned"] = sorted({r["key"] for r in rows if r["breached"]})
    return new


def warning(r: dict) -> tuple[str, str]:
    return (f"BestBot warning: {r['name']} has dropped more than in its backtest",
            f"Since 7 December it has dropped {r['drop']:.0%} at 1:1 (before leverage); the worst drop in its whole "
            f"backtest was {r['worst_backtest']:.0%}. That is outside the range it was tested in, a sign it may have "
            "stopped working. Its alerts continue: review it before trading it further.")


def main() -> None:
    from bestbot_core import live
    rows = check(live.settings())
    for r in rows:
        print(f"{r['name']:28s} {r['days']:4d} days  drop {r['drop']:+7.1%}  backtest worst {r['worst_backtest']:+7.1%}"
              f"  {'PAST IT' if r['breached'] else 'inside'}")
    print(summary_line(rows))


if __name__ == "__main__":
    main()
