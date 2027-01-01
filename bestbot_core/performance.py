"""Trade performance by market (2026-12-07, user request): win rate, profit factor, average risk:reward, maximum
drawdown and net P/L, separately for US Tech 100 and bitcoin. Read-only: nothing here trades.

Views, side by side:
  1. YOUR CAPITAL.COM TRADES.
     - Read from Capital.com's transaction history: closed trades and overnight fees, in your account's currency.
     - It uses your own connection, with the same live switches as 'capital'.
     - Trades you place by hand from the alerts count too.
     - Completed days are cached in state/capital/history/, which is never committed.
  2. BESTBOT'S ORDERS: the execution quality of the orders BestBot sent (logs/capital/orders.jsonl).
     - Slippage against the price requested, the spread and the execution time.
     - Worst-case losses against your limits.
  3. THE ALERTED TRADES (model, since 2026-12-07) and THE BACKTEST REFERENCE (2015-06..2026-10, saved in
     results/trade_stats.json).
     - Computed with the backtest's own engines, so real results can be checked against the expected range.

Definitions:
  - win rate: the share of closed trades with a gain;
  - profit factor: the sum of gains divided by the sum of losses;
  - average R:R (realized): the average gain divided by the average loss;
  - average result in R (US Tech 100): each result divided by its stop-loss distance; a full stop-loss is about -1R;
  - maximum drawdown: the largest fall of the cumulative result from its peak;
  - net P/L: closed trades plus overnight fees;
  - overnight: Capital.com's overnight charges (SWAP transactions), shown on their own; 'BestBot leverage' compares
    bitcoin's with its 2:1 paper account.

1:3 means risking 1 to aim for 3; it is not a 3x return. Most trades end at the stop-loss or at the 16:00 close (see
the backtest reference).

  python -m bestbot_core.performance               # everything (in live mode it asks for the live phrase)
  python -m bestbot_core.performance --orders <orders.jsonl>   # the phone's own order log ("Share the order log" in the
                                                   # app): its slippage, and its trades apart from yours
  python -m bestbot_core.performance --offline     # without connecting to Capital.com
  python -m bestbot_core.performance --reference   # recompute the backtest reference (from the source folder)
"""
from __future__ import annotations

import json
import math
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd

from bot import capital_com as CC

REFERENCE = ROOT / "results" / "trade_stats.json"
HISTORY = ROOT / "state" / "capital" / "history"
OUT = ROOT / "logs" / "capital" / "performance.json"
START = date(2026, 12, 7)                       # the day BestBot's paper and live tracking start
NAMES = {"US100": ("us tech 100", "us100", "nasdaq"), "BTCUSD": ("bitcoin", "btc"),
         "ETHUSD": ("ethereum",), "XRPUSD": ("xrp", "ripple"), "QQQ": ("qqq",)}     # not "ether": it is inside "Netherlands"
LABEL = {"US100": "US Tech 100", "BTCUSD": "Bitcoin", "ETHUSD": "Ether", "XRPUSD": "XRP",
         "QQQ": "US Tech 100 slow holding (QQQ)", "other": "Other markets (BestBot doesn't trade them)"}
COIN_KEYS = {"ETH-USD": "ETHUSD", "XRP-USD": "XRPUSD"}     # BESTBOT+ alt coins (alerts only; 2026-12-09)
COIN_SLIP_BP = 5.0                              # alt-coin cost a side = half Capital.com's spread + this
ASSUMED_BP = {"US100": 1.0, "BTCUSD": 10.0, "QQQ": 3.2}     # the backtest's cost a side against the mid (engines US_COST, BTC_COST)
MIN_FILLS = 30                                  # fills before the live cost says much about the backtest's assumption


# =============================================================================== statistics
def stats(pnls, r=None) -> dict:
    """Per-trade statistics of results in time order (money, percent or R; one unit throughout)."""
    x = np.asarray(list(pnls), float)
    if len(x) == 0:
        return {"trades": 0}
    wins, losses = x[x > 0], x[x < 0]
    gp, gl = float(wins.sum()), float(-losses.sum())
    eq = np.cumsum(x)
    peak = np.maximum.accumulate(np.r_[0.0, eq])[1:]
    out = {"trades": int(len(x)), "wins": int(len(wins)), "losses": int(len(losses)),
           "win_rate": float(len(wins) / len(x)),
           "profit_factor": gp / gl if gl > 0 else (math.inf if gp > 0 else math.nan),
           "avg_win": float(wins.mean()) if len(wins) else 0.0, "avg_loss": float(losses.mean()) if len(losses) else 0.0,
           "payoff": float(wins.mean() / -losses.mean()) if len(wins) and len(losses) else math.nan,
           "expectancy": float(x.mean()), "net": float(x.sum()), "max_drawdown": float(min((eq - peak).min(), 0.0)),
           "best": float(x.max()), "worst": float(x.min())}
    if r is not None and len(r):
        out["avg_r"] = float(np.mean(r))
    return out


