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
  - For L > 1, Capital.com's overnight fee is charged on the full notional: 0.06164% a night. Until 2026-12-23 this
    was (13-week T-bill + 4%) / 360, about a third of the real fee, so older leveraged results are too good.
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
from qtr import intraday as I

ROOT = Path(__file__).resolve().parents[1]
STOPS_FILE = ROOT / "research" / "stops" / "01_stops_targets.py"
US_COST, US_SLIP, BTC_COST = 1e-4, 1e-4, 10e-4
BTC_FEE_NIGHT = 0.0006164                       # Capital.com, long, a night, on leveraged crypto; 1:1 is exempt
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
def true_prev(d, raw, qqq):
    """(previous closes, how many changed). The panel leaves out early closes, so the close before the next morning is
    a session older than the one the live feed sees. QQQ's own move carries the panel's close to the right session
    (2026-12-23: 67 mornings, 15 days with another result). raw: the panel before its quality filter."""
    q = qqq[qqq > 0].dropna()
    pc, n = np.array(d.prev_close, float), 0
    before = pd.Series(pd.DatetimeIndex(raw.dates)[:-1], index=pd.DatetimeIndex(raw.dates)[1:])   # the panel's previous session
    for i, day in enumerate(pd.DatetimeIndex(d.dates)):
        if day not in before.index or not np.isfinite(pc[i]):
            continue
        j = q.index.searchsorted(day) - 1
        if j < 0 or before[day] not in q.index or q.index[j] == before[day]:
            continue
        pc[i] *= q.iloc[j] / q[before[day]]
        n += 1
    return pc, n


def us_panel():
    """The US Tech 100 minute sessions every backtest uses, with the previous close the live feed would have seen."""
    raw = I.load_histdata("NSXUSD")
    d, _ = I.quality_filter(raw)
    f = ROOT / "data" / "raw" / "yahoo_QQQ.csv"
    if not f.exists():
        print("data/raw/yahoo_QQQ.csv is missing: mornings after half days keep a previous close that is a session old.")
        return d
    y = pd.read_csv(f, index_col=0, parse_dates=True)
    d.prev_close = true_prev(d, raw, y["raw_close"] if "raw_close" in y else y["close"])[0]
    return d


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


def us_bracket_trades(d, inp, target_r: float, stop_k: float = 1.0, margin_dist: float = np.inf,
                      cost: float = US_COST, slip: float = US_SLIP, gap_min: float | None = None,
                      last_bar: int | None = None) -> list[list[float]]:
    """Per session, the net return of each set-and-forget bracket trade at 1x (iteration 25's us_bracket): entries
    by the noise-boundary rule when flat, exits only at the stop (stop_k x sigma, or the margin stop-out if nearer),
    the target (target_r x the stop distance) or the close. gap_min (2026-12-09, default None = off): the live
    opening-gap filter of brackets.US100Bracket, an entry only when the opening gap points its way by more.
    last_bar (2026-12-14, default None = the close): flat at that bar's close, with no entry filling at or after it
    (359 = out at 15:30, the paper test of bestbot_core/flat1530_paper.py)."""
    sigma, tw, top, bot = inp
    n = d.C.shape[1]
    end = n - 1 if last_bar is None else last_bar
    checks = [k for k in range(29, n - 30, 30) if k + 1 < end]
    out = []
    for i in range(len(d)):
        trades = []
        out.append(trades)
        if np.isnan(sigma[i]).any():
            continue
        O, H, L, C = d.O[i], d.H[i], d.L[i], d.C[i]
        pc = d.prev_close[i] if np.isfinite(d.prev_close[i]) else O[0]
        pos, entry, stop, tgt, last = 0, 0.0, np.nan, np.nan, 0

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
                return px * ((1 - slip) if pos > 0 else (1 + slip))
            if jt is not None:
                return max(op[jt], tgt) if pos > 0 else min(op[jt], tgt)
            return None

        for k in checks:
            if pos != 0:
                px = scan(last, k)
                if px is not None:
                    trades.append(pos * (px / entry - 1) - 2 * cost)
                    pos = 0
            if pos == 0:
                c = C[k]
                ub, lb = top[i] * (1 + sigma[i, k]), bot[i] * (1 - sigma[i, k])
                want = 1 if c > ub else (-1 if c < lb else 0)
                if want and gap_min is not None and want * (O[0] / pc - 1) <= gap_min:
                    want = 0                        # the live opening-gap filter (option)
                if want:
                    pos, entry = want, O[k + 1]
                    dist = stop_k * sigma[i, k]
                    stop = entry * (1 - pos * min(dist, margin_dist))
                    tgt = entry * (1 + pos * target_r * dist)
            last = k + 1
        if pos != 0:
            px = scan(last, end)
            px = C[end] if px is None else px
            trades.append(pos * (px / entry - 1) - 2 * cost)
    return out


def us_daily(d, inp, leverage: float = 1.0, stop_k: float | None = None, target_r: float | None = None,
             gap_min: float | None = None, last_bar: int | None = None) -> pd.Series:
    """Daily return of the US sleeve at a leverage, with margin stop-outs (none at 1x: a 50% intraday move). With
    target_r, the set-and-forget bracket version (iteration 25)."""
    margin = 0.5 / leverage if leverage > 1 else np.inf
    trades = (us_bracket_trades(d, inp, target_r, stop_k or 1.0, margin, gap_min=gap_min, last_bar=last_bar) if target_r
              else us_trades(d, inp, stop_k, margin))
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


def btc_daily(df: pd.DataFrame, leverage: float = 1.0, cost: float = BTC_COST, fee_spread: float | None = None,
              with_held: bool = False):
    """fee_spread: None = Capital.com's fee; a number = the old (T-bill + fee_spread) / 360 a night.
    Daily return of the bitcoin sleeve at a leverage (and, if asked, the share held each day after stop-outs)."""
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
            night = BTC_FEE_NIGHT if fee_spread is None else (rf[t] + fee_spread) / 360.0
            fee = lev * h * night * nights[t] if lev > 1 else 0.0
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
