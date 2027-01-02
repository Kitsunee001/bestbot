"""Ether and XRP trend alerts for BESTBOT+ (2026-12-07, the user's decision).

THE RULE: bitcoin's version B, unchanged. The share of the 9 trend and breakout rules that are long after each daily
close is the share of the coin's money to hold, at 1:1 (no leverage, so no overnight fee on Capital.com). Iteration 29
tested it on ether and XRP: Sharpe 1.00 and 0.70 over their histories; iteration 31's BESTBOT+ backtest holds them at
7.5% of the account each.

THE PAUSE (2027-01-01, the user's decision; iteration 53): while bitcoin's rule and ether's rule have moved together over
the last 180 days (correlation above 0.70), ether and XRP stay in cash. In the backtest it took the coins' Sharpe from
0.69 to 0.79 since 2023; small and not proven.

ALERTS: once a UTC day, right after the bitcoin check (after 00:10 UTC), each coin's target is checked. A change, or
the first target, goes to your phone; "no change" stays on the console. Each alert gives the size in Capital.com's
minimum steps (ETH 0.001, XRP 1) and the loss a repeat of the coin's worst day would cause (ether -43% on 12 March
2020, XRP -55% intraday on 23 December 2020).
ORDERS (2026-12-18, the user's go-ahead): each target is published for the phone app (bestbot_core/intents.py), which
places it on Capital.com (ETHUSD, XRPUSD) under the same worst-day cap as bitcoin (bot/capital_com.py
COIN_WORST_DAY_PCT). The PC has no epics for them, so BestBot.exe still only alerts.
DATA: Yahoo daily bars (ETH-USD and XRP-USD from 2017), cached in data/raw/forward/; missing days come from
Coinbase when Yahoo fails (bestbot_core/backup_prices.py).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FORWARD = ROOT / "data" / "raw" / "forward"
COINS = {"ETH-USD": {"name": "Ether", "lot": 0.001, "worst_day": 0.43, "spread_bp": 10.5},
         "XRP-USD": {"name": "XRP", "lot": 1.0, "worst_day": 0.55, "spread_bp": 41.4}}
LINK_DAYS, LINK_LIMIT = 180, 0.70
LINK_FROM = "2026-12-31"                                # the first daily close the live pause decides on
LINK_COST = {"BTC-USD": 5.3e-4, "ETH-USD": 5.8e-4}      # half the spread, paid on each change, as tested
LINK_FEE = 0.000616438                                  # a night
FOOT = ("The BestBot phone app places its trades by itself while it is running. "
        "Reminder, not an error: this strategy isn't proven to make money.")


def coin_prices(coin: str, refresh: bool = True) -> tuple[pd.DataFrame, str]:
    from qtr.data import download_yahoo
    path = FORWARD / f"yahoo_{coin}.csv"
    try:
        df, note = download_yahoo(coin, start="2017-01-01", refresh=refresh, cache_dir=FORWARD), (
            "updated" if refresh else "cached")
    except Exception as e:                                  # offline: the last download
        if not path.exists():
            raise
        df, note = pd.read_csv(path, index_col=0, parse_dates=True), f"cached (update failed: {type(e).__name__})"
    if refresh:                                             # Yahoo down or behind: fill from Coinbase (2026-12-09)
        from bestbot_core import backup_prices
        try:
            df, extra = backup_prices.extend(df, coin)
            note = note if extra in ("up to date", "no backup") else f"{note}; {extra}"
        except Exception as e:
            note = f"{note}; Coinbase backup failed ({type(e).__name__})"
    today = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    df = df[(df.index < today) & (df["close"] > 0)].copy()             # complete days only
    for c in ("open", "high", "low"):
        df[c] = df[c].where(df[c] > 0, df["close"])
    if "volume" not in df:
        df["volume"] = 0.0
    return df, note


def coin_target(coin: str, refresh: bool = True) -> dict:
    """Version B's share for one coin from its latest complete daily bar."""
    from bot import crypto_trend_paper as CT
    df, note = coin_prices(coin, refresh)
    x = CT.instrument(df[["open", "high", "low", "close", "volume"]].fillna(0.0), coin)
    names, longs, shorts, votes = {}, [], [], []
    for num, name, fam, fn, sp in CT.trend_rules():
        p = np.nan_to_num(np.asarray(fn(x), float))
        votes.append(p[-1] > 0)
        names[num] = name
        (longs if p[-1] > 0 else shorts if p[-1] < 0 else []).append(name)
    return {"date": str(df.index[-1].date()), "share": float(np.mean(votes)), "close": float(df["close"].iloc[-1]),
            "long": longs, "short": shorts, "data": note}


