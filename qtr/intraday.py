"""Intraday research on the US 500 (S&P 500 CFD, 1-minute bars, US regular session).

Data:   Dukascopy USA500IDXUSD 1-minute BID candles (UTC) -> New York time -> 09:30..15:59 bars
        (390 per full session). Early-close sessions are excluded.
Engine: one position per strategy per day, flat at the close. Signals are decided with bars
        strictly before the entry bar, except resting stop / limit entries, which trigger inside
        the bar at a price fixed before it. Stops are checked before targets inside a bar
        (conservative). Costs are charged per side on notional; stop fills pay extra slippage.
Rules:  each strategy is a function (IntradayData, params) -> DaySignals. No execution logic.
"""
from __future__ import annotations

import lzma
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "dukascopy" / "USA500IDXUSD"
PROC = ROOT / "data" / "processed"
N_BARS = 390  # 09:30 .. 15:59
TIMES = [f"{9 + (30 + i) // 60:02d}:{(30 + i) % 60:02d}" for i in range(N_BARS)]


def bar(hhmm: str) -> int:
    """Index of the 1-minute bar starting at hh:mm New York time."""
    h, m = map(int, hhmm.split(":"))
    return (h * 60 + m) - (9 * 60 + 30)


# --------------------------------------------------------------------------- data
@dataclass
class IntradayData:
    dates: pd.DatetimeIndex
    O: np.ndarray
    H: np.ndarray
    L: np.ndarray
    C: np.ndarray
    V: np.ndarray
    prev_close: np.ndarray            # last RTH close of the previous session (nan for the first)
    quality: pd.DataFrame = field(default=None)

    def __len__(self):
        return len(self.dates)

    def subset(self, mask) -> "IntradayData":
        m = np.asarray(mask)
        return IntradayData(self.dates[m], self.O[m], self.H[m], self.L[m], self.C[m], self.V[m],
                            self.prev_close[m], None if self.quality is None else self.quality[m])


def parse_bi5(path: Path, scale: float = 1000.0) -> pd.DataFrame:
    """Dukascopy candle file: big-endian records (sec, open, close, low, high, volume)."""
    raw = lzma.decompress(path.read_bytes())
    n = len(raw) // 24
    arr = np.frombuffer(raw[: n * 24], dtype=">u4").reshape(n, 6).astype(np.int64)
    vol = np.frombuffer(raw[: n * 24], dtype=">f4").reshape(n, 6)[:, 5].astype(float)
    day = pd.Timestamp(path.name[:10], tz="UTC")
    idx = day + pd.to_timedelta(arr[:, 0], unit="s")
    return pd.DataFrame({"open": arr[:, 1] / scale, "close": arr[:, 2] / scale, "low": arr[:, 3] / scale,
                         "high": arr[:, 4] / scale, "volume": vol}, index=idx)


def early_close_days(dates) -> set:
    """US half days (13:00 close): day after Thanksgiving, Dec 24, Jul 3 - excluded."""
    out = set()
    for d in pd.DatetimeIndex(dates):
        if d.month == 11 and d.weekday() == 4 and 23 <= d.day <= 29:
            out.add(d)
        if (d.month, d.day) in ((12, 24), (7, 3)):
            out.add(d)
    return out


