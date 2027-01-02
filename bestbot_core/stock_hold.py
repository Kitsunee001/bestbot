"""The 14-stock holding (Islam, 2 January 2027: "add the stock rotation you tested", then "I meant holding"). Off: "stocks"
is 0 in config/bot.json.

THE RULE: the same money in each of the 14 stocks (bot/capital_com.py, STOCK_WORST_DAY_PCT), always held at 1:1, no
stop-loss, no switching and no signal. Once a day at 15:30 New York (12:30 on half days) the phone moves a stock back to its
share when it is off by more than rebalance_min_usd.

NOT PROVEN: the 14 were picked knowing they had won. Held, they made 51% a year from 2023 to 2026 and lost 34% in 2022.

ONLY WITHOUT AN OVERNIGHT FEE, like the slow QQQ holding: the phone refuses it unless the account's leverage for shares is
1:1, and buys only with free cash after the margin of a US Tech 100 trade (phone/follower.py, fund_units).
BEFORE SWITCHING ON: read the 14 market codes and smallest orders on the account; the codes here are the tickers, unchecked.
"""
from __future__ import annotations

import pandas as pd

from bestbot_core.altcoins import FORWARD
from bot import nyse
from bot.capital_com import STOCK_WORST_DAY_PCT

TICKERS = tuple(STOCK_WORST_DAY_PCT)
NAME = "14-stock holding"
WORST_DAY, WORST_DROP = 0.131, -0.385                           # the 14 together, 2011-26: 16 March 2020; November 2021-22
NY = "America/New_York"


def closes(day: pd.Timestamp, refresh: bool = True) -> pd.DataFrame:
    """The 14 daily closes, dividends included, up to the session before `day`."""
    from qtr.data import download_yahoo
    df = pd.DataFrame({t: download_yahoo(t, start="2026-09-01", refresh=refresh, cache_dir=FORWARD / "stocks")["close"]
                       for t in TICKERS})
    return df[df.index < day]


def returns(c: pd.DataFrame) -> pd.Series:
    """Daily returns at 1:1 of the same money in each."""
    return c.pct_change(fill_method=None).mean(axis=1).fillna(0.0)


def make_pass(s: dict, A, closes=closes, now=lambda: pd.Timestamp.now(tz="UTC")):
    usd = s["account_usd"] * s["stocks"]

    def stock_pass(st: dict, out) -> None:
        t = now().tz_convert(NY)
        day = t.tz_localize(None).normalize()
        h = 12 if nyse.is_early_close(day) else 15
        if not (h, 30) <= (t.hour, t.minute) < (h, 55) or st.get("stocks_checked") == str(day.date()) or not nyse.is_session(day):
            return
        for k in TICKERS:
            A.trade(None, k, f"{NAME}: {k}", 1.0, usd / len(TICKERS), "always held")
        out.send(f"{NAME}: ${usd:,.2f}", f"${usd / len(TICKERS):,.2f} in each of {', '.join(TICKERS)}, at 1:1 and without a "
                 f"stop-loss. A repeat of their worst day together (-{WORST_DAY:.0%}) would cost about ${usd * WORST_DAY:,.2f}.",
                 "stocks", {"usd": usd}, push=st.get("stocks_usd") != usd)
        st.update(stocks_usd=usd, stocks_checked=str(day.date()))
        closes(day)             # last: only the health check and the portfolio halt need the prices

    return stock_pass


def wrap(A, s: dict, stock_pass=None) -> None:
    """Runs after the daily bitcoin check, on the same looks. Off (stocks 0 or missing): nothing changes."""
    if not s.get("stocks"):
        return
    stock_pass, before = stock_pass or make_pass(s, A), A.btc_pass

    def btc_and_stocks(st, out, usd, now_utc, force=False, ex=None):
        try:
            before(st, out, usd, now_utc, force=force, ex=ex)
        finally:
            try:
                stock_pass(st, out)
            except Exception as e:                          # noqa: BLE001 (never holds up the other strategies)
                print(f"  {NAME}: {type(e).__name__}: {e}", flush=True)

    A.btc_pass = btc_and_stocks