def curve_drawdown(amounts) -> float:
    """Largest fall of a cumulative sum from its peak (starting at 0); 0 or negative."""
    eq = np.cumsum(np.asarray(list(amounts), float))
    if len(eq) == 0:
        return 0.0
    return float(min((eq - np.maximum.accumulate(np.r_[0.0, eq])[1:]).min(), 0.0))


def compounded_drawdown(r: pd.Series) -> float:
    eq = (1 + r).cumprod()
    return float((eq / eq.cummax().clip(lower=1.0) - 1).min()) if len(eq) else 0.0


# =============================================================================== model trades (backtest engines)
def us_bracket_details(d, inp, target_r: float = 3.0, stop_k: float = 1.0, gap_min: float | None = None,
                       last_bar: int | None = None) -> list[dict]:
    """Every US Tech 100 bracket trade at 1x, with its exit and its result in R. These are the same steps as
    bestbot_core.engines.us_bracket_trades (tests/test_performance.py checks the sums to 1e-12). gap_min: the live
    opening-gap filter (2026-12-09: the alerts use it since BESTBOT+, so the model column must
    too). last_bar: as in the engine (359 = out at 15:30)."""
    from bestbot_core import engines as EN
    cost, slip = EN.US_COST, EN.US_SLIP
    sigma, tw, top, bot = inp
    n = d.C.shape[1]
    end = n - 1 if last_bar is None else last_bar
    checks = [k for k in range(29, n - 30, 30) if k + 1 < end]
    out = []
    for i in range(len(d)):
        if np.isnan(sigma[i]).any():
            continue
        O, H, L, C = d.O[i], d.H[i], d.L[i], d.C[i]
        pc = d.prev_close[i] if np.isfinite(d.prev_close[i]) else O[0]
        pos, entry, stop, tgt, dist, last = 0, 0.0, np.nan, np.nan, np.nan, 0

        def scan(b0, b1):
            if b1 < b0:
                return None
            lo, hi, op = L[b0:b1 + 1], H[b0:b1 + 1], O[b0:b1 + 1]
            s_hit = lo <= stop if pos > 0 else hi >= stop
            t_hit = hi >= tgt if pos > 0 else lo <= tgt
            js = int(np.argmax(s_hit)) if s_hit.any() else None
            jt = int(np.argmax(t_hit)) if t_hit.any() else None
            if js is not None and (jt is None or js <= jt):
                px = min(op[js], stop) if pos > 0 else max(op[js], stop)
                return px * ((1 - slip) if pos > 0 else (1 + slip)), "stop"
            if jt is not None:
                return (max(op[jt], tgt) if pos > 0 else min(op[jt], tgt)), "target"
            return None

        def record(px, kind):
            ret = pos * (px / entry - 1) - 2 * cost
            out.append({"date": pd.Timestamp(d.dates[i]), "side": pos, "entry": float(entry), "exit": float(px),
                        "ret": float(ret), "dist": float(dist), "r": float(ret / dist), "kind": kind})

        for k in checks:
            if pos != 0:
                hit = scan(last, k)
                if hit is not None:
                    record(*hit)
                    pos = 0
            if pos == 0:
                c = C[k]
                ub, lb = top[i] * (1 + sigma[i, k]), bot[i] * (1 - sigma[i, k])
                want = 1 if c > ub else (-1 if c < lb else 0)
                if want and gap_min is not None and want * (O[0] / pc - 1) <= gap_min:
                    want = 0                        # the live opening-gap filter
                if want:
                    pos, entry = want, O[k + 1]
                    dist = stop_k * sigma[i, k]
                    stop = entry * (1 - pos * dist)
                    tgt = entry * (1 + pos * target_r * dist)
            last = k + 1
        if pos != 0:
            hit = scan(last, end)
            record(*(hit if hit is not None else (C[end], "close")))
    return out


def btc_episodes(df: pd.DataFrame, cost: float | None = None) -> tuple[list[dict], dict | None]:
    """Bitcoin trend trades at 1x: from the first day with a position to the day it is back to 0 (whose exit cost
    counts), as a % of the bitcoin money. (closed trades, the open one or None). Also used for ether and XRP, with
    their own cost a side."""
    from bestbot_core import engines as EN
    r, held = EN.btc_daily(df, 1.0, with_held=True, **({} if cost is None else {"cost": cost}))
    eps, cur = [], None
    for t in range(1, len(r)):
        h = float(held.iloc[t])
        if cur is None and h > 0:
            cur = {"start": r.index[t], "g": 1.0}
        if cur is not None:
            cur["g"] *= 1 + float(r.iloc[t])
            if h == 0:
                eps.append({"start": cur["start"], "end": r.index[t], "ret": cur["g"] - 1})
                cur = None
    return eps, ({"start": cur["start"], "ret": cur["g"] - 1} if cur else None)