def rule_result(close: pd.Series, share: pd.Series, cost: float) -> pd.Series:
    """The coin rule's result each day, after its costs: the share held since yesterday's close times today's change."""
    held = share.shift(1).fillna(0.0)
    return held * close.pct_change().fillna(0.0) - cost * held.diff().abs().fillna(0.0) - LINK_FEE * held


def rule_results(fill: bool = False) -> pd.DataFrame:
    """Bitcoin's and ether's rule results on the saved prices, for the days both have. fill: with the days Yahoo lacks
    from Coinbase, as the targets have them (the saved files hold Yahoo's days only)."""
    from bestbot_core import backup_prices
    from bot import crypto_trend_paper as CT
    more = (lambda df, coin: backup_prices.extend(df, coin)[0]) if fill else (lambda df, coin: df)
    out = {}
    for coin, df in (("BTC-USD", CT.prices("BTC-USD", more(CT.fetch_forward("BTC-USD", refresh=False)[0], "BTC-USD"))),
                     ("ETH-USD", more(coin_prices("ETH-USD", refresh=False)[0], "ETH-USD"))):
        x = CT.instrument(df[["open", "high", "low", "close", "volume"]].fillna(0.0), coin)
        out[coin] = rule_result(pd.Series(x["C"], index=x["dates"]), CT.versions(x)[3], LINK_COST[coin])
    return pd.DataFrame(out).dropna()


def link(day: str, results: pd.DataFrame | None = None) -> float | None:
    """How closely the two rules moved together over the LINK_DAYS days to `day` (1 = as one). 0 when one of them did
    nothing all that time; None when the prices of that day are missing."""
    r = rule_results(fill=True) if results is None else results
    r = r[:day]
    if len(r) < LINK_DAYS or str(r.index[-1].date()) != str(day):
        return None
    a, b = r.iloc[-LINK_DAYS:].to_numpy().T
    return float(np.corrcoef(a, b)[0, 1]) if np.ptp(a) > 0 and np.ptp(b) > 0 else 0.0


def order_money(usd: float, share: float, step: float) -> float:
    """The coin's money to size its order with (2026-12-25, your decision that every strategy can trade on a small
    account). With at least half of the rules long, a target under Capital.com's smallest order (`step`, in dollars)
    becomes that order, if it is at most a quarter larger than all of the coin's money. 1.2 steps leave room for the
    price to rise before the phone looks; the phone rounds down to one."""
    lift = share >= 0.5 and step <= 1.25 * usd and usd * share < 1.2 * step
    return 1.2 * step / share if lift else usd


def too_small(usd: float, share: float, step: float) -> bool:
    """The last target was too small to buy, so there is nothing to sell. 0.8: the price may have risen since a purchase."""
    return share * order_money(usd, share, step) < 0.8 * step


def size_note(coin: str, usd_target: float, price: float) -> str:
    c = COINS[coin]
    if usd_target <= 0:
        return ""
    step = c["lot"] * price
    n = math.floor(usd_target / step + 1e-9)
    if n == 0:
        return (f"That's below Capital.com's smallest {c['name']} trade ({c['lot']:g}, about ${step:,.2f}): at this "
                "account size, hold none (sell any you have).")          # a target: "skip it" read as "keep" on a SELL
    held = n * step
    worst = held * c["worst_day"]
    return (f"In Capital.com's minimum steps: hold {n * c['lot']:g} {coin.split('-')[0]} in total (about ${held:,.2f}). "
            f"No stop-loss in this strategy: a repeat of {c['name']}'s worst day (-{c['worst_day']:.0%}) would cost about ${worst:,.2f}.")


def coin_message(coin: str, prev: float | None, t: dict, usd: float) -> tuple[str, str]:
    name = COINS[coin]["name"]
    now = f"{t['share']:.0%} of your {name} money (${t['share'] * usd:,.2f} of ${usd:,.2f})"
    step = COINS[coin]["lot"] * t["close"]
    money = order_money(usd, t["share"], step)
    note = size_note(coin, t["share"] * money, t["close"]) if t["share"] > 0 else ""
    if prev is None:
        title = f"{name}: target {t['share']:.0%} of your {name} money"
    elif abs(prev - t["share"]) < 1e-9:
        title = f"{name}: no change, hold {t['share']:.0%}"
    elif t["share"] > prev and "hold none" in note:              # a BUY title over "hold none" invites a round-up
        title = f"{name}: no trade at your size (trend {t['share']:.0%}, was {prev:.0%})"
    elif t["share"] > prev:
        title = f"{name}: BUY up to {t['share']:.0%} (was {prev:.0%})"
    elif too_small(usd, prev, step):
        title = f"{name}: nothing to sell at your size (trend {t['share']:.0%}, was {prev:.0%})"
    else:
        title = f"{name}: SELL down to {t['share']:.0%} (was {prev:.0%})"
    body = (f"Target: {now}. {len(t['long'])} of 9 trend rules are long after the {t['date']} close "
            f"({name} ${t['close']:,.4g}).{t.get('paused', '')} The size uses no leverage; keep your account's leverage setting as it is. {note} {FOOT}").replace("  ", " ")
    return title, body


