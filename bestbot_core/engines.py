"""BestBot's two sleeves with leverage (2026-12-07). The signals and fills are the tested research rules, unchanged.

US TECH 100 INTRADAY MOMENTUM: the rule of research/stops/01_stops_targets.py a_run.
  - Minute bars; checks every 30 minutes; fills at the next minute's open; flat at the close.
  - Optional protective stop at k x sigma from the entry. Costs: 1 bp per side, plus 1 bp slippage on stop fills.
  - At leverage L, each position is L x the sleeve's equity. A margin stop-out closes it when the price moves
    0.5 / L against the entry, because Capital.com closes positions at a 50% margin level. It is watched on minute
    lows and highs like the protective stop, and whichever level is nearer fills first.
  - The sleeve's day multiplier compounds its trades: prod(1 + L x net trade return), floored at 0 (negative
    balance protection). There is no overnight fee: the sleeve is flat every night.
BITCOIN LONG-ONLY TREND: the crypto tracker's version B, holding share s of the sleeve in bitcoin, decided at each
  close.
  - At leverage L the notional is L x s x equity, resized at each close. Costs: 10 bp per side on every notional
    change.
  - For L > 1, Capital.com's overnight fee is charged on the full notional: (13-week T-bill + 4%) / 360 per night.
    This is a lower bound for crypto.
  - Margin stop-out at a 50% margin level. With margin s x equity, it triggers when the price falls (1 - 0.5 s) /
    (L s) from the previous close. It fills there, or at the open if the price gapped through, checked on the day's
    low. After a stop-out the sleeve is flat until the next close, then follows the rule again.
ENGINE CHECKS (tests/test_engines.py): at 1x with no stop-out, the US sleeve's daily sums equal a_run's daily returns,
  and the bitcoin sleeve equals version B's daily returns, both to 1e-12.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

from bot import crypto_trend_paper as CT

ROOT = Path(__file__).resolve().parents[1]
STOPS_FILE = ROOT / "research" / "stops" / "01_stops_targets.py"
US_COST, US_SLIP, BTC_COST, FEE_SPREAD = 1e-4, 1e-4, 10e-4, 0.04
_E = None


def research_stops():
    """research/stops/01_stops_targets.py (iteration 24), loaded by path; importing it has no side effects."""
    global _E
    if _E is None:
        spec = importlib.util.spec_from_file_location("bestbot_it24", STOPS_FILE)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _E = m
    return _E


# =============================================================================== US Tech 100
def us_inputs(d, lookback: int = 14):
    return research_stops().a_inputs(d, lookback)


def us_trades(d, inp, stop_k: float | None = None, margin_dist: float = np.inf, cost: float = US_COST,
              slip: float = US_SLIP) -> list[list[float]]:
    """Per session, the net return of each trade at 1x (a_run's rule and fills). A position also closes when the
    price moves margin_dist against the entry: at leverage L, margin_dist = 0.5 / L is the margin stop-out."""
    sigma, tw, top, bot = inp
    n = d.C.shape[1]
    checks = list(range(29, n - 30, 30))
    out = []
    for i in range(len(d)):
        trades = []
        out.append(trades)
        if np.isnan(sigma[i]).any():
            continue
        O, H, L, C = d.O[i], d.H[i], d.L[i], d.C[i]
        pos, entry, stop, last = 0, 0.0, np.nan, 0

        def scan(b0, b1):
            """First touch of the stop in bars b0..b1 while holding: (bar, fill price after slippage) or None."""
            if b1 < b0 or np.isnan(stop):
                return None
            hit = L[b0:b1 + 1] <= stop if pos > 0 else H[b0:b1 + 1] >= stop
            if not hit.any():
                return None
            j = int(np.argmax(hit))
            px = min(O[b0 + j], stop) if pos > 0 else max(O[b0 + j], stop)
            return b0 + j, px * ((1 - slip) if pos > 0 else (1 + slip))

        for k in checks:
            if pos != 0:
                hit = scan(last, k)
                if hit is not None:
                    trades.append(pos * (hit[1] / entry - 1) - 2 * cost)
                    pos = 0
            c = C[k]
            ub, lb = top[i] * (1 + sigma[i, k]), bot[i] * (1 - sigma[i, k])
            want = pos
            if pos > 0 and c < max(ub, tw[i, k]):
                want = 0
            elif pos < 0 and c > min(lb, tw[i, k]):
                want = 0
            if want == 0:
                want = 1 if c > ub else (-1 if c < lb else 0)
            if want != pos:
                px = O[k + 1]
                if pos != 0:
                    trades.append(pos * (px / entry - 1) - 2 * cost)
                if want != 0:
                    entry = px
                    dist = min(stop_k * sigma[i, k] if stop_k else np.inf, margin_dist)
                    stop = px * (1 - want * dist) if np.isfinite(dist) else np.nan
                pos = want
            last = k + 1
        if pos != 0:
            hit = scan(last, n - 1)
            px = hit[1] if hit is not None else C[-1]
            trades.append(pos * (px / entry - 1) - 2 * cost)
    return out


def us_daily(d, inp, leverage: float = 1.0, stop_k: float | None = None) -> pd.Series:
    """Daily return of the US sleeve at a leverage, with margin stop-outs (none at 1x: a 50% intraday move)."""
    margin = 0.5 / leverage if leverage > 1 else np.inf
    trades = us_trades(d, inp, stop_k, margin)
    m = [np.prod([max(1.0 + leverage * r, 0.0) for r in t]) if t else 1.0 for t in trades]
    return pd.Series(np.array(m) - 1.0, index=pd.DatetimeIndex(d.dates))


# =============================================================================== bitcoin
def rf_annual(index: pd.DatetimeIndex) -> pd.Series:
    """13-week T-bill yield (^IRX, a year), as known at the previous close, on any calendar."""
    from qtr.data import download_yahoo
    irx = download_yahoo("^IRX", start="1960-01-01", refresh=False)["close"]
    irx = irx.where(irx > -5) / 100.0
    return irx.reindex(index.union(irx.index)).ffill().reindex(index).shift(1).fillna(0.0).clip(lower=0.0)


def btc_inputs(forward: pd.DataFrame | None = None):
    """(Daily bars with version B's share and the T-bill rate, version B's own daily returns)."""
    x = CT.instrument(CT.prices("BTC-USD", forward), "BTC-USD")
    a, b, r_cc, pos, signs = CT.versions(x)
    idx = pd.DatetimeIndex(x["dates"])
    df = pd.DataFrame({"O": x["O"], "H": x["H"], "L": x["L"], "C": x["C"], "share": pos.to_numpy()}, index=idx)
    df["rf"] = rf_annual(idx).to_numpy()
    return df, b


def btc_daily(df: pd.DataFrame, leverage: float = 1.0, cost: float = BTC_COST, fee_spread: float = FEE_SPREAD,
              with_held: bool = False):
    """Daily return of the bitcoin sleeve at a leverage (and, if asked, the share held each day after stop-outs)."""
    O, H, Lo, C, s, rf = (df[c].to_numpy(float) for c in ("O", "H", "L", "C", "share", "rf"))
    T, lev = len(C), float(leverage)
    nights = np.r_[1.0, np.diff(df.index.values).astype("timedelta64[D]").astype(float)]
    r, held_day = np.zeros(T), np.zeros(T)
    held_prev = 0.0                                    # share held during the previous day, after any stop-out
    for t in range(1, T):
        h = s[t - 1]                                   # decided at the previous close
        held_day[t] = h
        ret = -cost * lev * abs(h - held_prev)
        held_after = h
        if h > 0:
            fee = lev * h * (rf[t] + fee_spread) / 360.0 * nights[t] if lev > 1 else 0.0
            drop = (1 - 0.5 * h) / (lev * h)           # margin level falls to 50%
            lvl = C[t - 1] * (1 - drop)
            if lev > 1 and O[t] <= lvl:
                px = O[t]
            elif lev > 1 and Lo[t] <= lvl:
                px = lvl
            else:
                px = None
            if px is not None:                         # margin stop-out during day t
                ret += lev * h * (px / C[t - 1] - 1) - cost * lev * h - fee
                held_after = 0.0
            else:
                ret += lev * h * (C[t] / C[t - 1] - 1) - fee
        r[t] = max(ret, -1.0)
        held_prev = held_after
    out = pd.Series(r, index=df.index)
    return (out, pd.Series(held_day, index=df.index)) if with_held else out