def load_us500(side: str = "BID", rebuild: bool = False) -> IntradayData:
    PROC.mkdir(parents=True, exist_ok=True)
    cache = PROC / f"us500_rth_{side}.npz"
    if cache.exists() and not rebuild:
        z = np.load(cache, allow_pickle=False)
        q = pd.read_csv(PROC / f"us500_rth_{side}_quality.csv", index_col=0, parse_dates=True)
        return IntradayData(pd.DatetimeIndex(z["dates"]), z["O"], z["H"], z["L"], z["C"], z["V"],
                            z["prev_close"], q[q.used])
    files = sorted(RAW.glob(f"*/*_{side}.bi5"))
    half = early_close_days([pd.Timestamp(f.name[:10]) for f in files])
    days, O, H, L, C, V, qrows = [], [], [], [], [], [], []
    for f in files:
        d = pd.Timestamp(f.name[:10])
        if d in half:
            continue
        df = parse_bi5(f)
        ny = df.index.tz_convert("America/New_York")
        mins = ny.hour * 60 + ny.minute - (9 * 60 + 30)
        sel = (mins >= 0) & (mins < N_BARS) & (ny.normalize().tz_localize(None) == d)
        rth = df[sel]
        pos = mins[sel]
        if len(rth) < N_BARS * 0.95:
            qrows.append({"date": d, "bars": len(rth), "used": False, "reason": "incomplete"})
            continue
        a = np.full((N_BARS, 5), np.nan)
        a[pos] = rth[["open", "high", "low", "close", "volume"]].values
        flat = int(((a[:, 1] == a[:, 2]) & (a[:, 4] == 0)).sum())
        qrows.append({"date": d, "bars": len(rth), "flat_zero_vol_bars": flat, "used": True, "reason": ""})
        days.append(d)
        O.append(a[:, 0]); H.append(a[:, 1]); L.append(a[:, 2]); C.append(a[:, 3]); V.append(a[:, 4])
    O, H, L, C, V = (np.array(x) for x in (O, H, L, C, V))
    # forward-fill any missing minute inside the session with a flat bar at the previous close
    for k in range(1, N_BARS):
        miss = np.isnan(C[:, k])
        C[miss, k] = C[miss, k - 1]
        O[miss, k] = H[miss, k] = L[miss, k] = C[miss, k]
    prev_close = np.r_[np.nan, C[:-1, -1]]
    q = pd.DataFrame(qrows).set_index("date")
    q = q[q.used]
    dates = pd.DatetimeIndex(days)
    np.savez_compressed(cache, dates=dates.values.astype("datetime64[ns]"), O=O, H=H, L=L, C=C, V=V,
                        prev_close=prev_close)
    q.to_csv(PROC / f"us500_rth_{side}_quality.csv")
    return IntradayData(dates, O, H, L, C, V, prev_close, q)


def quality_filter(d: IntradayData, max_first_move_bar: int = 2, max_flat_share: float = 0.20,
                   min_month_coverage: float = 0.95) -> tuple[IntradayData, pd.DataFrame]:
    """Keep sessions whose price is live from the open (moves within the first bars) and has few
    flat minutes; start the sample at the first month where >= 95% of sessions qualify.
    A data rule only - it never looks at strategy results."""
    moving = d.H != d.L
    first_move = np.where(moving.any(axis=1), moving.argmax(axis=1), N_BARS)
    flat = (d.H == d.L).mean(axis=1)
    ok = (first_move <= max_first_move_bar) & (flat <= max_flat_share)
    q = pd.DataFrame({"first_move_bar": first_move, "flat_share": flat, "ok": ok}, index=d.dates)
    monthly = q["ok"].groupby(q.index.to_period("M")).mean()
    good = monthly[monthly >= min_month_coverage]
    start = good.index[0].to_timestamp() if len(good) else d.dates[-1]
    keep = ok & (d.dates >= start)
    q["kept"] = keep
    return d.subset(keep), q


HISTDATA = ROOT / "data" / "raw" / "histdata"


def load_us500_histdata(rebuild: bool = False) -> IntradayData:
    return load_histdata("SPXUSD", rebuild)


