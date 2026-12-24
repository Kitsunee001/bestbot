"""P0 multi-sleeve paper-trading engine (iteration 5 portfolio, UNVALIDATED - forward experiment).

Sleeves (fixed weights from research/multi/03_frozen_portfolio.py):
  ibs        25%  IBS mean reversion on SPY + QQQ (12.5% each)
  momentum   25%  noise-boundary intraday momentum on SPY + QQQ
  overnight  25%  buy the close, sell the next open, SPY + QQQ
  rotation   25%  asset-class momentum rotation (config/strategy.yaml), monthly

Daily schedule (America/New_York):
  09:00  pre_open   - overnight exit (market-on-open); rotation rebalance on the first session of a month (MOO)
  10:00..15:30 every 30 min  momentum decisions (bars through the previous minute), market orders
  15:45  pre_close  - momentum flat + overnight entry, market-on-close
  15:50  ibs        - IBS exit of yesterday's position and new entry if IBS < 0.2, market orders

The engine keeps a per-sleeve ledger (the source of truth for attribution). Orders are netted per
symbol before going to the broker. Signal logic is a streaming re-implementation of the research
functions in qtr/intraday.py and is verified against them by tests/test_p0.py (replay parity).
"""
from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from bot import nyse

log = logging.getLogger("p0")

WEIGHTS = {"ibs": 0.25, "momentum": 0.25, "overnight": 0.25, "rotation": 0.25}
INDEX = ["SPY", "QQQ"]
N = 390
CHECKS = list(range(29, N - 30, 30))          # bar indices 29 (10:00) .. 359 (15:30)
IBS_BAR = N - 10                               # 15:50
COST = 1e-4                                    # per side, research assumption


def check_time(k: int) -> str:
    m = 9 * 60 + 30 + k + 1
    return f"{m // 60:02d}:{m % 60:02d}"


# --------------------------------------------------------------------------- streaming signals
def noise_sigma(hist_closes_at_k: np.ndarray, hist_opens: np.ndarray) -> float:
    """Mean |close_k / open - 1| over the previous sessions (research: 14 sessions; a missing live bar is skipped)."""
    x = np.abs(hist_closes_at_k / hist_opens - 1)
    return float(np.mean(x[np.isfinite(x)])) if np.isfinite(x).any() else float("nan")


def momentum_step(pos: int, c: float, ub: float, lb: float, twap_k: float) -> int:
    """One 30-minute decision; identical transition logic to qtr.intraday.noise_momentum."""
    want = pos
    if pos > 0 and c < max(ub, twap_k):
        want = 0
    elif pos < 0 and c > min(lb, twap_k):
        want = 0
    if want == 0:
        want = 1 if c > ub else (-1 if c < lb else 0)
    return want


def ibs_value(H: np.ndarray, L: np.ndarray, C: np.ndarray, k: int = IBS_BAR) -> float:
    hi, lo = H[:k].max(), L[:k].min()
    return (C[k - 1] - lo) / (hi - lo) if hi > lo else np.nan


# --------------------------------------------------------------------------- feeds
class ReplayFeed:
    """Historical minute panels served as if live (used for verification)."""

    def __init__(self, panels: dict, calendar: pd.DatetimeIndex):
        self.p = panels                 # symbol -> qtr.intraday.IntradayData
        self.cal = pd.DatetimeIndex(calendar)
        self.row = {s: {d: i for i, d in enumerate(p.dates)} for s, p in panels.items()}

    def has(self, s, date):
        return pd.Timestamp(date) in self.row[s]

    def today(self, s, date):
        p, i = self.p[s], self.row[s][pd.Timestamp(date)]
        return p.O[i], p.H[i], p.L[i], p.C[i]

    def band_history(self, s, date, n=14):
        p, i = self.p[s], self.row[s][pd.Timestamp(date)]
        if i < n:
            return None
        return p.C[i - n:i][:, CHECKS], p.O[i - n:i, 0]

    def prev_close(self, s, date):
        p, i = self.p[s], self.row[s][pd.Timestamp(date)]
        return p.prev_close[i]

    def adjacent_to_previous(self, s, date):
        """True if the previous panel session is the previous exchange session (no data gap)."""
        p, i = self.p[s], self.row[s][pd.Timestamp(date)]
        if i == 0:
            return False
        a, b = self.cal.get_indexer([p.dates[i - 1], p.dates[i]])
        return b == a + 1


