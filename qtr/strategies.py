"""Trading rules. A strategy turns market data into *signal strength* only.

Strategies never see orders, fills, equity or costs: execution, stops and risk
limits live in ``engine.py`` and sizing in ``risk.py``. This keeps the rules
identical between backtest and the live/paper bot.

Signal convention: ``strength[t, asset]`` in [-1, 1] is decided with data up to
and including the close of bar t, and may only be acted upon at bar t+1.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import indicators as ind
from .data import MarketData


@dataclass
class SignalSet:
    strength: pd.DataFrame
    rebalance: pd.Series
    sizing: str  # 'risk_parity' (strength x inverse-vol slot) or 'fixed' (strength = weight)
    name: str
    params: dict = field(default_factory=dict)
    eligible: pd.DataFrame | None = None  # assets tradable at t (own a risk slot)


class Strategy(ABC):
    family = "base"
    sizing = "risk_parity"

    def __init__(self, min_history: int = 260, rebalance: str = "D", next_session=None, **params):
        self.min_history = min_history
        self.rebalance = rebalance
        self.next_session = next_session
        self.params = params

    def eligible(self, md: MarketData) -> pd.DataFrame:
        return (ind.history_count(md.close) >= self.min_history) & md.close.notna()

    def describe(self) -> str:
        p = ",".join(f"{k}={v}" for k, v in self.params.items())
        return f"{self.family}[{p},reb={self.rebalance}]"

    @abstractmethod
    def _strength(self, md: MarketData) -> pd.DataFrame: ...

    def generate(self, md: MarketData) -> SignalSet:
        elig = self.eligible(md)
        s = self._strength(md).astype(float)
        s = s.where(elig, 0.0).fillna(0.0).clip(-1.0, 1.0)
        reb = ind.rebalance_mask(md.index, self.rebalance, self.next_session)
        return SignalSet(strength=s, rebalance=reb, sizing=self.sizing, name=self.describe(),
                         params={**self.params, "rebalance": self.rebalance}, eligible=elig)


# --------------------------------------------------------------------------- trend
class TimeSeriesMomentum(Strategy):
    """Time-series momentum / trend following (Moskowitz-Ooi-Pedersen 2012,
    Hurst-Ooi-Pedersen 2017).

    signal='ret': strength = share of lookbacks whose return in excess of cash is > 0
                  (long/flat), or the mean of their signs (long/short).
    signal='sma': strength = 1 if close > SMA(sma_len) (Faber 2007 style), else 0 / -1.
    """

    family = "tsmom"

    def __init__(self, lookbacks=(21, 63, 252), signal="ret", sma_len=200,
                 allow_short=False, **kw):
        super().__init__(**kw)
        self.lookbacks = tuple(lookbacks)
        self.signal = signal
        self.sma_len = sma_len
        self.allow_short = allow_short
        self.params = {"signal": signal, "short": allow_short,
                       **({"lookbacks": "/".join(map(str, self.lookbacks))} if signal == "ret"
                          else {"sma": sma_len})}

    def _strength(self, md):
        if self.signal == "sma":
            above = md.close > ind.sma(md.close, self.sma_len)
            valid = ind.sma(md.close, self.sma_len).notna()
            s = above.astype(float) if not self.allow_short else np.sign(above.astype(float) - 0.5)
            return s.where(valid, 0.0)
        votes = []
        for n in self.lookbacks:
            er = ind.excess_return(md.close, md.rf_daily, n)
            v = np.sign(er) if self.allow_short else (er > 0).astype(float)
            votes.append(v.where(er.notna(), np.nan))
        s = sum(votes) / len(votes)
        return s


class DonchianBreakout(Strategy):
    """Channel breakout (Donchian / 'Turtle' style), long-only.

    Enter when close > highest close of the previous ``entry_n`` days, exit when
    close < lowest close of the previous ``exit_n`` days.
    """

    family = "donchian"

    def __init__(self, entry_n=55, exit_n=20, **kw):
        super().__init__(**kw)
        self.entry_n, self.exit_n = entry_n, exit_n
        self.params = {"entry": entry_n, "exit": exit_n}

    def _strength(self, md):
        c = md.close
        hi = ind.rolling_max(c, self.entry_n).shift(1)
        lo = ind.rolling_min(c, self.exit_n).shift(1)
        enter = (c > hi).values
        exit_ = (c < lo).values
        out = np.zeros(c.shape)
        state = np.zeros(c.shape[1])
        for i in range(len(c)):
            state = np.where(state > 0, np.where(exit_[i], 0.0, 1.0), np.where(enter[i], 1.0, 0.0))
            out[i] = state
        return pd.DataFrame(out, index=c.index, columns=c.columns)


class CrossSectionalMomentum(Strategy):
    """Relative-strength rotation with an absolute-momentum filter (dual momentum,
    Antonacci 2014; cross-sectional momentum, Jegadeesh-Titman 1993 / Asness-
    Moskowitz-Pedersen 2013). Holds the top ``top_k`` assets by lookback return,
    each at 1/top_k of equity, only if their excess return is positive."""

    family = "xsmom"
    sizing = "fixed"

    def __init__(self, lookback=252, top_k=3, **kw):
        kw.setdefault("rebalance", "M")
        super().__init__(**kw)
        self.lookback, self.top_k = lookback, top_k
        self.params = {"lookback": lookback, "top_k": top_k}

    def _strength(self, md):
        er = ind.excess_return(md.close, md.rf_daily, self.lookback)
        er = er.where(self.eligible(md))
        rank = er.rank(axis=1, ascending=False, method="first")
        pick = (rank <= self.top_k) & (er > 0)
        return pick.astype(float) / self.top_k


class RSI2MeanReversion(Strategy):
    """Short-term mean reversion (Connors & Alvarez 2009, 'RSI(2)').

    Long when RSI(rsi_n) < entry and close > SMA(trend_sma) (if trend filter on);
    exit when close > SMA(exit_sma). Long-only.
    """

    family = "rsi2"

    def __init__(self, entry=10.0, rsi_n=2, exit_sma=5, trend_sma=200, sizing="fixed", **kw):
        super().__init__(**kw)
        self.entry, self.rsi_n, self.exit_sma, self.trend_sma = entry, rsi_n, exit_sma, trend_sma
        self.sizing = sizing
        self.params = {"entry": entry, "trend": trend_sma, "sizing": sizing}

    def _strength(self, md):
        c = md.close
        r = ind.rsi(c, self.rsi_n).values
        ex = (c > ind.sma(c, self.exit_sma)).values
        trend = (c > ind.sma(c, self.trend_sma)).values if self.trend_sma else np.ones(c.shape, bool)
        out = np.zeros(c.shape)
        state = np.zeros(c.shape[1])
        for i in range(len(c)):
            enter = (r[i] < self.entry) & trend[i]
            state = np.where(state > 0, np.where(ex[i], 0.0, 1.0), np.where(enter, 1.0, 0.0))
            out[i] = state
        s = pd.DataFrame(out, index=c.index, columns=c.columns)
        if self.sizing == "fixed":  # split capital equally among the instruments traded
            s = s / c.shape[1]
        return s


class BuyAndHold(Strategy):
    """Benchmark: always long every eligible asset.

    sizing='risk_parity': inverse-volatility slots (isolates the timing effect of a
    trend rule that uses the same sizing); sizing='equal': 1/N of eligible assets;
    weights={...}: fixed weights (e.g. 60/40)."""

    family = "buyhold"

    def __init__(self, sizing="equal", weights: dict | None = None, **kw):
        kw.setdefault("rebalance", "M")
        super().__init__(**kw)
        self.mode = sizing
        self.weights = weights
        self.sizing = "risk_parity" if sizing == "risk_parity" else "fixed"
        self.params = {"sizing": sizing} if weights is None else {"weights": weights}

    def _strength(self, md):
        elig = self.eligible(md).astype(float)
        if self.weights is not None:
            w = pd.Series(self.weights).reindex(md.close.columns).fillna(0.0)
            return elig * w
        if self.mode == "equal":
            return elig.div(elig.sum(axis=1).replace(0, np.nan), axis=0).fillna(0.0)
        return elig