def coin_inputs(coin: str, refresh: bool = False) -> pd.DataFrame:
    """An alt coin's daily bars with version B's share, in btc_inputs' format. The share is the one the live alerts
    use (the same 9 rules on the same Yahoo bars; checked equal on every day of history on 2026-12-09), with the pause
    from the day it went live (altcoins.LINK_FROM)."""
    from bestbot_core import altcoins
    from bestbot_core import engines as EN
    from bot import crypto_trend_paper as CT
    raw, _note = altcoins.coin_prices(coin, refresh)
    x = CT.instrument(raw[["open", "high", "low", "close", "volume"]].fillna(0.0), coin)
    pos = CT.versions(x)[3]
    idx = pd.DatetimeIndex(x["dates"])
    df = pd.DataFrame({"O": x["O"], "H": x["H"], "L": x["L"], "C": x["C"], "share": pos.to_numpy()}, index=idx)
    results = altcoins.rule_results()
    for day in idx[idx >= altcoins.LINK_FROM]:
        if (altcoins.link(str(day.date()), results) or 0.0) > altcoins.LINK_LIMIT:
            df.loc[day, "share"] = 0.0
    df["rf"] = EN.rf_annual(idx).to_numpy()
    return df


def coin_cost(coin: str) -> float:
    from bestbot_core import altcoins
    return (altcoins.COINS[coin]["spread_bp"] / 2 + COIN_SLIP_BP) / 1e4


def exit_shares(trades: list[dict]) -> dict:
    n = len(trades) or 1
    return {k: sum(t["kind"] == k for t in trades) / n for k in ("target", "stop", "close")}


def reference() -> dict:
    """The backtest reference per market (2015-06..2026-10), saved to results/trade_stats.json. Needs the minute
    data of the source folder."""
    from bestbot_core import engines as EN
    from bestbot_core.backtest import FIRST, LAST, SPLIT
    from bot import crypto_trend_paper as CT
    cfg = json.loads((ROOT / "config" / "bot.json").read_text())
    from bestbot_core import brackets, live
    prof = live.settings()                          # the configured profile, with btc_leverage if set
    target_r = float(cfg.get("us100_target_r", 3.0))
    d = EN.us_panel()
    inp = EN.us_inputs(d)
    live_rule = {"gap_min": brackets.GAP_MIN if prof.get("us100_gap_filter") else None,
                 "last_bar": 359 if prof.get("us100_exit_time") == "15:30" else None}    # as the alerts trade it
    us = [t for t in us_bracket_details(d, inp, target_r, **live_rule) if pd.Timestamp(FIRST) <= t["date"] <= pd.Timestamp(LAST)]
    oos = [t for t in us if t["date"] >= pd.Timestamp(SPLIT["out_of_sample"][0])]
    df, _ = EN.btc_inputs(CT.fetch_forward("BTC-USD", refresh=False)[0])
    eps, _open = btc_episodes(df)
    eps = [e for e in eps if pd.Timestamp(FIRST) <= e["start"] <= pd.Timestamp(LAST)]
    eps_oos = [e for e in eps if e["start"] >= pd.Timestamp(SPLIT["out_of_sample"][0])]
    lev_us, lev_btc = prof.get("lev_us") or 1, prof.get("lev_btc") or 1
    r_us = EN.us_daily(d, inp, lev_us, 1.0, target_r, **live_rule).loc[FIRST:LAST]
    r_b = EN.btc_daily(df, lev_btc).loc[FIRST:LAST]
    years = lambda r: max((r.index[-1] - r.index[0]).days / 365.25, 1e-9)
    oos0 = SPLIT["out_of_sample"][0]

    def sleeve(r, lev):
        o = r.loc[oos0:]
        return {"leverage": lev, "cagr": float((1 + r).prod() ** (1 / years(r)) - 1), "max_drawdown": compounded_drawdown(r),
                "cagr_out_of_sample": float((1 + o).prod() ** (1 / years(o)) - 1),
                "max_drawdown_out_of_sample": compounded_drawdown(o)}
    out = {"made_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "window": [FIRST, LAST],
           "out_of_sample_from": SPLIT["out_of_sample"][0], "profile": cfg.get("profile", "balanced"),
           "US100": {"rule": f"bracket: 1-sigma stop-loss, take-profit {target_r:g}R, else closed at "
                             f"{prof.get('us100_exit_time', '16:00')}{', opening-gap filter' if live_rule['gap_min'] else ''}; 1x",
                     "all": stats([t["ret"] * 100 for t in us], [t["r"] for t in us]),
                     "out_of_sample": stats([t["ret"] * 100 for t in oos], [t["r"] for t in oos]),
                     "exits": exit_shares(us), "exits_out_of_sample": exit_shares(oos),
                     "avg_stop_pct": float(np.mean([t["dist"] for t in us]) * 100), "sleeve": sleeve(r_us, lev_us)},
           "BTCUSD": {"rule": "trend version B: from the first day with a position until it is back to 0; 1x",
                      "all": stats([e["ret"] * 100 for e in eps]), "out_of_sample": stats([e["ret"] * 100 for e in eps_oos]),
                      "avg_days": float(np.mean([(e["end"] - e["start"]).days for e in eps])) if eps else 0.0,
                      "sleeve": sleeve(r_b, lev_btc)}}
    REFERENCE.parent.mkdir(parents=True, exist_ok=True)
    REFERENCE.write_text(json.dumps(out, indent=1, default=float))
    return out