def load_histdata(symbol: str = "SPXUSD", rebuild: bool = False) -> IntradayData:
    """HistData.com SPXUSD 1-minute bars (S&P 500 CFD, futures-based, ~23h trading).

    Timestamps are New York local time (verified: the 16:15-18:00 daily futures break sits at the
    same local time in summer and winter). Only NYSE sessions (SPY calendar) are kept; early-close
    days are excluded; a session needs >= 95% of its 390 regular-session minutes.
    """
    import zipfile

    PROC.mkdir(parents=True, exist_ok=True)
    tag = "us500_rth_HISTDATA" if symbol == "SPXUSD" else f"{symbol.lower()}_rth_HISTDATA"
    cache = PROC / f"{tag}.npz"
    qpath = PROC / f"{tag}_quality.csv"
    if cache.exists() and not rebuild:
        z = np.load(cache, allow_pickle=False)
        return IntradayData(pd.DatetimeIndex(z["dates"]), z["O"], z["H"], z["L"], z["C"], z["V"],
                            z["prev_close"], pd.read_csv(qpath, index_col=0, parse_dates=True).query("used"))
    frames = []
    for f in sorted(HISTDATA.glob(f"{symbol}_*.zip")):
        with zipfile.ZipFile(f) as zf:
            name = [n for n in zf.namelist() if n.lower().endswith(".csv")][0]
            df = pd.read_csv(zf.open(name), sep=";", header=None, names=["ts", "o", "h", "l", "c", "v"])
        frames.append(df)
    df = pd.concat(frames)
    df["ts"] = pd.to_datetime(df["ts"], format="%Y%m%d %H%M%S")
    df = df.drop_duplicates("ts").sort_values("ts")
    df["date"] = df["ts"].dt.normalize()
    df["m"] = df["ts"].dt.hour * 60 + df["ts"].dt.minute - (9 * 60 + 30)
    rth = df[(df["m"] >= 0) & (df["m"] < N_BARS)]
    spy = pd.read_csv(ROOT / "data" / "raw" / "yahoo_SPY.csv", index_col=0, parse_dates=True).index
    half = early_close_days(spy)
    days, O, H, L, C, qrows = [], [], [], [], [], []
    for d, g in rth.groupby("date"):
        if d not in spy or d in half:
            continue
        present = np.zeros(N_BARS, bool)
        present[g["m"].values] = True
        runs = np.diff(np.flatnonzero(np.r_[True, present, True])) - 1
        max_gap = int(runs.max()) if len(runs) else N_BARS
        if len(g) < N_BARS * 0.80 or max_gap > 15:
            qrows.append({"date": d, "bars": len(g), "max_gap": max_gap, "used": False})
            continue
        a = np.full((N_BARS, 4), np.nan)
        a[g["m"].values] = g[["o", "h", "l", "c"]].values
        qrows.append({"date": d, "bars": len(g), "max_gap": max_gap, "used": True})
        days.append(d)
        O.append(a[:, 0]); H.append(a[:, 1]); L.append(a[:, 2]); C.append(a[:, 3])
    O, H, L, C = (np.array(x) for x in (O, H, L, C))
    if np.isnan(C[:, 0]).any():   # a missing first minute: use the first available open
        for i in np.flatnonzero(np.isnan(C[:, 0])):
            k = np.flatnonzero(~np.isnan(C[i]))[0]
            O[i, 0] = H[i, 0] = L[i, 0] = C[i, 0] = O[i, k]
    for k in range(1, N_BARS):
        miss = np.isnan(C[:, k])
        C[miss, k] = C[miss, k - 1]
        O[miss, k] = H[miss, k] = L[miss, k] = C[miss, k]
    V = np.ones_like(C)  # no volume in this source
    prev_close = np.r_[np.nan, C[:-1, -1]]
    dates = pd.DatetimeIndex(days)
    np.savez_compressed(cache, dates=dates.values.astype("datetime64[ns]"), O=O, H=H, L=L, C=C, V=V,
                        prev_close=prev_close)
    q = pd.DataFrame(qrows).set_index("date")
    q.to_csv(qpath)
    q = q[q.used]
    return IntradayData(dates, O, H, L, C, V, prev_close, q)


# --------------------------------------------------------------------------- helpers (causal)
def twap(d: IntradayData) -> np.ndarray:
    """Session average of typical price up to and including bar t (VWAP proxy: CFD tick
    volume is not exchange volume, so a time-weighted average is used)."""
    tp = (d.H + d.L + d.C) / 3.0
    return np.cumsum(tp, axis=1) / np.arange(1, tp.shape[1] + 1)


def avg_range(d: IntradayData, n: int = 20) -> np.ndarray:
    """Mean regular-session (high-low)/open over the PREVIOUS n sessions (known at the open)."""
    r = d.H.max(axis=1) / d.L.min(axis=1) - 1.0
    s = pd.Series(r).rolling(n, min_periods=n).mean().shift(1)
    return s.values