def make_pass(s: dict, target_fn=coin_target, A=None, link_fn=link):
    """alt_pass(st, out, now_utc, force, ex) for the coins in s["alt_usd"] ({coin: dollars at 1:1})."""

    def alt_pass(st: dict, out, now_utc: pd.Timestamp, force: bool = False, ex=None) -> None:
        today = str(now_utc.date())
        if not force and (now_utc.hour, now_utc.minute) < (0, 10):
            return
        want_day = str((now_utc.normalize() - pd.Timedelta(days=1)).date())
        for coin, usd in s.get("alt_usd", {}).items():
            key = f"alt_{coin}"
            if not force and st.get(f"{key}_checked") == today:
                continue
            try:
                t = target_fn(coin)
            except Exception as e:                          # one coin's data failing never stops the others
                print(f"  {COINS[coin]['name']}: data not available ({type(e).__name__}: {e}); retrying later",
                      flush=True)
                continue
            if t["date"] < want_day and not force:
                continue                                    # the source hasn't published yesterday's bar yet
            if (st.get("alt_link") or [None])[0] != t["date"]:
                try:
                    now = link_fn(t["date"])
                    if now is None:
                        print(f"  Ether and XRP pause: no price for {t['date']}; the last decision stays", flush=True)
                except Exception as e:
                    now = None
                    print(f"  Ether and XRP pause not computed ({type(e).__name__}: {e})", flush=True)
                if now is not None:                         # else the last decision stays: a missing price never trades
                    st["alt_link"] = [t["date"], now]
            linked = (st.get("alt_link") or [None, 0.0])[1]
            if linked > LINK_LIMIT:
                t = {**t, "share": 0.0, "paused": f" Paused: ether and bitcoin move together ({linked:.2f} over "
                                                  f"{LINK_DAYS} days, limit {LINK_LIMIT:.2f}), so none is held."}
            prev = st.get(f"{key}_share")
            if (st.get(f"{key}_logged") or [None])[0] != t["date"] or st[f"{key}_logged"][1] != t["share"]:
                from bestbot_core import decisions as D                     # once per bar and target (audit log)
                D.safely(lambda: D.append({**D.bitcoin(t, prev, FORWARD / f"yahoo_{coin}.csv", market=coin),
                                           "link": st.get("alt_link")}))
                st[f"{key}_logged"] = [t["date"], t["share"]]
            title, body = coin_message(coin, prev, t, usd)
            changed = prev is not None and abs(prev - t["share"]) > 1e-9
            out.send(title, body, "alt", {"coin": coin, "share": t["share"], "prev": prev, "bar": t["date"]},
                     push=changed or prev is None)
            st[f"{key}_share"], st[f"{key}_checked"] = t["share"], today
            if A is not None:                               # hosted: published for the phone (bestbot_core/intents.py)
                A.trade(ex, coin, f"{COINS[coin]['name']} trend", t["share"],
                        order_money(usd, t["share"], COINS[coin]["lot"] * t["close"]),
                        f"target {t['share']:.0%} after the {t['date']} close{t.get('paused', '')}")

    return alt_pass


def wrap_btc_pass(A, s: dict, alt_pass=None) -> None:
    """Run the ether/XRP check right after BestBot's daily bitcoin check (bot.alerts stays unchanged)."""
    from bestbot_core.live import _orig
    btc_pass = _orig(A, "btc_pass")
    if not s.get("alt_usd"):
        A.btc_pass = btc_pass
        return
    alt_pass = alt_pass or make_pass(s, A=A)

    def btc_and_alts(st, out, usd, now_utc, force=False, ex=None):
        btc_pass(st, out, usd, now_utc, force=force, ex=ex)
        alt_pass(st, out, now_utc, force, ex)

    A.btc_pass = btc_and_alts