class FeedError(RuntimeError):
    """The data source failed (network, empty response): retry later; never treated as missing data."""


def need_bar(event: str) -> int | None:
    """Last 1-minute bar an event needs. The ledger books research prices (next bar's open, last close),
    so an event may run late without changing its result, but never before its bars are published."""
    if event == "pre_open":
        return 0
    if event.startswith("momentum-"):
        return CHECKS[[check_time(k) for k in CHECKS].index(event.split("-", 1)[1])] + 1
    if event == "ibs":
        return IBS_BAR
    if event == "pre_close":
        return N - 1
    return None                                       # rotation (daily bars), broker_moc (no data)


class YahooMinuteFeed:
    """Live: 1-minute bars of the regular session + 5-minute history for the noise band.

    ready(s, d, bar)  the bars an event needs are published, or the day's data is final (20:00)
    has(s, d)         a full NYSE session (no holiday, no 13:00 early close: those sessions are absent from
                      the research panels) whose first bar exists
    Missing final minutes carry the last close (quiet minutes): from 16:15 if at most 5 are missing, from
    20:00 whatever is missing. `clock` and `source` are injectable to test these rules on historical bars.
    """
    SETTLE = pd.Timedelta(hours=16, minutes=15)
    FINAL = pd.Timedelta(hours=20)

    def __init__(self, clock=None, source=None):
        self.clock = clock or (lambda: pd.Timestamp.now(tz="America/New_York"))
        self.source = source or self._yahoo_minutes
        self._cache = {}
        self._yf = None
        self.requests = []                  # what each price request took: the decision log keeps it

    @property
    def yf(self):
        if self._yf is None:
            import yfinance as yf
            self._yf = yf
        return self._yf

    @staticmethod
    def trading_day(date) -> bool:
        return nyse.is_session(date) and not nyse.is_early_close(date)

    def _download(self, s, interval, **kw):
        t0 = pd.Timestamp.now(tz="UTC")
        try:
            return self.yf.download(s, interval=interval, progress=False, auto_adjust=False, multi_level_index=False, **kw)
        finally:
            self.requests.append([s, interval, t0.isoformat(timespec="milliseconds"),
                                  round((pd.Timestamp.now(tz="UTC") - t0).total_seconds(), 3)])

    def _after(self, date, offset) -> bool:
        return self.clock() >= pd.Timestamp(date).tz_localize("America/New_York") + offset

    def session_over(self, date) -> bool:
        """The day's data is taken as final: stop waiting for missing bars."""
        return self._after(date, self.FINAL)

    def _yahoo_minutes(self, s, date) -> np.ndarray:
        """Raw (N, 4) OHLC for `date`, NaN for absent minutes. The request also covers the previous session,
        so an empty response means the source failed (FeedError), not that the day has no data."""
        d = pd.Timestamp(date)
        if (self.clock().tz_localize(None).normalize() - d).days > 28:     # outside Yahoo's 30-day 1-min window
            return np.full((N, 4), np.nan)
        start = nyse.previous_session(d)
        df = self._download(s, "1m", start=str(start.date()), end=str((d + pd.Timedelta(days=1)).date()))
        if df is None or df.empty:
            raise FeedError(f"Yahoo returned no 1-minute bars for {s} {start.date()}..{d.date()}")
        df.index = df.index.tz_convert("America/New_York")
        df = df[df.index.normalize().tz_localize(None) == d]
        m = (df.index.hour * 60 + df.index.minute - 570).values
        keep = (m >= 0) & (m < N)
        a = np.full((N, 4), np.nan)
        a[m[keep]] = df[["Open", "High", "Low", "Close"]].values[keep]
        return a

    def _minute(self, s, date):
        key = (s, str(pd.Timestamp(date).date()))
        now = self.clock()
        hit = self._cache.get(key)
        if hit is not None and (hit[2] or (now - hit[0]).total_seconds() < 20):
            return hit[1]
        a = np.array(self.source(s, date), dtype=float)
        fin = np.flatnonzero(np.isfinite(a[:, 3]))
        last = int(fin.max()) if len(fin) else -1
        final = self.session_over(date) or (self._after(date, self.SETTLE) and last >= N - 6)
        if final and last >= 0:
            last = N - 1
        for k in range(1, last + 1):                      # quiet minutes: carry the last close
            if np.isnan(a[k, 3]):
                a[k] = a[k - 1, 3]
        self._cache[key] = (now, (a, last), final)
        return a, last

    def has(self, s, date):
        if not self.trading_day(date):
            return False
        a, last = self._minute(s, date)
        return last >= 0 and bool(np.isfinite(a[0, 0]))

    def ready(self, s, date, bar):
        if not self.trading_day(date):
            return True
        return self._minute(s, date)[1] >= bar or self.session_over(date)

    def today(self, s, date):
        a, last = self._minute(s, date)
        self.last_bar = last
        return a[:, 0], a[:, 1], a[:, 2], a[:, 3]

    def band_history(self, s, date, n=14):
        key = ("band", s, str(pd.Timestamp(date).date()), n)
        if key not in self._cache:                         # history before `date` does not change during the day
            self._cache[key] = self._band_history(s, date, n)
        return self._cache[key]

    def _band_history(self, s, date, n):
        df = self._download(s, "5m", period="60d")
        if df is None or df.empty:
            raise FeedError(f"Yahoo returned no 5-minute bars for {s}")
        df.index = df.index.tz_convert("America/New_York")
        day = df.index.normalize().tz_localize(None)
        rows_c, rows_o = [], []
        past = [d for d in sorted(set(day[day < pd.Timestamp(date)])) if self.trading_day(d)]   # panels: no early closes
        for d in past[-n:]:
            g = df[day == d]
            opens = g.between_time("09:30", "09:30")["Open"]
            if opens.empty:
                continue
            closes = []
            for k in CHECKS:                               # 5-min bar ending at the check minute
                t = (pd.Timestamp(d) + pd.Timedelta(minutes=570 + k + 1 - 5)).time()
                x = g[g.index.time == t]["Close"]
                closes.append(float(x.iloc[0]) if len(x) else np.nan)
            rows_c.append(closes)
            rows_o.append(float(opens.iloc[0]))
        if len(rows_o) < n:
            return None
        return np.array(rows_c), np.array(rows_o)

    def prev_close(self, s, date):
        key = ("prev_close", s, str(pd.Timestamp(date).date()))
        if key not in self._cache:
            self._cache[key] = self._prev_close(s, date)
        return self._cache[key]

    def _prev_close(self, s, date):
        """The previous session's close. Yahoo's daily row for it can be missing or empty the morning after
        (2026-12-23): the last close it does have is an older day's, and an empty one was read as "no gap", which
        moved the bounds and stopped every trade of the gap filter without a word. That session's minutes instead."""
        d = pd.Timestamp(date)
        prev = nyse.previous_session(d)
        df = self._download(s, "1d", start=str((d - pd.Timedelta(days=15)).date()), end=str(d.date()))
        if df is None or df.empty:
            raise FeedError(f"Yahoo returned no daily bars for {s} before {d.date()}")
        df.index = pd.DatetimeIndex(df.index).tz_localize(None) if df.index.tz is not None else df.index
        row = df.loc[df.index.normalize() == prev, "Close"].dropna()
        if len(row):
            return float(row.iloc[-1])
        c = np.asarray(self.source(s, prev), dtype=float)[:, 3]
        end = N if self.trading_day(prev) else N - 180          # an early close ends at 13:00
        c = c[end - 5:end][np.isfinite(c[end - 5:end])]
        if not len(c):
            raise FeedError(f"Yahoo has no close for {s} on {prev.date()}")
        return float(c[-1])

    def adjacent_to_previous(self, s, date):
        """Research convention: a trade held into a session missing from the panels is dropped."""
        return self.has(s, nyse.previous_session(date))