@dataclass
class DaySignals:
    """One planned trade per day (entry_bar = -1 means no trade)."""
    entry_bar: np.ndarray
    direction: np.ndarray
    entry_kind: np.ndarray            # 0 market at the bar open, 1 stop order at level, 2 limit at level
    entry_level: np.ndarray
    stop: np.ndarray                  # price, nan = none
    target: np.ndarray                # (D,) price, or (D, N) per-bar level known before each bar; nan = none
    exit_bar: np.ndarray              # exit at this bar's close if still open
    name: str = ""
    params: dict = field(default_factory=dict)

    @staticmethod
    def empty(D: int, name="", params=None) -> "DaySignals":
        return DaySignals(np.full(D, -1), np.zeros(D, int), np.zeros(D, int), np.full(D, np.nan),
                          np.full(D, np.nan), np.full(D, np.nan), np.full(D, N_BARS - 1), name, params or {})


# --------------------------------------------------------------------------- engine
def simulate(d: IntradayData, s: DaySignals, cost_bps: float = 1.0, stop_slip_bps: float = 1.0,
             leverage: np.ndarray | float = 1.0) -> tuple[pd.Series, pd.DataFrame]:
    """Run the planned trades. Returns (daily return series, trade log)."""
    D = len(d)
    cost = cost_bps / 1e4
    slip = stop_slip_bps / 1e4
    lev = np.broadcast_to(np.asarray(leverage, float), (D,))
    dyn_target = s.target.ndim == 2
    daily = np.zeros(D)
    rows = []
    for i in np.flatnonzero(s.entry_bar >= 0):
        e = int(s.entry_bar[i])
        x = int(s.exit_bar[i])
        if e > x or e >= d.C.shape[1]:   # session length (390 US, 510 Europe, 360 Japan)
            continue
        side = int(s.direction[i])
        o = d.O[i, e]
        lvl = s.entry_level[i]
        if s.entry_kind[i] == 1:      # stop entry: fill at the level, or the open if gapped through
            entry = max(o, lvl) if side > 0 else min(o, lvl)
        elif s.entry_kind[i] == 2:    # limit entry
            entry = min(o, lvl) if side > 0 else max(o, lvl)
        else:
            entry = o
        stop = s.stop[i]
        Hs, Ls, Os = d.H[i, e:x + 1], d.L[i, e:x + 1], d.O[i, e:x + 1]
        n = len(Hs)
        # stop: active from the entry bar on
        if np.isfinite(stop):
            hit = Ls <= stop if side > 0 else Hs >= stop
            k_stop = int(np.argmax(hit)) if hit.any() else n
        else:
            k_stop = n
        # target: not on the entry bar (intrabar order unknown -> no credit)
        tgt = s.target[i, e:x + 1] if dyn_target else np.full(n, s.target[i])
        if np.isfinite(tgt).any():
            th = (Hs >= tgt) if side > 0 else (Ls <= tgt)
            th = th & np.isfinite(tgt)
            th[0] = False
            k_tgt = int(np.argmax(th)) if th.any() else n
        else:
            k_tgt = n
        if k_stop <= k_tgt and k_stop < n:
            k = k_stop
            if k == 0:   # on the entry bar: if already through the stop, out at the entry price
                px = min(entry, stop) if side > 0 else max(entry, stop)
            else:
                px = min(Os[k], stop) if side > 0 else max(Os[k], stop)
            px *= (1 - slip) if side > 0 else (1 + slip)
            reason = "stop"
        elif k_tgt < n:
            k = k_tgt
            t = tgt[k]
            px = max(Os[k], t) if side > 0 else min(Os[k], t)
            reason = "target"
        else:
            k = n - 1
            px = d.C[i, x]
            reason = "time"
        gross = side * (px / entry - 1.0)
        ret = lev[i] * (gross - 2 * cost)
        daily[i] += ret
        rows.append((d.dates[i], side, e, entry, e + k, px, reason, ret, lev[i]))
    trades = pd.DataFrame(rows, columns=["date", "side", "entry_bar", "entry_px", "exit_bar", "exit_px",
                                         "reason", "ret", "leverage"])
    return pd.Series(daily, index=d.dates, name=s.name), trades


