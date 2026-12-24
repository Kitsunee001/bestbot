"""The slow US Tech 100 holding (iteration 48, S3; Islam chose "Add it, up to 40%" on 24 December 2026).

THE RULE: hold the QQQ fund (it follows the Nasdaq-100) at 1:1, long or cash, no stop-loss. Size = 10% a year divided by
the yearly volatility of the last 20 daily returns, at most 1, times the share of the account ("slow_us" in
config/bot.json, 0 = off). Decided once a day at 15:30 New York (12:30 on half days) from closes up to the day before: the test also traded a
full day after its signal. It earns the market's normal rise and predicts nothing.

ONLY WITHOUT AN OVERNIGHT FEE: with Capital.com's leveraged fee the gain is gone, so the phone refuses it unless the
account's leverage for shares is 1:1 (phone/follower.py). It gives way when cash is short: the phone buys only with free
cash, after setting aside the margin of a US Tech 100 trade (reserve_usd, bestbot_core/intents.py).
"""
from __future__ import annotations

import math

import pandas as pd

from bestbot_core.altcoins import FORWARD
from bot import nyse

KEY, NAME, LOT, WORST_DAY = "QQQ", "US Tech 100 slow holding", 0.01, 0.12        # worst day: 16 March 2020
TARGET_VOL, DAYS, COST, WORST_DROP = 0.10, 20, 3.2e-4, -0.31      # the worst drop of the research backtest on ^NDX
NY = "America/New_York"


def size(closes: pd.Series) -> float:
    """Share of the holding's money after the last close given: 0 to 1, 0 when it can't be computed."""
    vol = float(closes.iloc[-DAYS - 1:].pct_change().iloc[1:].std()) * 252 ** 0.5 if len(closes) > DAYS else math.nan
    return min(1.0, TARGET_VOL / vol) if vol > 0 else 0.0


def closes(day: pd.Timestamp, refresh: bool = True) -> pd.Series:
    """QQQ's daily closes, dividends included, up to the session before `day`."""
    from qtr.data import download_yahoo
    df = download_yahoo(KEY, start="2026-09-01", refresh=refresh,
                        cache_dir=FORWARD / "slow_us")            # its own copy: other strategies keep years of QQQ
    return df["close"][(df.index < day) & (df["close"] > 0)]


def returns(c: pd.Series) -> pd.Series:
    """Daily returns of the holding at 1:1, as researched: sized after one close, traded at the next, 3.2 bp a side."""
    held = pd.Series([size(c.iloc[:i + 1]) for i in range(len(c))], c.index).shift(2).fillna(0.0)
    return held * c.pct_change().fillna(0.0) - held.diff().abs().fillna(0.0) * COST


def make_pass(s: dict, A, closes=closes, now=lambda: pd.Timestamp.now(tz="UTC")):
    from bestbot_core import decisions as D
    usd = s["account_usd"] * s["slow_us"]

    def slow_pass(st: dict, out) -> None:
        t = now().tz_convert(NY)
        day = t.tz_localize(None).normalize()
        h = 12 if nyse.is_early_close(day) else 15          # half an hour before the close, which is at 13:00 on half days
        if not (h, 30) <= (t.hour, t.minute) < (h, 55) or st.get("qqq_checked") == str(day.date()) or not nyse.is_session(day):
            return
        c = closes(day)
        if not len(c) or c.index[-1] != nyse.previous_session(day):
            print(f"  {NAME}: yesterday's close isn't published yet; retrying later", flush=True)
            return
        share, price, prev = round(size(c), 4), float(c.iloc[-1]), st.get("qqq_share")
        units = math.floor(share * usd / price / LOT + 1e-9) * LOT
        D.safely(lambda: D.append({"id": f"{KEY} {day.date()}", "market": KEY, "bar": str(c.index[-1].date()),
                                   "previous": prev, "intended": share, "signal": "10% yearly volatility target",
                                   "status": "unchanged" if prev == share else "changed", "source": "Yahoo QQQ daily",
                                   "values": {"close": price, "usd": usd, "units": units},
                                   "inputs": {"closes": [float(x) for x in c.iloc[-DAYS - 1:]]}}))
        text = (f"Target: {units:.2f} QQQ (about ${units * price:,.2f}): {share:.0%} of ${usd:,.2f}, from the last 20 days' "
                "swings. At 1:1, no leverage and no stop-loss; it uses only cash the other strategies leave free. "
                f"A repeat of QQQ's worst day (-{WORST_DAY:.0%}) would cost about ${units * price * WORST_DAY:,.2f}.")
        out.send(f"{NAME}: hold {units:.2f} QQQ", text, "slow_us", {"share": share, "prev": prev, "units": units},
                 push=units != (st.get("qqq_units") or 0.0))
        st.update(qqq_share=share, qqq_units=units, qqq_checked=str(day.date()))
        A.trade(None, KEY, NAME, share, usd, f"{share:.0%} after the {c.index[-1].date()} close")

    return slow_pass


def wrap(A, s: dict, slow_pass=None) -> None:
    """Runs after the daily bitcoin check, on the same looks. Off (slow_us 0 or missing): nothing changes."""
    if not s.get("slow_us"):
        return
    slow_pass, before = slow_pass or make_pass(s, A), A.btc_pass

    def btc_and_slow(st, out, usd, now_utc, force=False, ex=None):
        try:
            before(st, out, usd, now_utc, force=force, ex=ex)
        finally:
            try:
                slow_pass(st, out)
            except Exception as e:                          # noqa: BLE001 (never holds up the other strategies)
                print(f"  {NAME}: {type(e).__name__}: {e}; retrying later", flush=True)

    A.btc_pass = btc_and_slow