# --------------------------------------------------------------------------- ledger
@dataclass
class Trade:
    sleeve: str
    symbol: str
    side: int
    entry_date: str
    entry_px: float
    notional: float
    exit_date: str | None = None
    exit_px: float | None = None
    ret: float | None = None


@dataclass
class Ledger:
    open: dict = field(default_factory=dict)       # (sleeve, symbol) -> Trade
    closed: list = field(default_factory=list)
    equity_ref: float = 100_000.0                  # equity at the previous close (sizing base)
    daily_pnl: dict = field(default_factory=dict)  # date -> {sleeve: pnl}

    def enter(self, sleeve, sym, side, date, px, notional):
        if not (np.isfinite(px) and np.isfinite(notional)):
            raise ValueError(f"refusing to book {sleeve} {sym} entry at a non-finite price/notional ({px}, {notional})")
        self.open[(sleeve, sym)] = Trade(sleeve, sym, side, str(date), float(px), float(notional))

    def exit(self, sleeve, sym, date, px):
        if (sleeve, sym) in self.open and not np.isfinite(px):
            raise ValueError(f"refusing to book {sleeve} {sym} exit at a non-finite price ({px})")
        t = self.open.pop((sleeve, sym), None)
        if t is None:
            return None
        px = float(px)
        t.exit_date, t.exit_px = str(date), px
        t.ret = t.side * (px / t.entry_px - 1) - 2 * COST
        self.closed.append(t)
        day = self.daily_pnl.setdefault(str(date), {})
        day[sleeve] = day.get(sleeve, 0.0) + t.ret * t.notional
        return t

    def drop(self, sleeve, sym):
        """Research convention for a data gap: the trade is discarded without P&L."""
        self.open.pop((sleeve, sym), None)

    def to_json(self):
        return {"open": [vars(t) for t in self.open.values()], "equity_ref": self.equity_ref,
                "closed": [vars(t) for t in self.closed[-500:]], "daily_pnl": self.daily_pnl}

    @staticmethod
    def from_json(js):
        L = Ledger(equity_ref=js["equity_ref"], daily_pnl=js.get("daily_pnl", {}))
        for t in js["open"]:
            L.open[(t["sleeve"], t["symbol"])] = Trade(**t)
        L.closed = [Trade(**t) for t in js.get("closed", [])]
        return L


