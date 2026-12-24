"""Data quality gate (2026-12-14, the user's brief "Intelligence engine", part 5).

New entries need clean prices. Before each US Tech 100 check and each daily crypto target, the prices are checked.
When something looks wrong, that pass sends no new trade and Discord gets one warning a day per market. The next pass
tries again. Exits resting at Capital.com (the bracket stop-loss and take-profit) are untouched.

US Tech 100 (Yahoo QQQ 1-minute bars, up to the check minute):
  - prices positive, high >= low, the close inside the bar's range;
  - no 1-minute move above 3% (HistData Nasdaq 2010-2026: 99.99th percentile 0.54%, largest 2.94%);
  - no move from the open above 15% (largest 12.4%, March 2020); no opening gap above 10%;
  - no run of more than 20 unchanged minute closes (missing minutes are carried forward; the longest real run was 13).
Crypto (daily bars): no daily move above 60% (bitcoin's largest -37%), and the last complete day's close within 2%
  of Coinbase's (an independent source).
Handled elsewhere already:
  - Time zones and daylight saving: the feed converts Yahoo's timestamps to New York time.
  - Session boundaries: bars outside 09:30-16:00 are dropped.
  - Stale minutes: a check waits until its minute exists.
  - Missing crypto days: Coinbase fills them (bestbot_core/backup_prices.py).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MAX_MINUTE_MOVE, MAX_FROM_OPEN, MAX_GAP, MAX_FLAT_RUN = 0.03, 0.15, 0.10, 20
MAX_DAILY_MOVE, MAX_SOURCE_GAP = 0.60, 0.02


def minute_problems(O, H, L, C, upto: int, prev_close: float | None = None) -> list[str]:
    """What looks wrong in the session's bars 0..upto (empty list: clean)."""
    o, h, l, c = (np.asarray(x[:upto + 1], float) for x in (O, H, L, C))
    ok = np.isfinite(c)
    out = []
    if not ok.any():
        return ["no prices"]
    if (c[ok] <= 0).any() or (np.isfinite(o) & (o <= 0)).any():
        out.append("zero or negative prices")
    if (np.isfinite(h) & np.isfinite(l) & (h < l - 1e-9)).any():
        out.append("a bar with its high below its low")
    rng = np.isfinite(h) & np.isfinite(l) & ok
    if ((c[rng] > h[rng] + 1e-9) | (c[rng] < l[rng] - 1e-9)).any():
        out.append("a close outside its bar's range")
    cc = c[ok]
    if len(cc) > 1:
        jump = np.abs(np.diff(cc) / cc[:-1])
        if jump.max() > MAX_MINUTE_MOVE:
            out.append(f"a {jump.max():.1%} move in one minute")
    if np.isfinite(o[0]) and np.abs(cc / o[0] - 1).max() > MAX_FROM_OPEN:
        out.append(f"a {np.abs(cc / o[0] - 1).max():.1%} move from the open")
    if prev_close and np.isfinite(prev_close) and np.isfinite(o[0]) and abs(o[0] / prev_close - 1) > MAX_GAP:
        out.append(f"a {o[0] / prev_close - 1:+.1%} opening gap")
    run = best = 0
    for flat in np.diff(c) == 0:
        run = run + 1 if flat else 0
        best = max(best, run)
    if best > MAX_FLAT_RUN:
        out.append(f"{best} minutes in a row without a price change (missing data)")
    return out


def daily_problems(closes: pd.Series, other_close: float | None = None) -> list[str]:
    """What looks wrong at the end of a daily close series; other_close: the same day's close from another source."""
    if len(closes) and not np.isfinite(closes.iloc[-1]):
        return ["no price for the last day"]               # Yahoo can return a row without prices
    s = closes.dropna()
    out = []
    if len(s) < 2:
        return ["too few prices"]
    if (s.iloc[-2:] <= 0).any():
        out.append("zero or negative prices")
    move = s.iloc[-1] / s.iloc[-2] - 1
    if abs(move) > MAX_DAILY_MOVE:
        out.append(f"a {move:+.0%} daily move")
    if other_close is not None and np.isfinite(other_close) and other_close > 0:
        gap = s.iloc[-1] / other_close - 1
        if abs(gap) > MAX_SOURCE_GAP:
            out.append(f"Yahoo's close is {gap:+.1%} away from Coinbase's for {s.index[-1].date()}")
    return out