def load_reference() -> dict | None:
    try:
        return json.loads(REFERENCE.read_text())
    except (OSError, ValueError):
        return None


def rr_note() -> str:
    """One sentence on what 1:3 meant in the backtest, for the daily US Tech 100 message ("" without the reference)."""
    ref = load_reference()
    try:
        u, x = ref["US100"]["all"], ref["US100"]["exits"]
    except (TypeError, KeyError):
        return ""
    return (f"1:3 means risking 1 to aim for 3, not a 3x return: in the backtest {x['target']:.0%} of trades reached "
            f"the take-profit, {x['stop']:.0%} the stop-loss and {x['close']:.0%} closed at the end of the day; the average trade "
            f"made {u['avg_r']:+.2f}R.")


def model_since(start: date = START) -> dict:
    """The alerted trades since `start`, in dollars at the sizes the alerts give (model prices and the backtest's
    costs, before your real fills)."""
    from bestbot_core import brackets
    from bestbot_core import engines as EN
    from bestbot_core import live
    from bot import crypto_trend_paper as CT
    from bot import variant_paper as VP
    s = live.settings()
    gap = brackets.GAP_MIN if s.get("us100_gap_filter") else None
    out = {}
    panel, _bad = VP.load_panel()
    us = []
    if panel is not None:
        for t in us_bracket_details(panel, EN.us_inputs(panel), s["us100_target_r"], gap_min=gap):
            if t["date"].date() >= start:
                n, level = live.us_lots(s["us100_usd"], t["entry"])
                if n:
                    us.append({**t, "usd": t["ret"] * n * live.LOT_US * level})
    out["US100"] = {**stats([t["usd"] for t in us], [t["r"] for t in us]), "exits": exit_shares(us) if us else {},
                    "list": us}
    fwd, _note = CT.fetch_forward("BTC-USD", refresh=False)
    df, _ = EN.btc_inputs(fwd)
    eps, open_ = btc_episodes(df)
    eps = [e for e in eps if e["start"].date() >= start]
    out["BTCUSD"] = {**stats([e["ret"] * s["btc_usd"] for e in eps]),
                     "open_trade_usd": open_["ret"] * s["btc_usd"] if open_ and open_["start"].date() >= start else None}
    for coin, usd in (s.get("alt_usd") or {}).items():         # BESTBOT+: ether / XRP at the sizes the alerts give
        key = COIN_KEYS.get(coin)
        if not key or not usd:
            continue
        eps, open_ = btc_episodes(coin_inputs(coin), coin_cost(coin))
        eps = [e for e in eps if e["start"].date() >= start]
        out[key] = {**stats([e["ret"] * usd for e in eps]),
                    "open_trade_usd": open_["ret"] * usd if open_ and open_["start"].date() >= start else None}
    return out


# =============================================================================== your Capital.com trades
def fetch_transactions(api, since: date, now: datetime | None = None, cache: Path = HISTORY) -> list[dict]:
    """Transactions from `since` to now, one UTC day per request (the docs give no maximum range); completed days are
    cached."""
    now = now or datetime.now(timezone.utc)
    out, day = [], since
    while day <= now.date():
        f = cache / f"transactions_{day.isoformat()}.json"
        done = day < now.date()
        if done and f.exists():
            txs = json.loads(f.read_text())
        else:
            end = f"{day.isoformat()}T23:59:59" if done else now.strftime("%Y-%m-%dT%H:%M:%S")
            txs = api.transactions(f"{day.isoformat()}T00:00:00", end)
            if done:
                cache.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps(txs))
        out += txs
        day += timedelta(days=1)
    return out