def risk_leverage(d: IntradayData, s: DaySignals, risk: float = 0.01, max_lev: float = 4.0) -> np.ndarray:
    """Zarattini-Aziz sizing: risk `risk` of equity to the stop, capped at max_lev x."""
    ref = np.where(s.entry_kind == 0, d.O[np.arange(len(d)), np.clip(s.entry_bar, 0, d.C.shape[1] - 1)],
                   s.entry_level)
    dist = np.abs(ref - s.stop) / ref
    lev = np.where(np.isfinite(dist) & (dist > 0), np.minimum(max_lev, risk / dist), 1.0)
    return lev


# --------------------------------------------------------------------------- strategy 1: ORB
def orb(d: IntradayData, minutes: int = 5, mode: str = "candle", target_r: float | None = None,
        last_entry: str = "15:00") -> DaySignals:
    """Opening-range breakout.

    mode='candle'   (Zarattini & Aziz 2023): direction of the first `minutes` candle; enter at the
                    open of the next bar; stop at the opposite end of the opening range.
    mode='breakout' (Crabel 1990): resting stop orders at the opening-range high and low; first one
                    touched after the range is formed (until `last_entry`) is the trade; stop at the
                    opposite end. Days where one bar breaks both sides are skipped (ambiguous).
    target_r: optional profit target at target_r x initial risk; otherwise exit at the close.
    """
    D = len(d)
    s = DaySignals.empty(D, f"ORB {minutes}m {mode}" + (f" T{target_r:g}R" if target_r else ""),
                         dict(minutes=minutes, mode=mode, target_r=target_r))
    orh = d.H[:, :minutes].max(axis=1)
    orl = d.L[:, :minutes].min(axis=1)
    if mode == "candle":
        o0, c0 = d.O[:, 0], d.C[:, minutes - 1]
        side = np.sign(c0 - o0).astype(int)
        ok = side != 0
        s.entry_bar[ok] = minutes
        s.direction[:] = side
        s.stop[:] = np.where(side > 0, orl, orh)
        entry_ref = d.O[:, minutes]
    else:
        le = bar(last_entry)
        for i in range(D):
            up = d.H[i, minutes:le + 1] > orh[i]
            dn = d.L[i, minutes:le + 1] < orl[i]
            ku = int(np.argmax(up)) if up.any() else 10 ** 6
            kd = int(np.argmax(dn)) if dn.any() else 10 ** 6
            if ku == kd:  # none, or both on the same bar
                continue
            k = min(ku, kd)
            side = 1 if ku < kd else -1
            s.entry_bar[i] = minutes + k
            s.direction[i] = side
            s.entry_kind[i] = 1
            s.entry_level[i] = orh[i] if side > 0 else orl[i]
            s.stop[i] = orl[i] if side > 0 else orh[i]
        entry_ref = s.entry_level
    if target_r:
        risk = np.abs(entry_ref - s.stop)
        s.target[:] = entry_ref + s.direction * target_r * risk
    return s


# --------------------------------------------------------------------------- strategy 2: midday
def midday_fade(d: IntradayData, k: float = 0.4, start: str = "11:30", end: str = "14:00",
                time_stop: str = "15:00", stop_mult: float = 1.0) -> DaySignals:
    """Midday mean reversion: when price stretches more than k x (20-day average daily range)
    away from the session average price, fade it at the next bar's open. Target: back to the
    session average (resting limit, level known before each bar). Stop: a further
    stop_mult x k x range. Time stop. One trade per day."""
    D = len(d)
    s = DaySignals.empty(D, f"Midday fade k={k} ts={time_stop}", dict(k=k, time_stop=time_stop, stop_mult=stop_mult))
    tw = twap(d)
    rng = avg_range(d)
    a, b = bar(start), bar(end)
    dev = (d.C - tw) / tw / rng[:, None]
    tgt = np.full_like(d.C, np.nan)
    tgt[:, 1:] = tw[:, :-1]          # level for bar t is the average through bar t-1
    s.target = tgt
    s.exit_bar[:] = bar(time_stop) - 1   # exit at the close of the bar ending at time_stop
    for i in range(D):
        if not np.isfinite(rng[i]):
            continue
        w = np.abs(dev[i, a - 1:b]) > k        # signal on bar close t, entry at t+1 (a..b)
        if not w.any():
            continue
        t = a - 1 + int(np.argmax(w))
        side = -int(np.sign(dev[i, t]))
        s.entry_bar[i] = t + 1
        s.direction[i] = side
        px = d.O[i, t + 1]
        s.stop[i] = px * (1 - side * stop_mult * k * rng[i])
    return s