def warn(st: dict, out, market: str, problems: list[str], day: str) -> None:
    """One warning per market per day (phone and log); after that, the console only."""
    sent = st.setdefault("dq_warned", {})
    if sent.get(market) == day:
        print(f"  {market}: price data still fails the checks ({'; '.join(problems)}); no new trade.", flush=True)
        return
    out.send(f"{market}: price data looks wrong, no new trade", f"Problems: {'; '.join(problems)}. BestBot skips "
             f"new {market} trades until the data is clean again (it checks again on its next run). Positions you "
             "already hold keep their stop-loss and take-profit at Capital.com.", "data_warning",
             {"market": market, "problems": problems})
    sent[market] = day


class GuardedFeed:
    """The minute feed, except that a check is 'not ready' while its bars fail the checks."""

    def __init__(self, feed, out, st: dict, market: str = "US Tech 100"):
        self._feed, self._out, self._st, self._market = feed, out, st, market

    def __getattr__(self, name):
        return getattr(self._feed, name)

    def ready(self, s, date, bar):
        if not self._feed.ready(s, date, bar):          # the passes call this only on full trading days
            return False
        O, H, L, C = self._feed.today(s, date)
        try:
            pc = self._feed.prev_close(s, date)
        except Exception:                                # the gap check just isn't done
            pc = None
        problems = minute_problems(O, H, L, C, min(bar, len(C) - 1), pc)
        if problems:
            warn(self._st, self._out, self._market, problems, str(pd.Timestamp(date).date()))
            return False
        return True


def checked_crypto(target_fn, symbol: str, prices, coinbase, out_ref: dict):
    """A target function that raises (so the pass retries later) when its coin's daily data fails the checks."""

    def target(*a, **k):
        t = target_fn(*a, **k)
        closes = prices()
        day = pd.Timestamp(t["date"])
        try:
            cb = coinbase(day)
        except Exception:                                # Coinbase down: the other checks still run
            cb = None
        # the close the target used: the cached file may lack that day when the Coinbase backup filled it (2026-12-15)
        used = pd.concat([closes[closes.index < day], pd.Series([float(t["close"])], index=[day])])
        problems = daily_problems(used, cb)
        if problems:
            if out_ref.get("out") is not None:
                warn(out_ref["st"], out_ref["out"], symbol, problems, str(day.date()))
            raise ValueError(f"{symbol} data failed the checks: {'; '.join(problems)}")
        return t

    return target


def coinbase_close(product: str):
    from bestbot_core import backup_prices as BP

    def close(day: pd.Timestamp) -> float | None:
        df = BP.coinbase_daily(product, day, day + pd.Timedelta(days=1))      # [start, end) in UTC days
        return float(df.loc[day, "close"]) if day in df.index else None

    return close


def wrap(A, s: dict) -> None:
    """Install the gate around the US Tech 100 pass and the crypto targets (bot.alerts stays unchanged). It replaces
    altcoins.wrap_btc_pass's pairing: the coins still run right after bitcoin, each checked on its own."""
    from bestbot_core import altcoins
    from bestbot_core.live import _orig
    ref: dict = {}
    us_pass = A.us100_pass

    def guarded_us(st, out, usd, feed, now_ny, ex=None, stop_k=0.0):
        ref.update(out=out, st=st)
        us_pass(st, out, usd, GuardedFeed(feed, out, st), now_ny, ex, stop_k)

    A.us100_pass = guarded_us
    A.btc_target = checked_crypto(_orig(A, "btc_target"), "Bitcoin",
                                  lambda: A.CT.fetch_forward("BTC-USD", refresh=False)[0]["close"],
                                  coinbase_close("BTC-USD"), ref)

    def coin_target(coin):
        return checked_crypto(altcoins.coin_target, altcoins.COINS[coin]["name"],
                              lambda: altcoins.coin_prices(coin, refresh=False)[0]["close"], coinbase_close(coin),
                              ref)(coin)

    # A: the hosted copy publishes these targets for the phone. Left out until 2026-12-23, so none ever got there.
    alt_pass = altcoins.make_pass(s, target_fn=coin_target, A=A) if s.get("alt_usd") else None
    btc_pass = _orig(A, "btc_pass")

    def guarded_btc(st, out, usd, now_utc, force=False, ex=None):
        ref.update(out=out, st=st)
        try:
            btc_pass(st, out, usd, now_utc, force=force, ex=ex)
        finally:                                         # bad bitcoin data never holds up the coins
            if alt_pass is not None:
                alt_pass(st, out, now_utc, force)

    A.btc_pass = guarded_btc