def market_of(name: str, names: dict) -> str:
    """The market key (US100, BTCUSD or "other") of a transaction's instrument name."""
    low = (name or "").lower()
    for key, full in names.items():
        if full and low == full.lower():
            return key
    for key, words in NAMES.items():
        if any(w in low for w in words):
            return key
    return "other"


def real_view(txs: list[dict], names: dict | None = None, limit_usd: float = 0.0, own: set | None = None) -> dict:
    """Per market: closed-trade statistics (non-zero TRADE amounts), fees, the drawdown of the cumulative result
    (trades and fees in time order) and net P/L, in the account's currency. own: the deals BestBot opened (its order
    log); with it, BestBot's own closed trades are counted apart from the ones placed by hand."""
    names = names or {}
    rows = sorted((t for t in txs if t.get("transactionType") in CC.TRADING_TX and CC.tx_time(t) is not None),
                  key=CC.tx_time)
    out = {}
    for key in (*NAMES, "other"):
        mine = [t for t in rows if market_of(t.get("instrumentName", ""), names) == key]
        trades = [CC.tx_amount(t) for t in mine if t.get("transactionType") == "TRADE" and CC.tx_amount(t) != 0]
        fees = sum(CC.tx_amount(t) for t in mine if t.get("transactionType") != "TRADE")
        overnight = [CC.tx_amount(t) for t in mine if t.get("transactionType") == "SWAP"]
        if not mine:
            out[key] = {"trades": 0, "overnight": 0.0, "overnight_charges": 0}
            continue
        v = stats(trades)
        v.update({"fees": fees, "overnight": sum(overnight), "overnight_charges": len(overnight),
                  "net": sum(trades) + fees, "max_drawdown": curve_drawdown([CC.tx_amount(t) for t in mine]),
                  "currency": next((t.get("currency") for t in mine if t.get("currency")), ""),
                  "first": CC.tx_time(mine[0]).isoformat(timespec="seconds"),
                  "last": CC.tx_time(mine[-1]).isoformat(timespec="seconds")})
        if own is not None:
            v["bestbot"] = stats([CC.tx_amount(t) for t in mine if t.get("transactionType") == "TRADE"
                                  and CC.tx_amount(t) != 0 and t.get("dealId") in own])
        if limit_usd > 0 and key == "US100":
            v["over_limit"] = sum(1 for p in trades if -p > limit_usd + 1e-9)
        out[key] = v
    return out


def hand_vs_alerts(txs: list[dict], model_list: list[dict], names: dict | None = None) -> dict:
    """US Tech 100, day by day (New York dates): the alerted trades (model result at the alert size, in $) against
    your closed Capital.com trades (account currency). Shows the alerts you didn't trade and the trades without an
    alert. Capital.com's history gives each closed trade's result, not its entry time or price, so this compares
    results per day (2026-12-09)."""
    names = names or {}
    real, model = {}, {}
    for t in txs:
        if t.get("transactionType") != "TRADE" or market_of(t.get("instrumentName", ""), names) != "US100":
            continue
        amt, when = CC.tx_amount(t), CC.tx_time(t)
        if amt != 0 and when is not None:
            real.setdefault(str(pd.Timestamp(when).tz_convert("America/New_York").date()), []).append(amt)
    for m in model_list or []:
        model.setdefault(str(pd.Timestamp(m["date"]).date()), []).append(m)
    rows = []
    for day in sorted(set(real) | set(model)):
        ms, rs = model.get(day, []), real.get(day, [])
        rows.append({"date": day, "alerts": len(ms), "alert_usd": float(sum(m["usd"] for m in ms)),
                     "alert_exits": [m["kind"] for m in ms], "yours": len(rs), "your_result": float(sum(rs))})
    both = [r for r in rows if r["alerts"] and r["yours"]]
    return {"rows": rows, "missed": [r["date"] for r in rows if r["alerts"] and not r["yours"]],
            "extra": [r["date"] for r in rows if r["yours"] and not r["alerts"]],
            "both_days": len(both), "both_alert_usd": float(sum(r["alert_usd"] for r in both)),
            "both_your_result": float(sum(r["your_result"] for r in both))}