def midday_pullback(d: IntradayData, stop_r: float | None = 0.5, trend: str = "twap",
                    start: str = "11:30", end: str = "14:00") -> DaySignals:
    """Midday pullback in the morning trend: if at 11:30 the session is trending (trend='twap':
    close above both the open and the session average, mirror for down; trend='orb30': the
    direction of a 30-minute opening-range breakout before 11:30), buy (sell) the first pullback
    to the session average between `start` and `end` with a resting limit order; stop
    stop_r x 20-day average range away; exit at the close."""
    D = len(d)
    s = DaySignals.empty(D, f"Midday pullback {trend} stop={stop_r}", dict(trend=trend, stop_r=stop_r))
    tw = twap(d)
    rng = avg_range(d)
    a, b = bar(start), bar(end)
    orh, orl = d.H[:, :30].max(axis=1), d.L[:, :30].min(axis=1)
    for i in range(D):
        if not np.isfinite(rng[i]):
            continue
        c = d.C[i, a - 1]
        if trend == "twap":
            side = 1 if (c > d.O[i, 0] and c > tw[i, a - 1]) else (-1 if (c < d.O[i, 0] and c < tw[i, a - 1]) else 0)
        else:
            up = (d.H[i, 30:a] > orh[i]).any()
            dn = (d.L[i, 30:a] < orl[i]).any()
            side = 1 if (up and not dn) else (-1 if (dn and not up) else 0)
        if side == 0:
            continue
        lvl = tw[i, a - 1:b - 1]                       # level for bars a..b-1
        touch = d.L[i, a:b] <= lvl if side > 0 else d.H[i, a:b] >= lvl
        if not touch.any():
            continue
        k = int(np.argmax(touch))
        s.entry_bar[i] = a + k
        s.direction[i] = side
        s.entry_kind[i] = 2
        s.entry_level[i] = lvl[k]
        if stop_r is not None:
            s.stop[i] = lvl[k] * (1 - side * stop_r * rng[i])
    return s


# --------------------------------------------------------------------------- strategy 3: closing hour
def closing_momentum(d: IntradayData, signal: str = "first30", entry: str = "15:30",
                     min_move: float = 0.0) -> DaySignals:
    """Closing-hour trend continuation; exit at the close.

    signal='first30'      (Gao, Han, Li & Zhou 2018): sign of the return from the previous close
                          to 10:00 (overnight + first half hour).
    signal='first30_rth'  same, regular session only (open to 10:00).
    signal='first30+pen'  trade only when the first half hour and 15:00-15:30 agree (Gao et al.).
    signal='day_open'     sign of the move from today's open to the bar before entry.
    signal='day_twap'     sign of price vs the session average just before entry.
    min_move: required |move| in units of the 20-day average range (trend-strength filter).
    """
    D = len(d)
    e = bar(entry)
    s = DaySignals.empty(D, f"Close {signal} @{entry} min={min_move}", dict(signal=signal, entry=entry, min_move=min_move))
    rng = avg_range(d)
    c10 = d.C[:, bar("09:59")]
    pre = d.C[:, e - 1]
    if signal == "first30":
        mv = c10 / d.prev_close - 1
    elif signal == "first30_rth":
        mv = c10 / d.O[:, 0] - 1
    elif signal == "first30+pen":
        m1 = c10 / d.prev_close - 1
        m2 = d.C[:, bar("15:29")] / d.O[:, bar("15:00")] - 1
        mv = np.where(np.sign(m1) == np.sign(m2), m1, 0.0)
        e = bar("15:30")
        s.params["entry"] = "15:30"
    elif signal == "day_open":
        mv = pre / d.O[:, 0] - 1
    elif signal == "day_twap":
        mv = pre / twap(d)[:, e - 1] - 1
    else:
        raise ValueError(signal)
    mv = np.nan_to_num(mv, nan=0.0)
    side = np.sign(mv).astype(int)
    ok = side != 0
    if min_move:
        ok &= np.isfinite(rng) & (np.abs(mv) >= min_move * np.nan_to_num(rng, nan=np.inf))
    s.entry_bar[ok] = e
    s.direction[:] = side
    return s