# --------------------------------------------------------------------------- engine
class P0Engine:
    """Runs the scheduled events. `fill` callbacks give the execution price for each order type:
    replay -> research prices (next bar open, official open/close); live -> broker fills."""

    def __init__(self, feed, ledger: Ledger | None = None, symbols=INDEX, replay: bool = False,
                 broker=None, risk: dict | None = None):
        self.feed, self.ledger, self.symbols = feed, ledger or Ledger(), list(symbols)
        self.replay, self.broker = replay, broker
        self.risk = {"max_daily_loss": 0.05, "dd_halt": 0.30, **(risk or {})}
        self.mom_state = {s: 0 for s in self.symbols}
        self.halted = False
        self.orders: list[dict] = []   # net orders sent this event (for logs / broker)

    def notional(self, sleeve):
        return WEIGHTS[sleeve] * self.ledger.equity_ref / len(self.symbols)

    # -- events -----------------------------------------------------------
    def pre_open(self, date):
        """Overnight exit at the official open (research: next session's open)."""
        for s in self.symbols:
            if ("overnight", s) not in self.ledger.open:
                continue
            if not self.feed.has(s, date) or not self.feed.adjacent_to_previous(s, date):
                self.ledger.drop("overnight", s)
                continue
            O, H, L, C = self.feed.today(s, date)
            self.ledger.exit("overnight", s, date, O[0])
            self._order(s, -1, "overnight-exit", "opg")

    def momentum(self, date, k):
        for s in self.symbols:
            if not self.feed.has(s, date):
                continue
            hist = self.feed.band_history(s, date)
            if hist is None:
                continue
            O, H, L, C = self.feed.today(s, date)
            j = CHECKS.index(k)
            sigma = noise_sigma(hist[0][:, j], hist[1])
            if not np.isfinite(sigma):
                continue
            pc = self.feed.prev_close(s, date)
            pc = O[0] if not np.isfinite(pc) else pc
            top, bot = max(O[0], pc), min(O[0], pc)
            tw = float(np.mean((H[:k + 1] + L[:k + 1] + C[:k + 1]) / 3.0))
            pos = self.mom_state[s]
            want = momentum_step(pos, C[k], top * (1 + sigma), bot * (1 - sigma), tw)
            if want != pos and not self.halted:
                px = O[k + 1]                                   # research: next bar's open
                if pos != 0:
                    self.ledger.exit("momentum", s, date, px)
                if want != 0:
                    self.ledger.enter("momentum", s, want, date, px, self.notional("momentum"))
                self._order(s, want - pos, f"momentum-{check_time(k)}", "day")
                self.mom_state[s] = want

    def pre_close(self, date):
        """Momentum flat and overnight entry, both at the official close."""
        for s in self.symbols:
            if not self.feed.has(s, date):
                continue
            O, H, L, C = self.feed.today(s, date)
            if self.mom_state[s] != 0:
                self.ledger.exit("momentum", s, date, C[-1])
                self._order(s, -self.mom_state[s], "momentum-close", "cls")
                self.mom_state[s] = 0
            if not self.halted:
                self.ledger.enter("overnight", s, 1, date, C[-1], self.notional("overnight"))
                self._order(s, 1, "overnight-entry", "cls")

    def ibs(self, date):
        for s in self.symbols:
            if not self.feed.has(s, date):
                continue
            O, H, L, C = self.feed.today(s, date)
            if ("ibs", s) in self.ledger.open:
                if self.feed.adjacent_to_previous(s, date):
                    self.ledger.exit("ibs", s, date, O[IBS_BAR])
                    self._order(s, -1, "ibs-exit", "day")
                else:
                    self.ledger.drop("ibs", s)
            v = ibs_value(H, L, C)
            if np.isfinite(v) and v < 0.2 and not self.halted:
                self.ledger.enter("ibs", s, 1, date, O[IBS_BAR], self.notional("ibs"))
                self._order(s, 1, "ibs-entry", "day")

    def end_of_day(self, date, rotation_pnl: float = 0.0):
        pnl = sum(self.ledger.daily_pnl.get(str(date), {}).values()) + rotation_pnl
        prev = self.ledger.equity_ref
        self.ledger.equity_ref = prev + pnl
        if pnl / prev < -self.risk["max_daily_loss"]:
            log.warning("daily loss limit hit on %s: %.2f%%", date, 100 * pnl / prev)
        return pnl

    def run_day(self, date):
        """All events of one session in order (replay, or a catch-up run)."""
        self.pre_open(date)
        for k in CHECKS:
            self.momentum(date, k)
        self.pre_close(date)
        self.ibs(date)
        return self.end_of_day(date)

    def _order(self, s, units, tag, tif):
        self.orders.append({"symbol": s, "units": units, "tag": tag, "tif": tif})