def execution_view(log: Path = CC.ORDER_LOG, cfg: dict | None = None) -> dict:
    """Execution quality of the orders BestBot sent, per market."""
    cfg = cfg or CC.load_config()
    rows = []
    if log.exists():
        for line in log.read_text().splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    epics = {v: k for k, v in (cfg.get("epics") or {}).items() if v}
    out = {}
    for epic in sorted({r.get("epic") for r in rows if r.get("epic")}):
        fills = [r for r in rows if r.get("epic") == epic and r.get("dealStatus") == "ACCEPTED"]
        key = {"bitcoin": "BTCUSD", "us100": "US100"}.get(epics.get(epic, ""), epic)

        def col(name):
            return [float(r[name]) for r in fills if r.get(name) is not None]
        slip, spread, lat, wait = col("slippage_bp"), col("spread_bp"), col("latency_ms"), col("wait_s")
        cost = [float(r["slippage_bp"]) + float(r["spread_bp"]) / 2 for r in fills
                if r.get("slippage_bp") is not None and r.get("spread_bp") is not None]
        out[key] = {"orders": len(fills), "measured": len(slip),
                    "cost_bp_avg": float(np.mean(cost)) if cost else None, "assumed_bp": ASSUMED_BP.get(key),
                    "slippage_bp_avg": float(np.mean(slip)) if slip else None,
                    "slippage_bp_median": float(np.median(slip)) if slip else None,
                    "slippage_bp_worst": float(max(slip)) if slip else None,
                    "slippage_usd_total": float(sum(col("slippage_usd"))),
                    "spread_bp_avg": float(np.mean(spread)) if spread else None,
                    "latency_ms_avg": float(np.mean(lat)) if lat else None,
                    "latency_ms_max": float(max(lat)) if lat else None,
                    "latency_ms_median": float(np.median(lat)) if lat else None,
                    "latency_ms_p95": float(np.percentile(lat, 95)) if lat else None,
                    "wait_s_median": float(np.median(wait)) if wait else None,
                    "wait_s_max": float(max(wait)) if wait else None,
                    "deals": sorted({r["position_id"] for r in fills if r.get("position_id") and r.get("action") != "CLOSE"}),
                    "risk_usd_max": max(col("risk_usd"), default=None),
                    "stop_checks": {k: sum(1 for r in fills if r.get("stop_check") == k)
                                    for k in ("ok", "unread", "missing", "over the limit")},
                    "skipped": sum(1 for r in rows if r.get("epic") == epic and r.get("skipped")),
                    "unknown_outcome": sum(1 for r in rows if r.get("epic") == epic and r.get("error"))}
    return out


# =============================================================================== report
def fmt(v, kind: str) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "-"
    if kind == "pct":
        return f"{v:.0%}"
    if kind == "x":
        return "inf" if math.isinf(v) else f"{v:.2f}"
    if kind == "R":
        return f"{v:+.2f}R"
    if kind == "%":
        return f"{v:+.2f}%"
    return f"{v:+,.2f}"


def table(market: str, real: dict | None, model: dict | None, ref: dict | None, currency: str) -> list[str]:
    cols = [("your trades" + (f" ({currency})" if currency else ""), real, "money"),
            ("alerts since 12-07 ($)", model, "money"), ("backtest, % per trade", (ref or {}).get("all"), "%")]
    rows = [("closed trades", "trades", "n"), ("win rate", "win_rate", "pct"), ("profit factor", "profit_factor", "x"),
            ("average R:R (avg gain / avg loss)", "payoff", "x"), ("average gain", "avg_win", None),
            ("average loss", "avg_loss", None), ("average result in R", "avg_r", "R"),
            ("maximum drawdown", "max_drawdown", None), ("net P/L", "net", None)]
    lines = [f"  {'':36s}" + "".join(f"{c[0]:>26s}" for c in cols)]
    for label, key, kind in rows:
        cells = []
        for _name, data, unit in cols:
            if not data or not data.get("trades"):
                cells.append("-" if key != "trades" else "0")
                continue
            if unit == "%" and key in ("net", "max_drawdown"):   # sums of % per trade mislead: see the leverage line
                cells.append("-")
                continue
            v = data.get(key)
            if kind == "n":
                cells.append(f"{v:d}")
            elif kind in ("pct", "x", "R"):
                cells.append(fmt(v, kind))
            else:
                cells.append(fmt(v, "%" if unit == "%" else "money"))
        lines.append(f"  {label:36s}" + "".join(f"{c:>26s}" for c in cells))
    return lines