def random_direction(d: IntradayData, s: DaySignals, rng: np.random.Generator) -> DaySignals:
    """Null model: same trade days, entry times, entry types, risk distances and exits, but a
    coin-flip direction. Stops and fixed targets are mirrored around the entry reference price;
    dynamic targets (session average) are replaced by a fixed target at the same initial distance."""
    D = len(s.direction)
    flip = rng.choice([-1, 1], size=D)
    eb = np.clip(s.entry_bar, 0, d.C.shape[1] - 1)
    ref = np.where(s.entry_kind == 0, d.O[np.arange(D), eb], s.entry_level)
    side = s.direction * flip
    stop = np.where(flip < 0, 2 * ref - s.stop, s.stop)
    if s.target.ndim == 2:
        t0 = s.target[np.arange(D), eb]
        dist = np.abs(t0 - ref)
        target = ref + side * dist
    else:
        target = np.where(flip < 0, 2 * ref - s.target, s.target)
    # a mirrored resting entry must be re-expressed: keep market entries only for the null
    kind = np.zeros(D, int)
    return DaySignals(s.entry_bar.copy(), side, kind, np.full(D, np.nan), stop, target,
                      s.exit_bar.copy(), s.name + " [random]", s.params)


# --------------------------------------------------------------------------- iteration-3 rules (verbatim)
def noise_momentum(d: IntradayData, lookback: int = 14, step: int = 30, cost: float = 1e-4,
                   band_mult: float = 1.0, rand=None, return_close_pos: bool = False):
    """Noise-boundary intraday momentum (Zarattini, Aziz & Barbon 2024) - see 04_four_strategies.py.
    return_close_pos: also return the position held into the close (closed there), for trade netting."""
    move = np.abs(d.C / d.O[:, [0]] - 1)
    sigma = pd.DataFrame(move).rolling(lookback, min_periods=lookback).mean().shift(1).values * band_mult
    tw = twap(d)
    top = np.maximum(d.O[:, 0], np.nan_to_num(d.prev_close, nan=d.O[:, 0]))
    bot = np.minimum(d.O[:, 0], np.nan_to_num(d.prev_close, nan=d.O[:, 0]))
    n = d.C.shape[1]
    checks = list(range(29, n - 30, step))   # 30 min after the open .. 30 min before the close
    daily = np.zeros(len(d))
    ntr = np.zeros(len(d), int)
    close_pos = np.zeros(len(d), int)
    for i in range(len(d)):
        if np.isnan(sigma[i]).any():
            continue
        pos, entry, ret = 0, 0.0, 0.0
        for k in checks:
            c = d.C[i, k]
            ub, lb = top[i] * (1 + sigma[i, k]), bot[i] * (1 - sigma[i, k])
            want = pos
            if pos > 0 and c < max(ub, tw[i, k]):
                want = 0
            elif pos < 0 and c > min(lb, tw[i, k]):
                want = 0
            if want == 0:
                want = 1 if c > ub else (-1 if c < lb else 0)
                if want != 0 and rand is not None:
                    want = want * rand[i]
            if want != pos:
                px = d.O[i, k + 1]
                if pos != 0:
                    ret += pos * (px / entry - 1) - cost
                if want != 0:
                    entry = px
                    ret -= cost
                    ntr[i] += 1
                pos = want
        if pos != 0:
            ret += pos * (d.C[i, -1] / entry - 1) - cost
        daily[i] = ret
        close_pos[i] = pos
    if return_close_pos:
        return pd.Series(daily, index=d.dates), ntr, pd.Series(close_pos, index=d.dates)
    return pd.Series(daily, index=d.dates), ntr