def show(res: dict) -> None:
    ref, real, model, exe = res.get("reference") or {}, res.get("real"), res.get("model") or {}, res.get("execution") or {}
    print("Trade performance by market (read-only; this is research, not investment advice)")
    if res.get("real_note"):
        print(f"  Your Capital.com trades: {res['real_note']}")
    coins = [k for k in COIN_KEYS.values() if k in model or ((real or {}).get(k) or {}).get("trades")]
    seen = lambda k: ((real or {}).get(k) or {}).get("trades") or k in exe
    for key in ("US100", "BTCUSD", *coins, *(k for k in ("QQQ", "other") if seen(k))):
        r = (real or {}).get(key) if real else None
        print(f"\n{LABEL[key]}")
        for line in table(key, r, model.get(key), ref.get(key), (r or {}).get("currency", "")):
            print(line)
        if r and (r.get("trades") or r.get("overnight_charges")):
            worst = f"; your worst trade {r['worst']:+,.2f}" if r.get("trades") else ""
            print(f"  fees: {r['fees']:+,.2f}, of which overnight {r.get('overnight', 0.0):+,.2f} "
                  f"({r.get('overnight_charges', 0)} charges){worst}"
                  + (f"; {r['over_limit']} closed trade(s) lost more than your per-trade limit" if r.get("over_limit")
                     else ""))
        if (r or {}).get("bestbot") is not None and r.get("trades"):
            b = r["bestbot"]
            print(f"  BestBot opened {b['trades']} of these {r['trades']} trades: {b.get('net', 0.0):+,.2f}; the other "
                  f"{r['trades'] - b['trades']} were placed by hand: {r['net'] - r['fees'] - b.get('net', 0.0):+,.2f}")
        rf = ref.get(key) or {}
        if key == "US100" and rf:
            x = rf.get("exits", {})
            print(f"  backtest: {x.get('target', 0):.0%} of trades reached the take-profit, {x.get('stop', 0):.0%} the "
                  f"stop-loss, {x.get('close', 0):.0%} closed at 16:00 (stop-loss on average {rf.get('avg_stop_pct', 0):.2f}% "
                  f"from the entry); out of sample {rf['out_of_sample'].get('win_rate', 0):.0%} winners, average "
                  f"{rf['out_of_sample'].get('avg_r', 0):+.2f}R")
        if key in COIN_KEYS.values():
            print("  the phone app places this coin's trades; the backtest reference covers US Tech 100 and bitcoin only "
                  "(iteration 29 on the full histories: ether Sharpe 1.00, XRP 0.70)")
        if key == "BTCUSD" and rf:
            print(f"  backtest: a trade lasts {rf.get('avg_days', 0):.0f} days on average; per-deal results on Capital.com "
                  "differ, because each resize is a separate deal")
        hv = res.get("hand_vs_alerts") if key == "US100" else None
        if hv and hv["rows"]:
            cur = (r or {}).get("currency", "") or "account currency"
            print(f"  your trades vs the alerts, day by day (alert results at the alert size in $; yours in {cur}):")
            print(f"    {'date':10s} {'alerts':>6s} {'alert result':>13s} {'your trades':>12s} {'your result':>12s}")
            for x in hv["rows"][-15:]:
                print(f"    {x['date']:10s} {x['alerts']:6d} {x['alert_usd']:+13,.2f} {x['yours']:12d} "
                      f"{x['your_result']:+12,.2f}")
            print(f"    days with both: {hv['both_days']} (alerts {hv['both_alert_usd']:+,.2f} $, yours "
                  f"{hv['both_your_result']:+,.2f}); alerts you didn't trade: {len(hv['missed'])}; trades without "
                  f"an alert: {len(hv['extra'])}. A big gap on days with both means late entries, worse prices or a "
                  "different size than the alert.")
        if rf.get("sleeve"):
            sl = rf["sleeve"]
            oos = (f"; out of sample (from {ref.get('out_of_sample_from', '')[:7]}) {sl['cagr_out_of_sample']:+.1%} a "
                   f"year, maximum drawdown {sl['max_drawdown_out_of_sample']:.0%}" if "cagr_out_of_sample" in sl else "")
            print(f"  backtest at {sl['leverage']:g}:1 ({res.get('profile', '')}), this market alone: {sl['cagr']:+.1%} a "
                  f"year since {ref['window'][0][:7]}, maximum drawdown {sl['max_drawdown']:.0%}{oos}")
            if key == "BTCUSD" and sl["leverage"] > 1:
                print("  (that uses the backtest's overnight fee, T-bill + 4% a year; at Capital.com's published 0.062% a "
                      "night bitcoin at 2:1 did worse: see 'BestBot leverage', menu 11)")
        e = exe.get(key)
        if e:
            if e["measured"]:
                print(f"  BestBot's orders: {e['orders']} filled; slippage {e['slippage_bp_avg']:+.2f} bp on average "
                      f"(median {e['slippage_bp_median']:+.2f}, worst {e['slippage_bp_worst']:+.2f}; "
                      f"{e['slippage_usd_total']:+,.2f} dollars in total), spread {e['spread_bp_avg']:.2f} bp, "
                      f"answer from Capital.com in {e['latency_ms_median']:.0f} ms (median; 95% within "
                      f"{e['latency_ms_p95']:.0f}, slowest {e['latency_ms_max']:.0f}), {e['wait_s_median']:.0f} s from reading "
                      f"the signal to sending (median; slowest {e['wait_s_max']:.0f})")
                if e.get("cost_bp_avg") is not None and e.get("assumed_bp"):
                    verdict = ("too few fills to judge yet" if e["measured"] < MIN_FILLS else
                               "within the backtest's assumption" if e["cost_bp_avg"] <= e["assumed_bp"] else
                               "ABOVE the backtest's assumption: the backtest overstates this strategy")
                    need = f", {MIN_FILLS} needed" if e["measured"] < MIN_FILLS else ""
                    print(f"  cost a side against the mid (half the spread + slippage): {e['cost_bp_avg']:.2f} bp; the "
                          f"backtest assumes {e['assumed_bp']:g} bp ({e['measured']} fills measured{need}: {verdict})")
            else:
                print(f"  BestBot's orders: {e['orders']} filled (before execution records began)")
            sc = e["stop_checks"]
            if any(sc.values()):
                print(f"  stop-loss read back: {sc['ok']} ok, {sc['unread']} not reported, {sc['missing']} missing, "
                      f"{sc['over the limit']} above the limit"
                      + (f"; largest planned worst case ${e['risk_usd_max']:,.2f}" if e.get("risk_usd_max") else ""))
    print("\nWin rate: share of trades with a gain. Profit factor: gains / losses. Average R:R: average gain / average "
          "loss. R: a result divided by its stop-loss distance. 1:3 means risking 1 to aim for 3, not a 3x return.")
    if ref:
        print(f"Backtest reference {ref['window'][0]}..{ref['window'][1]} (results/trade_stats.json); alerts: model "
              "prices and the backtest's costs, before your real fills.")


def compute(api=None, since: date = START, real_note: str = "", orders: Path | None = None) -> dict:
    cfg = CC.load_config()
    res = {"run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "since": since.isoformat(),
           "reference": load_reference(), "execution": execution_view(orders or CC.ORDER_LOG, cfg), "real": None, "real_note": real_note}
    try:
        res["profile"] = json.loads((ROOT / "config" / "bot.json").read_text()).get("profile", "")
    except (OSError, ValueError):
        res["profile"] = ""
    try:
        res["model"] = model_since(since)
    except Exception as e:                              # saved data missing: the other views still show
        res["model"], res["model_note"] = {}, f"{type(e).__name__}: {e}"
    if api is not None:
        try:
            names = {}
            for key, epic in (("US100", cfg["epics"].get("us100")), ("BTCUSD", cfg["epics"].get("bitcoin"))):
                if epic:
                    names[key] = (api.market(epic).get("instrument") or {}).get("name", "")
            txs = fetch_transactions(api, since)
            own = {d for e in res["execution"].values() for d in e["deals"]}
            res["real"] = real_view(txs, names, float(cfg.get("max_trade_risk_usd") or 0.0), own if orders else None)
            res["hand_vs_alerts"] = hand_vs_alerts(txs, (res.get("model") or {}).get("US100", {}).get("list", []),
                                                   names)
            if not any(v.get("trades") for v in res["real"].values()):
                res["real_note"] = f"no closed trade since {since.isoformat()} in Capital.com's history"
        except Exception as e:
            res["real_note"] = f"couldn't read Capital.com's history ({type(e).__name__}: {e})"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1, default=str))
    return res


def main(argv=None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--reference" in argv:
        ref = reference()
        u, b = ref["US100"], ref["BTCUSD"]
        print(f"Saved {REFERENCE}: US Tech 100 {u['all']['trades']} trades, win rate {u['all']['win_rate']:.0%}, "
              f"average {u['all']['avg_r']:+.2f}R; bitcoin {b['all']['trades']} trades, win rate {b['all']['win_rate']:.0%}")
        return
    api, note = None, ""
    if "--offline" not in argv:
        cfg = CC.load_config()
        try:
            api = CC.CapitalCom(CC.environment(cfg, "--i-understand-live-risk" in argv))
            api.login()
            print(f"Connected to the Capital.com {api.env_name.upper()} server (reading history only; no orders).")
        except Exception as e:                          # no switches or credentials: the other views still show
            api, note = None, f"not read ({type(e).__name__}: {e})"
    else:
        note = "not read (--offline)"
    orders = Path(argv[argv.index("--orders") + 1]) if "--orders" in argv else None
    if orders and not orders.exists():
        raise SystemExit(f"{orders} isn't there: share the order log from the phone app and save it to this PC first.")
    show(compute(api, real_note=note, orders=orders))


if __name__ == "__main__":
    main()