def ibs_strategy(d: IntradayData, calendar: pd.DatetimeIndex, thr: float = 0.2, cost: float = 1e-4,
                 k: int | None = None, random_days=None):
    """IBS mean reversion at 15:50, one-day hold (Pagonidis 2014) - see 04_four_strategies.py."""
    k = d.C.shape[1] - 10 if k is None else k        # 10 minutes before the close
    pos_in_cal = pd.DatetimeIndex(calendar).get_indexer(d.dates)
    hi = d.H[:, :k].max(axis=1)
    lo = d.L[:, :k].min(axis=1)
    ibs = (d.C[:, k - 1] - lo) / np.where(hi > lo, hi - lo, np.nan)
    sig = ibs < thr if random_days is None else random_days
    daily = np.zeros(len(d))
    n = 0
    for i in np.flatnonzero(sig[:-1]):
        if pos_in_cal[i + 1] != pos_in_cal[i] + 1:
            continue
        daily[i + 1] += d.O[i + 1, k] / d.O[i, k] - 1 - 2 * cost
        n += 1
    return pd.Series(daily, index=d.dates), sig, n


def load_histdata_local(symbol: str, folder: Path, tz: str, open_hm: str, close_hm: str,
                        rebuild: bool = False) -> IntradayData:
    """Foreign index CFD (HistData, New York-time stamps) -> local cash session open..close."""
    import zipfile

    PROC.mkdir(parents=True, exist_ok=True)
    cache = PROC / f"{symbol.lower()}_local_HISTDATA.npz"
    if cache.exists() and not rebuild:
        z = np.load(cache, allow_pickle=False)
        return IntradayData(pd.DatetimeIndex(z["dates"]), z["O"], z["H"], z["L"], z["C"], z["V"], z["prev_close"])
    frames = []
    for f in sorted(Path(folder).glob(f"{symbol}_*.zip")):
        with zipfile.ZipFile(f) as zf:
            name = [n for n in zf.namelist() if n.lower().endswith(".csv")][0]
            frames.append(pd.read_csv(zf.open(name), sep=";", header=None, names=["ts", "o", "h", "l", "c", "v"]))
    df = pd.concat(frames)
    ts = pd.to_datetime(df["ts"], format="%Y%m%d %H%M%S")
    ts = ts.dt.tz_localize("America/New_York", ambiguous="NaT", nonexistent="NaT").dt.tz_convert(tz)
    df = df.assign(ts=ts).dropna(subset=["ts"]).drop_duplicates("ts").sort_values("ts")
    oh, om = map(int, open_hm.split(":"))
    ch, cm = map(int, close_hm.split(":"))
    n = (ch * 60 + cm) - (oh * 60 + om)
    df["m"] = df["ts"].dt.hour * 60 + df["ts"].dt.minute - (oh * 60 + om)
    df["date"] = df["ts"].dt.tz_localize(None).dt.normalize()
    rth = df[(df["m"] >= 0) & (df["m"] < n) & (df["ts"].dt.weekday < 5)]
    days, O, H, L, C = [], [], [], [], []
    for d, g in rth.groupby("date"):
        present = np.zeros(n, bool)
        present[g["m"].values] = True
        runs = np.diff(np.flatnonzero(np.r_[True, present, True])) - 1
        if len(g) < n * 0.80 or (runs.max() if len(runs) else n) > 15:
            continue
        a = np.full((n, 4), np.nan)
        a[g["m"].values] = g[["o", "h", "l", "c"]].values
        days.append(d); O.append(a[:, 0]); H.append(a[:, 1]); L.append(a[:, 2]); C.append(a[:, 3])
    O, H, L, C = (np.array(x) for x in (O, H, L, C))
    for i in np.flatnonzero(np.isnan(C[:, 0])):
        k = np.flatnonzero(~np.isnan(C[i]))[0]
        O[i, 0] = H[i, 0] = L[i, 0] = C[i, 0] = O[i, k]
    for k in range(1, n):
        miss = np.isnan(C[:, k])
        C[miss, k] = C[miss, k - 1]
        O[miss, k] = H[miss, k] = L[miss, k] = C[miss, k]
    V = np.ones_like(C)
    prev_close = np.r_[np.nan, C[:-1, -1]]
    dates = pd.DatetimeIndex(days)
    np.savez_compressed(cache, dates=dates.values.astype("datetime64[ns]"), O=O, H=H, L=L, C=C, V=V, prev_close=prev_close)
    return IntradayData(dates, O, H, L, C, V, prev_close)
