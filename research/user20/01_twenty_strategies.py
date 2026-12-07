"""Iteration 11: the user's 20 trading strategies. PRE-REGISTERED (written before any run).

Why: the user supplied a list of 20 popular technical strategies (trend-following, breakout,
mean-reversion, price-action / quantitative) and asked for them to be implemented and tested. Each gets ONE
exact rule set, fixed here before any result is seen, with the parameters the user gave (EMA 20/50/200,
ADX 14 > 25, Donchian 20, Ichimoku 9/26/52, Supertrend 10/3, RSI 14 30/70, Stochastic 14/3/3, ...).
Where a description is vague ("confirmation", "ranging market", "unusually far"), the standard textbook
reading is written down below. No parameter is tuned. 20 counted trials (one per strategy).
All data was examined in earlier iterations: these are tests on research data, evidence rather than proof.

DATA (all on disk; nothing new is downloaded)
  Daily, 56 instruments in 5 asset classes:
    equities (32 ETFs): SPY QQQ IWM EFA EEM IYR + 9 sector + 17 country ETFs
    bonds (5 ETFs): TLT IEF LQD TIP HYG
    commodities (8 ETFs): GLD SLV DBC USO UNG DBA DBB CPER
    FX: 9 G10 currencies vs USD, USD-funded excess returns including the interest differential. Yahoo FX
        highs/lows are unreliable (2-6% of bars inconsistent), so FX bars are close-only (O = H = L = C).
    crypto (2): BTC-USD, ETH-USD (Yahoo, 7 days a week)
    Evaluation 2004-01-01 -> 2026-11-30; an instrument enters after 260 bars of its own history.
  Intraday: 1-minute cash-session bars of 6 index CFDs (HistData; no exchange volume), after the iteration-3
    quality filter: S&P 500, Nasdaq 100, DAX, FTSE 100, Nikkei 225, Euro Stoxx 50 (ends 2019-02).
    Logic runs on 5-minute bars built from the 1-minute bars; stops and targets are checked on 1-minute bars.

EXECUTION AND COSTS
  Daily: signal at the close of day t. ETFs and crypto trade at the next open, FX at the next close (Yahoo
    FX opens are not reliable). Long/short: the descriptions trade both directions.
    Size: each new position (and each reversal) is sized at entry to 10% annualised volatility (60-day
    close-to-close volatility, capped at 4x notional) and kept until the position changes.
    Returns are in excess of T-bills (shorts earn the cash rate, longs pay it); FX uses USD-funded excess returns.
    Costs per side on traded notional: equity and bond ETFs 5 bp, commodity ETFs 10 bp, FX 2 bp, crypto 10 bp.
    A strategy's portfolio: equal weight across the live instruments of a class, equal weight across classes.
  Intraday: one trade per market per day, flat at the close; signals on completed 5-minute bars; entry at the
    next 1-minute bar's open (market) unless stated; 1 bp per side + 1 bp extra slippage on stops (index
    futures level); sensitivity at 2.5 bp per side (CFD). Signals from 30 minutes after the open (60 for #13)
    until 60 minutes before the close. Pooled = equal weight of the markets in sample on each day.

SHARED EXIT for the breakout rules #7-#10, "E_BRK": exit at the close when the close crosses back through the
  20-day SMA against the position, or after 20 days.

RULES (daily unless marked INTRADAY; long rules are mirrored for shorts)
 1 EMA crossover: long while EMA20 > EMA50 and close > EMA200; short while EMA20 < EMA50 and close < EMA200;
   otherwise flat.
 2 ADX trend strength: when ADX(14) > 25, long if +DI > -DI, short if -DI > +DI; flat when ADX <= 25.
 3 Donchian: long when the close exceeds the highest high of the previous 20 days, short when it falls below
   the lowest low of the previous 20 days; hold until the opposite signal.
 4 Ichimoku (9, 26, 52): long while close > cloud (both spans, plotted 26 ahead), Tenkan > Kijun and close >
   close 26 days earlier (Chikou confirmation); short mirrored; otherwise flat.
 5 Supertrend (10, 3): ATR(10) (Wilder), bands (H+L)/2 +/- 3 ATR with the standard ratchet; long after a close
   above the upper band, short after a close below the lower band; always in.
 6 INTRADAY ORB: opening range = first 30 minutes; the first 5-minute close above its high (below its low)
   -> long (short) at the next minute; stop at the opposite end of the range; exit at the close.
 7 Bollinger squeeze: BB(20, 2) bandwidth at a 120-day low on any of the last 5 days, then a close above the
   upper band (below the lower) confirmed by volume above its previous 20-day average (FX, no volume:
   MACD(12,26,9) histogram on the trade's side). Exit E_BRK.
 8 Volatility expansion: ATR(14) in the bottom 20% of its last 250 values on any of the previous 5 days
   (compression), then a day whose true range >= 1.5 x the previous ATR(14), closing up and in the top 30%
   of its range (long) / down and in the bottom 30% (short). Exit E_BRK.
 9 Breakout and retest: a close above the previous 20-day high sets level X; within the next 10 days, a day
   whose low comes within 0.5 ATR(14) of X while the close holds >= X -> long. A close below X before the
   retest cancels the setup. Exit E_BRK.
10 Volume breakout (ETFs and crypto only, which have exchange volume): a close above the previous 20-day high
   with volume > 1.5 x its previous 20-day average -> long. Exit E_BRK.
11 RSI reversal: RSI(14) below 30 on one of the last 3 days and a close above the previous day's high (price-
   action confirmation) -> long; exit when RSI(14) > 50 or after 20 days.
12 Bollinger reversion: in a ranging market (ADX(14) < 25), a close back above the lower band after a close
   below it -> long; target the middle band (exit at a close >= SMA20) or 20 days.
13 INTRADAY VWAP reversion, TWAP PROXY. The index data has no exchange volume, so this uses a time-weighted
   session average: it is NOT a genuine VWAP. Bands = session average +/- 2 time-weighted standard deviations;
   a 5-minute close back inside after a close outside -> fade; target the session average (updated every
   minute); stop at the extreme of the last 3 five-minute bars; else exit at the close.
14 Stochastic (14, 3, 3): slow %K crosses above %D with both below 20 the bar before -> long; exit at the next
   opposite crossover or after 20 days.
15 Keltner reversion: EMA20 +/- 2 ATR(10); in a ranging market (ADX(14) < 25), a close back above the lower
   channel after a close below it -> long; exit at a close >= EMA20 or after 20 days.
16 INTRADAY liquidity sweep: equal highs = two confirmed 5-minute swing highs (2 bars each side) at least 3
   bars apart within 5 bp of each other; a bar that trades above that level and closes back below it (same
   or next bar) is a sweep; a later 5-minute close below the latest swing low, within 6 bars, is the market
   structure shift -> short at the next minute; stop at the sweep's high; target 2R; else exit at the close.
   Mirrored for equal lows.
17 INTRADAY fair value gap: trend = previous session close vs its 20-session average; a 3-candle gap in the
   trend direction (bullish: low of candle 3 > high of candle 1) formed from 30 minutes after the open; a
   limit order at the gap's near edge, valid 60 minutes; stop beyond candle 1; target 2R; else exit at the
   close. The first gap to fill is the trade.
18 Pairs trading: every January and July, among the 32 equity ETFs, Engle-Granger cointegration on the past
   504 days of log prices (OLS hedge ratio; ADF(1) t < -3.34, the 5% critical value); the 5 most cointegrated
   pairs, each ETF used once. Next 6 months: z-score of the spread with the formation mean and standard
   deviation; |z| > 2 -> buy the cheap leg, sell the rich one (gross 1 per pair, 1/5 of capital each); exit
   when z crosses 0 or at the end of the period. 5 bp per side per leg. Next-open execution.
19 MACD divergence (12, 26, 9): two confirmed swing lows (3 bars each side) 5-60 days apart, price lower low,
   MACD line higher low; then a close above the highest high between them within 20 days -> long; exit on a
   close below the second swing low, a bearish MACD / signal cross, or after 40 days.
20 INTRADAY pivot points: classic floor pivots from the previous session (P, R1, S1, R2, S2); a 5-minute bar
   that pierces S1 (S2) and closes back above it -> long; stop at that bar's low; target P (S1); mirrored at
   R1 / R2; else exit at the close. Requires the previous session to be adjacent.

PASS CRITERIA (per strategy; all five needed for PASS)
  1. Net Sharpe of the strategy portfolio > 0 with t >= 2 (daily 2004-2026; intraday pooled).
  2. Net Sharpe > 0 in both halves (daily 2004-2014 / 2015-2026; intraday to 2018 / from 2019).
  3. Breadth: net Sharpe > 0 in a majority of its asset classes (3 of 5; #10: 3 of 4) or in 4 of the 6
     intraday markets; pairs: >= 50% of the 6-month periods with trades profitable.
  4. Not just market exposure: daily - Newey-West alpha t >= 2 against the always-long version of the same
     instruments and weights; intraday - beats random-direction trades (same days, entries, stop and target
     distances; 200 simulations, p < 0.05; run only when 1-3 pass).
  5. Deflated Sharpe probability >= 0.95, counting every registered trial.
  Verdict: PASS = all five; PROMISING = 1-3 pass but 4 or 5 fails; otherwise REJECT.
  PASS or PROMISING only (diagnostic; nothing is adopted): correlation with P0 and the Sharpe of 80% P0 + 20%
  strategy (scaled to P0's volatility), 2011-08 -> 2026-11, paired stationary bootstrap (block 10, 3000 draws).
  P0 stays frozen; a candidate could only enter a separate paper challenger with the user's approval.
"""
import json
import os
import sys
import time
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
import pandas as pd

from qtr import intraday as I
from qtr import panel_repair as PR
from qtr import registry as REG
from qtr.data import load_rf_daily
from qtr.fx import FX, excess_returns
from qtr.montecarlo import deflated_sharpe, newey_west_alpha, stationary_bootstrap_idx

np.seterr(divide="ignore", invalid="ignore")
# Added 2026-12-05 (after iteration 21): QTR_PANELS=repaired runs on the repaired 1-minute index panels
# (qtr/panel_repair.py) and writes to results/user20/repaired/. The default reproduces every original result.
PANELS = os.environ.get("QTR_PANELS", "original")
assert PANELS in ("original", "repaired"), f"QTR_PANELS={PANELS!r}"
OUT = ROOT / "results" / "user20" / ("repaired" if PANELS == "repaired" else "")
OUT.mkdir(parents=True, exist_ok=True)
END, EVAL, SPLIT, ISPLIT = (pd.Timestamp(x) for x in ("2026-12-01", "2004-01-01", "2015-01-01", "2019-01-01"))
WARMUP, VOLWIN, TVOL, WCAP, MAXH = 260, 60, 0.10, 4.0, 20
CLASSES = {
    "equities": ["SPY", "QQQ", "IWM", "EFA", "EEM", "IYR", "XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV",
                 "XLY", "EWA", "EWC", "EWD", "EWG", "EWH", "EWI", "EWJ", "EWL", "EWN", "EWP", "EWQ", "EWS", "EWU",
                 "EWW", "EWZ", "EWT", "EWY"],
    "bonds": ["TLT", "IEF", "LQD", "TIP", "HYG"],
    "commodities": ["GLD", "SLV", "DBC", "USO", "UNG", "DBA", "DBB", "CPER"],
    "fx": list(FX),
    "crypto": ["BTC-USD", "ETH-USD"],
}
COST = {"equities": 5e-4, "bonds": 5e-4, "commodities": 10e-4, "fx": 2e-4, "crypto": 10e-4}
rng = np.random.default_rng(1111)


# =============================================================================== data
def yahoo(t):
    df = pd.read_csv(ROOT / f"data/raw/yahoo_{t.replace('^', 'IDX_').replace('=', '_')}.csv", index_col=0, parse_dates=True)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df[(df.index < END) & df["close"].notna() & (df["close"] > 0)]


spy = yahoo("SPY")
CAL_ALL = spy.index
CAL = CAL_ALL[CAL_ALL >= EVAL]
RF = load_rf_daily(CAL_ALL)


def load_instruments():
    out = {}
    for cls, names in CLASSES.items():
        if cls == "fx":
            continue
        for t in names:
            df = yahoo(t)
            O, H, L, C, V = (np.array(df[c], float) for c in ("open", "high", "low", "close", "volume"))
            prevc = np.r_[C[0], C[:-1]]
            O = np.where(O > 0, O, prevc)
            H = np.fmax(np.fmax(H, O), C)
            L = np.fmin(np.fmin(L, O), C)
            V = np.nan_to_num(V)
            if cls == "crypto":
                ann = (RF * 252).reindex(df.index.union(RF.index)).ffill().reindex(df.index)
                rf, ppy = np.nan_to_num(np.array(ann / 365.0, float)), 365
            else:
                rf, ppy = np.nan_to_num(np.array(RF.reindex(df.index).ffill(), float)), 252
            out[t] = dict(name=t, cls=cls, dates=df.index, O=O, H=H, L=L, C=C, V=V, has_vol=True, rf=rf, ppy=ppy, ex=None)
    ex, _, spot, _ = excess_returns(str(END.date()))
    for c in CLASSES["fx"]:
        s = spot[c].dropna()
        s = s[s.index < END]
        C = np.array(s, float)
        e = np.nan_to_num(np.array(ex[c].reindex(s.index), float))
        out[c] = dict(name=c, cls="fx", dates=s.index, O=C.copy(), H=C.copy(), L=C.copy(), C=C, V=np.zeros_like(C),
                      has_vol=False, rf=np.zeros_like(C), ppy=252, ex=e)
    return out


# =============================================================================== indicators (causal, 1-D)
def ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False, min_periods=n).mean().to_numpy(dtype=float)


def rma(x, n):
    return pd.Series(x).ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean().to_numpy(dtype=float)


def sma(x, n):
    return pd.Series(x).rolling(n, min_periods=n).mean().to_numpy(dtype=float)


def rstd(x, n):
    return pd.Series(x).rolling(n, min_periods=n).std(ddof=0).to_numpy(dtype=float)


def rmax(x, n):
    return pd.Series(x, dtype=float).rolling(n, min_periods=n).max().to_numpy(dtype=float)


def rmin(x, n):
    return pd.Series(x, dtype=float).rolling(n, min_periods=n).min().to_numpy(dtype=float)


def sh1(x):
    x = np.asarray(x, float)
    return np.r_[np.nan, x[:-1]]


def true_range(H, L, C):
    pc = sh1(C)
    tr = np.fmax(H - L, np.fmax(np.abs(H - pc), np.abs(L - pc)))
    tr[0] = H[0] - L[0]
    return tr


def atr(H, L, C, n):
    return rma(true_range(H, L, C), n)


def adx_parts(H, L, C, n=14):
    up = np.r_[0.0, H[1:] - H[:-1]]
    dn = np.r_[0.0, L[:-1] - L[1:]]
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    a = atr(H, L, C, n)
    pdi = 100 * rma(pdm, n) / a
    mdi = 100 * rma(mdm, n) / a
    dx = 100 * np.abs(pdi - mdi) / (pdi + mdi)
    return rma(dx, n), pdi, mdi


def rsi(C, n=14):
    d = np.r_[np.nan, np.diff(C)]
    up, dn = rma(np.clip(d, 0, None), n), rma(np.clip(-d, 0, None), n)
    r = 100 - 100 / (1 + up / dn)
    return np.where(np.isfinite(up) & (dn == 0), 100.0, r)


def macd(C, f=12, s=26, g=9):
    line = ema(C, f) - ema(C, s)
    return line, pd.Series(line).ewm(span=g, adjust=False, min_periods=g).mean().to_numpy(dtype=float)


def bollinger(C, n=20, k=2.0):
    m, sd = sma(C, n), rstd(C, n)
    return m, m + k * sd, m - k * sd


def hold(el, es, xl, xs, max_hold=None):
    """Event entries -> position (+1/0/-1) decided at each close. Exits are checked before entries, so an
    opposite entry on an exit bar reverses the position."""
    T = len(el)
    p = np.zeros(T)
    pos, age = 0, 0
    for t in range(T):
        if pos == 1:
            age += 1
            if xl[t] or (max_hold and age >= max_hold):
                pos = 0
        elif pos == -1:
            age += 1
            if xs[t] or (max_hold and age >= max_hold):
                pos = 0
        if pos == 0:
            if el[t]:
                pos, age = 1, 0
            elif es[t]:
                pos, age = -1, 0
        p[t] = pos
    return p


def e_brk(C, el, es):
    m = sma(C, 20)
    return hold(el, es, C < m, C > m, MAXH)


# =============================================================================== daily rules
def s01_ema(x):
    C = x["C"]
    e20, e50, e200 = ema(C, 20), ema(C, 50), ema(C, 200)
    return np.where((e20 > e50) & (C > e200), 1.0, np.where((e20 < e50) & (C < e200), -1.0, 0.0))


def s02_adx(x):
    a, pdi, mdi = adx_parts(x["H"], x["L"], x["C"])
    return np.where(a > 25, np.where(pdi > mdi, 1.0, np.where(mdi > pdi, -1.0, 0.0)), 0.0)


def s03_donchian(x):
    H, L, C = x["H"], x["L"], x["C"]
    hh, ll = sh1(rmax(H, 20)), sh1(rmin(L, 20))
    p = np.zeros(len(C))
    pos = 0.0
    for t in range(len(C)):
        if C[t] > hh[t]:
            pos = 1.0
        elif C[t] < ll[t]:
            pos = -1.0
        p[t] = pos
    return p


def s04_ichimoku(x):
    H, L, C = x["H"], x["L"], x["C"]
    tenkan = (rmax(H, 9) + rmin(L, 9)) / 2
    kijun = (rmax(H, 26) + rmin(L, 26)) / 2
    A = np.r_[np.full(26, np.nan), ((tenkan + kijun) / 2)[:-26]]
    B = np.r_[np.full(26, np.nan), ((rmax(H, 52) + rmin(L, 52)) / 2)[:-26]]
    c26 = np.r_[np.full(26, np.nan), C[:-26]]
    up = (C > np.maximum(A, B)) & (tenkan > kijun) & (C > c26)
    dn = (C < np.minimum(A, B)) & (tenkan < kijun) & (C < c26)
    return np.where(up, 1.0, np.where(dn, -1.0, 0.0))


def s05_supertrend(x, n=10, m=3.0):
    H, L, C = x["H"], x["L"], x["C"]
    a = atr(H, L, C, n)
    hl2 = (H + L) / 2
    up, dn = hl2 - m * a, hl2 + m * a
    p = np.zeros(len(C))
    trend, fu, fd = 1, np.nan, np.nan
    for t in range(len(C)):
        if not np.isfinite(a[t]):
            continue
        if not np.isfinite(fu):
            fu, fd = up[t], dn[t]
            continue
        nfu = max(up[t], fu) if C[t - 1] > fu else up[t]
        nfd = min(dn[t], fd) if C[t - 1] < fd else dn[t]
        if trend == -1 and C[t] > fd:
            trend = 1
        elif trend == 1 and C[t] < fu:
            trend = -1
        fu, fd = nfu, nfd
        p[t] = trend
    return p


def s07_squeeze(x):
    C, V = x["C"], x["V"]
    m, U, Lo = bollinger(C)
    bw = (U - Lo) / m
    sq = (bw <= rmin(bw, 120) * (1 + 1e-12)).astype(float)
    recent = rmax(sq, 5) > 0
    if x["has_vol"]:
        confl = confs = V > sh1(sma(V, 20))
    else:
        line, sg = macd(C)
        confl, confs = line - sg > 0, line - sg < 0
    return e_brk(C, recent & (C > U) & confl, recent & (C < Lo) & confs)


def s08_volexp(x):
    H, L, C = x["H"], x["L"], x["C"]
    a = atr(H, L, C, 14)
    pr = pd.Series(a).rolling(250, min_periods=250).rank(pct=True).to_numpy(dtype=float)
    comp = sh1(rmax((pr <= 0.2).astype(float), 5)) > 0
    tr, a1, cp = true_range(H, L, C), sh1(a), sh1(C)
    rg = H - L
    loc = np.where(rg > 0, (C - L) / np.where(rg > 0, rg, 1.0), 0.5)
    strong = comp & (tr >= 1.5 * a1)
    el = strong & (C > cp) & ((loc >= 0.7) | (rg == 0))
    es = strong & (C < cp) & ((loc <= 0.3) | (rg == 0))
    return e_brk(C, el, es)


def s09_retest(x):
    H, L, C = x["H"], x["L"], x["C"]
    R, S, a = sh1(rmax(H, 20)), sh1(rmin(L, 20)), atr(H, L, C, 14)
    T = len(C)
    el, es = np.zeros(T, bool), np.zeros(T, bool)
    pl = ps = None
    for t in range(T):
        if pl is not None:
            lv, av, t0 = pl
            if t - t0 > 10 or C[t] < lv:
                pl = None
            elif L[t] <= lv + 0.5 * av:
                el[t], pl = True, None
        if ps is not None:
            lv, av, t0 = ps
            if t - t0 > 10 or C[t] > lv:
                ps = None
            elif H[t] >= lv - 0.5 * av:
                es[t], ps = True, None
        if np.isfinite(a[t]):
            if C[t] > R[t]:
                pl = (R[t], a[t], t)
            if C[t] < S[t]:
                ps = (S[t], a[t], t)
    return e_brk(C, el, es)


def s10_volbreak(x):
    if not x["has_vol"]:
        return None
    H, L, C, V = x["H"], x["L"], x["C"], x["V"]
    hv = V > 1.5 * sh1(sma(V, 20))
    return e_brk(C, (C > sh1(rmax(H, 20))) & hv, (C < sh1(rmin(L, 20))) & hv)


def s11_rsi(x):
    H, L, C = x["H"], x["L"], x["C"]
    r = rsi(C, 14)
    el = (rmin(r, 3) < 30) & (C > sh1(H))
    es = (rmax(r, 3) > 70) & (C < sh1(L))
    return hold(el, es, r > 50, r < 50, MAXH)


def s12_bbrev(x):
    H, L, C = x["H"], x["L"], x["C"]
    m, U, Lo = bollinger(C)
    f = adx_parts(H, L, C)[0] < 25
    el = f & (sh1(C) < sh1(Lo)) & (C > Lo)
    es = f & (sh1(C) > sh1(U)) & (C < U)
    return hold(el, es, C >= m, C <= m, MAXH)


def s14_stoch(x):
    H, L, C = x["H"], x["L"], x["C"]
    hh, ll = rmax(H, 14), rmin(L, 14)
    K = sma(100 * (C - ll) / np.where(hh > ll, hh - ll, np.nan), 3)
    D = sma(K, 3)
    Kp, Dp = sh1(K), sh1(D)
    up, dn = (Kp <= Dp) & (K > D), (Kp >= Dp) & (K < D)
    return hold(up & (Kp < 20) & (Dp < 20), dn & (Kp > 80) & (Dp > 80), dn, up, MAXH)


def s15_keltner(x):
    H, L, C = x["H"], x["L"], x["C"]
    mid = ema(C, 20)
    a10 = atr(H, L, C, 10)
    up, lo = mid + 2 * a10, mid - 2 * a10
    f = adx_parts(H, L, C)[0] < 25
    el = f & (sh1(C) < sh1(lo)) & (C > lo)
    es = f & (sh1(C) > sh1(up)) & (C < up)
    return hold(el, es, C >= mid, C <= mid, MAXH)


def s19_macd_div(x):
    H, L, C = x["H"], x["L"], x["C"]
    line, sg = macd(C)
    T = len(C)
    p = np.zeros(T)
    pos, age, stop = 0, 0, np.nan
    lows, highs = [], []
    setup_l = setup_s = None
    for t in range(T):
        j = t - 3
        if j >= 3 and np.isfinite(line[j]):
            if L[j] < L[j - 3:j].min() and L[j] <= L[j + 1:t + 1].min():
                if lows and 5 <= j - lows[-1][0] <= 60 and L[j] < lows[-1][1] and line[j] > lows[-1][2]:
                    setup_l = (H[lows[-1][0]:j + 1].max(), L[j], t + 20)
                lows.append((j, L[j], line[j]))
            if H[j] > H[j - 3:j].max() and H[j] >= H[j + 1:t + 1].max():
                if highs and 5 <= j - highs[-1][0] <= 60 and H[j] > highs[-1][1] and line[j] < highs[-1][2]:
                    setup_s = (L[highs[-1][0]:j + 1].min(), H[j], t + 20)
                highs.append((j, H[j], line[j]))
        cdn = t > 0 and line[t - 1] >= sg[t - 1] and line[t] < sg[t]
        cup = t > 0 and line[t - 1] <= sg[t - 1] and line[t] > sg[t]
        if pos == 1:
            age += 1
            if C[t] < stop or cdn or age >= 40:
                pos = 0
        elif pos == -1:
            age += 1
            if C[t] > stop or cup or age >= 40:
                pos = 0
        if setup_l is not None and t > setup_l[2]:
            setup_l = None
        if setup_s is not None and t > setup_s[2]:
            setup_s = None
        if pos == 0:
            if setup_l is not None and C[t] > setup_l[0]:
                pos, age, stop, setup_l = 1, 0, setup_l[1], None
            elif setup_s is not None and C[t] < setup_s[0]:
                pos, age, stop, setup_s = -1, 0, setup_s[1], None
        p[t] = pos
    return p


DAILY = [
    (1, "EMA crossover 20/50 + 200 filter", "trend-following", s01_ema, {"ema": [20, 50, 200]}),
    (2, "ADX trend strength", "trend-following", s02_adx, {"adx": 14, "threshold": 25}),
    (3, "Donchian channel breakout", "trend-following", s03_donchian, {"channel": 20}),
    (4, "Ichimoku cloud", "trend-following", s04_ichimoku, {"periods": [9, 26, 52], "chikou": True}),
    (5, "Supertrend", "trend-following", s05_supertrend, {"atr": 10, "mult": 3}),
    (7, "Bollinger band squeeze", "breakout", s07_squeeze, {"bb": [20, 2], "squeeze_lookback": 120, "recent": 5, "exit": "E_BRK"}),
    (8, "Volatility expansion", "breakout", s08_volexp, {"atr": 14, "pct_rank": [250, 0.2], "tr_mult": 1.5, "exit": "E_BRK"}),
    (9, "Breakout and retest", "breakout", s09_retest, {"level": 20, "window": 10, "atr_tol": 0.5, "exit": "E_BRK"}),
    (10, "Volume breakout", "breakout", s10_volbreak, {"level": 20, "vol_mult": 1.5, "exit": "E_BRK"}),
    (11, "RSI reversal", "mean-reversion", s11_rsi, {"rsi": 14, "levels": [30, 70], "exit_rsi": 50, "max_hold": 20}),
    (12, "Bollinger band reversion", "mean-reversion", s12_bbrev, {"bb": [20, 2], "adx_max": 25, "max_hold": 20}),
    (14, "Stochastic reversal", "mean-reversion", s14_stoch, {"stoch": [14, 3, 3], "levels": [20, 80], "max_hold": 20}),
    (15, "Keltner channel reversion", "mean-reversion", s15_keltner, {"ema": 20, "atr": 10, "mult": 2, "adx_max": 25}),
    (19, "MACD divergence", "price-action/quant", s19_macd_div, {"macd": [12, 26, 9], "swing": 3, "gap": [5, 60], "max_hold": 40}),
]


# =============================================================================== daily engine
def realise(x, p):
    """Signal (decided at each close) -> sized position -> daily net/gross excess returns on the
    instrument's own calendar, plus the always-long benchmark."""
    p = np.asarray(p, float).copy()
    T = len(p)
    p[:WARMUP] = 0.0
    if T > WARMUP and p[WARMUP] != 0:          # a trade already running at the warm-up boundary is skipped
        k = WARMUP
        while k < T and p[k] == p[WARMUP]:
            k += 1
        p[WARMUP:k] = 0.0
    C, O = x["C"], x["O"]
    r_cc = x["ex"] if x["cls"] == "fx" else np.r_[0.0, C[1:] / C[:-1] - 1]
    vol = pd.Series(r_cc).rolling(VOLWIN, min_periods=VOLWIN).std().to_numpy(dtype=float) * np.sqrt(x["ppy"])
    w = np.nan_to_num(np.minimum(WCAP, TVOL / vol), nan=0.0, posinf=0.0)
    run = np.r_[0, np.cumsum(p[1:] != p[:-1])]
    starts = np.r_[0, np.flatnonzero(p[1:] != p[:-1]) + 1]
    pos = p * w[starts][run]
    p1, p2, p3 = np.r_[0.0, pos[:-1]], np.r_[0.0, 0.0, pos[:-2]], np.r_[0.0, 0.0, 0.0, pos[:-3]]
    cost = COST[x["cls"]]
    if x["cls"] == "fx":                        # executed at the next close
        gross = p2 * r_cc
        tc = cost * np.abs(p2 - p3)
        bench = np.r_[0.0, 0.0, w[:-2]] * r_cc
    else:                                       # executed at the next open
        cp = np.r_[C[0], C[:-1]]
        gap, rest = (O - cp) / cp, (C - O) / cp
        gross = p2 * gap + p1 * rest - p1 * x["rf"]
        tc = cost * np.abs(p1 - p2)
        bench = np.r_[0.0, w[:-1]] * (r_cc - x["rf"])
    entries = (p != 0) & (p != np.r_[0.0, p[:-1]])
    return pd.DataFrame({"net": gross - tc, "gross": gross, "bench": bench, "live": np.arange(T) >= WARMUP,
                         "entries": entries.astype(float), "invested": (p != 0).astype(float)}, index=x["dates"])


def bucket(df):
    """Own calendar -> NYSE sessions (weekend / holiday returns go to the next session)."""
    idx = CAL.searchsorted(df.index, side="left")
    ok = (idx < len(CAL)) & (df.index >= EVAL)
    g = df[ok].groupby(CAL[idx[ok]])
    out = g[["net", "gross", "bench", "entries"]].sum()
    out["live"] = g["live"].max().astype(bool)
    out["invested"] = g["invested"].max()
    return out.reindex(CAL)


def aggregate(per):
    cls_out, tot = {}, {}
    for cls, names in CLASSES.items():
        mem = [n for n in names if n in per]
        if not mem:
            continue
        live = pd.DataFrame({n: per[n]["live"].fillna(False).astype(bool) for n in mem})
        cls_out[cls] = {k: pd.DataFrame({n: per[n][k] for n in mem}).where(live).mean(axis=1)
                        for k in ("net", "gross", "bench", "invested")}
        cls_out[cls]["live_years"] = float(live.sum().sum() / 252)
        cls_out[cls]["entries"] = float(pd.DataFrame({n: per[n]["entries"] for n in mem}).where(live).sum().sum())
    for k in ("net", "gross", "bench", "invested"):
        tot[k] = pd.DataFrame({c: v[k] for c, v in cls_out.items()}).mean(axis=1).fillna(0.0)
    return cls_out, tot


def sr(a):
    a = np.asarray(a, float)
    s = a.std(axis=-1)
    return np.where(s > 0, a.mean(axis=-1) / np.where(s > 0, s, 1) * np.sqrt(252), 0.0)


def stats(r):
    r = pd.Series(r).fillna(0.0)
    s = float(sr(r.values))
    w = (1 + r).cumprod()
    return {"sharpe": s, "t": s * np.sqrt(len(r) / 252), "ann_return": float(r.mean() * 252),
            "vol": float(r.std() * np.sqrt(252)), "max_drawdown": float((w / w.cummax() - 1).min())}


def paired(a, b, n=3000):
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = np.array([sr(b[ii]) - sr(a[ii]) for ii in (stationary_bootstrap_idx(len(a), 10, rng) for _ in range(n))])
    return float(sr(b) - sr(a)), float(np.mean(d <= 0))


# =============================================================================== pairs (#18)
def adf_t(e):
    de = np.diff(e)
    y, X = de[1:], np.column_stack([e[1:-1], de[:-1]])
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    res = y - X @ b
    cov = res @ res / (len(y) - 2) * np.linalg.inv(X.T @ X)
    return b[0] / np.sqrt(cov[0, 0])


def pairs_book(inst):
    names = CLASSES["equities"]
    Cd = pd.DataFrame({t: pd.Series(inst[t]["C"], index=inst[t]["dates"]) for t in names}).reindex(CAL_ALL)
    Od = pd.DataFrame({t: pd.Series(inst[t]["O"], index=inst[t]["dates"]) for t in names}).reindex(CAL_ALL)
    first = Cd.apply(lambda s: s.first_valid_index())
    Cd = Cd.ffill(limit=5).where(CAL_ALL.values[:, None] >= first.values[None, :])
    Od = Od.where(Od.notna(), Cd.shift(1))
    logp = np.log(Cd)
    yrs = range(EVAL.year, 2027)
    forms = [CAL_ALL[CAL_ALL >= pd.Timestamp(f"{y}-{m:02d}-01")][0] for y in yrs for m in (1, 7)
             if pd.Timestamp(f"{y}-{m:02d}-01") < CAL_ALL[-1]]
    P = np.zeros(Cd.shape)
    col = {t: i for i, t in enumerate(names)}
    periods = []
    for k, f in enumerate(forms):
        i0 = CAL_ALL.get_loc(f)
        i1 = CAL_ALL.get_loc(forms[k + 1]) - 1 if k + 1 < len(forms) else len(CAL_ALL) - 1
        win = logp.iloc[i0 - 504:i0]
        elig = [c for c in names if win[c].notna().all()]
        cand = []
        for a, b in combinations(elig, 2):
            y, xx = win[a].to_numpy(float), win[b].to_numpy(float)
            beta = np.cov(y, xx, ddof=1)[0, 1] / np.var(xx, ddof=1)
            alpha = y.mean() - beta * xx.mean()
            e = y - alpha - beta * xx
            cand.append((adf_t(e), a, b, alpha, beta, e.mean(), e.std(ddof=1)))
        cand.sort(key=lambda z: z[0])
        used, chosen = set(), []
        for c in cand:
            if c[0] >= -3.34 or len(chosen) == 5:
                break
            if c[1] in used or c[2] in used:
                continue
            chosen.append(c)
            used |= {c[1], c[2]}
        n_trades = 0
        for (tadf, a, b, alpha, beta, mu, sd) in chosen:
            seg = logp.iloc[i0:i1 + 1]
            z = ((seg[a] - alpha - beta * seg[b] - mu) / sd).to_numpy(float)
            state, sp = 0, np.zeros(len(z))
            for q, zz in enumerate(z):
                if np.isfinite(zz):
                    if state == 0:
                        if zz > 2:
                            state, n_trades = -1, n_trades + 1
                        elif zz < -2:
                            state, n_trades = 1, n_trades + 1
                    elif (state == 1 and zz >= 0) or (state == -1 and zz <= 0):
                        state = 0
                if q == len(z) - 1:
                    state = 0
                sp[q] = state
            g = 1 + abs(beta)
            P[i0:i1 + 1, col[a]] += 0.2 * sp / g
            P[i0:i1 + 1, col[b]] += -0.2 * beta * sp / g
        periods.append((f, CAL_ALL[min(i1 + 1, len(CAL_ALL) - 1)], len(chosen), n_trades))
    C, O = Cd.to_numpy(float), Od.to_numpy(float)
    cp = np.vstack([C[:1], C[:-1]])
    gap, rest = np.nan_to_num((O - cp) / cp), np.nan_to_num((C - O) / cp)
    p1 = np.vstack([np.zeros((1, P.shape[1])), P[:-1]])
    p2 = np.vstack([np.zeros((2, P.shape[1])), P[:-2]])
    gross = (p2 * gap + p1 * rest).sum(axis=1)
    net = gross - (COST["equities"] * np.abs(p1 - p2)).sum(axis=1)
    out = pd.DataFrame({"net": net, "gross": gross}, index=CAL_ALL).loc[CAL]
    eqw = pd.DataFrame(gap + rest, index=CAL_ALL, columns=names).where(Cd.notna()).mean(axis=1).loc[CAL] - RF.loc[CAL]
    per_pnl = []
    for (f, f_end, npairs, ntr) in periods:
        if ntr:
            per_pnl.append(float(out["net"][(out.index > f) & (out.index <= f_end)].sum()))
    return out, eqw.fillna(0.0), periods, per_pnl


# =============================================================================== intraday
def five(O, H, L, C):
    m = len(C) // 5
    return O[0::5][:m], H[:5 * m].reshape(m, 5).max(1), L[:5 * m].reshape(m, 5).min(1), C[4::5][:m]


def f06_orb(O, H, L, C, cx):
    o5, h5, l5, c5 = five(O, H, L, C)
    bl = len(c5) - 13
    orh, orl = H[:30].max(), L[:30].min()
    for b in range(6, bl + 1):
        if c5[b] > orh:
            return dict(e=5 * (b + 1), dir=1, kind=0, lvl=np.nan, stop=orl, tgt=np.nan)
        if c5[b] < orl:
            return dict(e=5 * (b + 1), dir=-1, kind=0, lvl=np.nan, stop=orh, tgt=np.nan)
    return None


def f13_vwap_proxy(O, H, L, C, cx):
    tp = (H + L + C) / 3 - C[0]
    k = np.arange(1, len(tp) + 1)
    mu = np.cumsum(tp) / k
    sd = np.sqrt(np.maximum(np.cumsum(tp * tp) / k - mu * mu, 0.0))
    mu = mu + C[0]
    o5, h5, l5, c5 = five(O, H, L, C)
    bl = len(c5) - 13
    ends = 5 * np.arange(len(c5)) + 4
    up, lo, mid = mu[ends] + 2 * sd[ends], mu[ends] - 2 * sd[ends], mu[ends]
    for b in range(12, bl + 1):
        if c5[b - 1] < lo[b - 1] and lo[b] < c5[b] < mid[b]:
            return dict(e=5 * (b + 1), dir=1, kind=0, lvl=np.nan, stop=l5[b - 2:b + 1].min(), dyn=np.r_[np.nan, mu[:-1]])
        if c5[b - 1] > up[b - 1] and mid[b] < c5[b] < up[b]:
            return dict(e=5 * (b + 1), dir=-1, kind=0, lvl=np.nan, stop=h5[b - 2:b + 1].max(), dyn=np.r_[np.nan, mu[:-1]])
    return None


def f16_sweep(O, H, L, C, cx, tol=5e-4):
    o5, h5, l5, c5 = five(O, H, L, C)
    m = len(c5)
    bl = m - 13
    sh, sl, eqh, eql = [], [], [], []
    cand_s = cand_l = pend_s = pend_l = None
    for b in range(m):
        if pend_s is not None:                      # market structure shift after a sweep of equal highs
            mss, ext, exp = pend_s
            if b > exp:
                pend_s = None
            else:
                ext = max(ext, h5[b])
                if c5[b] < mss:
                    if 6 <= b <= bl:
                        r = c5[b]
                        return dict(e=5 * (b + 1), dir=-1, kind=0, lvl=np.nan, stop=ext, tgt=r - 2 * (ext - r))
                    pend_s = None
                else:
                    pend_s = (mss, ext, exp)
        if pend_l is not None:
            mss, ext, exp = pend_l
            if b > exp:
                pend_l = None
            else:
                ext = min(ext, l5[b])
                if c5[b] > mss:
                    if 6 <= b <= bl:
                        r = c5[b]
                        return dict(e=5 * (b + 1), dir=1, kind=0, lvl=np.nan, stop=ext, tgt=r + 2 * (r - ext))
                    pend_l = None
                else:
                    pend_l = (mss, ext, exp)
        if cand_s is not None:                      # traded above last bar, closed back below on this one?
            lvl, ext = cand_s
            cand_s = None
            if c5[b] < lvl and sl and pend_s is None:
                pend_s = (sl[-1][1], max(ext, h5[b]), b + 6)
        if cand_l is not None:
            lvl, ext = cand_l
            cand_l = None
            if c5[b] > lvl and sh and pend_l is None:
                pend_l = (sh[-1][1], min(ext, l5[b]), b + 6)
        hit = [lv for lv in eqh if h5[b] > lv]
        if hit:
            lvl = max(hit)
            eqh = [lv for lv in eqh if h5[b] <= lv]
            if c5[b] < lvl:
                if sl and pend_s is None:
                    pend_s = (sl[-1][1], h5[b], b + 6)
            else:
                cand_s = (lvl, h5[b])
        hit = [lv for lv in eql if l5[b] < lv]
        if hit:
            lvl = min(hit)
            eql = [lv for lv in eql if l5[b] >= lv]
            if c5[b] > lvl:
                if sh and pend_l is None:
                    pend_l = (sh[-1][1], l5[b], b + 6)
            else:
                cand_l = (lvl, l5[b])
        j = b - 2                                   # swing points confirmed at the close of bar b
        if j >= 2:
            if h5[j] > h5[j - 1] and h5[j] > h5[j - 2] and h5[j] >= h5[j + 1] and h5[j] >= h5[j + 2]:
                eqh += [max(h5[j], p1) for (j1, p1) in sh if j - j1 >= 3 and abs(h5[j] - p1) <= tol * h5[j]]
                sh.append((j, h5[j]))
            if l5[j] < l5[j - 1] and l5[j] < l5[j - 2] and l5[j] <= l5[j + 1] and l5[j] <= l5[j + 2]:
                eql += [min(l5[j], p1) for (j1, p1) in sl if j - j1 >= 3 and abs(l5[j] - p1) <= tol * l5[j]]
                sl.append((j, l5[j]))
    return None


def f17_fvg(O, H, L, C, cx):
    tr = cx["trend"]
    if not np.isfinite(tr) or tr == 0:
        return None
    o5, h5, l5, c5 = five(O, H, L, C)
    bl = len(c5) - 13
    last_e = len(C) - 60
    best = None
    for k in range(6, bl + 1):
        start = 5 * (k + 1)
        if best is not None and start >= best["e"]:
            break
        end = min(start + 59, last_e)
        if start > end:
            continue
        if tr > 0 and l5[k] > h5[k - 2]:
            lvl, stop = l5[k], l5[k - 2]
            hitb = L[start:end + 1] <= lvl
            if hitb.any():
                e = start + int(np.argmax(hitb))
                if best is None or e < best["e"]:
                    best = dict(e=e, dir=1, kind=2, lvl=lvl, stop=stop, tgt=lvl + 2 * (lvl - stop))
        if tr < 0 and h5[k] < l5[k - 2]:
            lvl, stop = h5[k], h5[k - 2]
            hitb = H[start:end + 1] >= lvl
            if hitb.any():
                e = start + int(np.argmax(hitb))
                if best is None or e < best["e"]:
                    best = dict(e=e, dir=-1, kind=2, lvl=lvl, stop=stop, tgt=lvl - 2 * (stop - lvl))
    return best


def f20_pivot(O, H, L, C, cx):
    ph, pl, pc = cx["prev"]
    if not np.isfinite(ph):
        return None
    P = (ph + pl + pc) / 3
    R1, S1, R2, S2 = 2 * P - pl, 2 * P - ph, P + (ph - pl), P - (ph - pl)
    o5, h5, l5, c5 = five(O, H, L, C)
    bl = len(c5) - 13
    for b in range(6, bl + 1):
        lt = S1 if l5[b] <= S2 < c5[b] else (P if l5[b] <= S1 < c5[b] else None)
        st = R1 if h5[b] >= R2 > c5[b] else (P if h5[b] >= R1 > c5[b] else None)
        if lt is not None and st is not None:
            continue
        if lt is not None and lt > c5[b]:
            return dict(e=5 * (b + 1), dir=1, kind=0, lvl=np.nan, stop=l5[b], tgt=lt)
        if st is not None and st < c5[b]:
            return dict(e=5 * (b + 1), dir=-1, kind=0, lvl=np.nan, stop=h5[b], tgt=st)
    return None


INTRADAY = [
    (6, "Opening range breakout (30 min)", "breakout", f06_orb, {"range_min": 30, "confirm": "5-min close", "stop": "opposite side"}),
    (13, "VWAP reversion (TWAP proxy, not true VWAP)", "mean-reversion", f13_vwap_proxy, {"bands_sd": 2, "target": "session average", "start_min": 60}),
    (16, "Liquidity sweep", "price-action/quant", f16_sweep, {"tf": "5m", "swing": 2, "equal_tol": 0.0005, "mss_bars": 6, "target_r": 2}),
    (17, "Fair value gap", "price-action/quant", f17_fvg, {"tf": "5m", "trend": "prev close vs SMA20", "order_min": 60, "target_r": 2}),
    (20, "Pivot point trading", "price-action/quant", f20_pivot, {"pivots": "classic daily", "levels": ["S1", "S2", "R1", "R2"]}),
]
MARKETS = {"S&P 500": "SPXUSD", "Nasdaq 100": "NSXUSD", "DAX": "GRXEUR", "FTSE 100": "UKXGBP",
           "Nikkei 225": "JPXJPY", "Euro Stoxx 50": "ETXEUR"}


def load_raw(sym):
    """Built sessions of one index panel and their quality-filtered subset; repaired when QTR_PANELS=repaired."""
    raw = I.load_histdata(sym) if sym in ("SPXUSD", "NSXUSD") else I.load_histdata_local(sym, None, None, None, None)
    d, _ = I.quality_filter(raw)
    if PANELS == "repaired":
        raw, d, _ = PR.repair(raw, d, sym)
    return raw, d


def load_markets():
    out = {}
    for name, sym in MARKETS.items():
        raw, d = load_raw(sym)
        if sym in ("SPXUSD", "NSXUSD"):
            cp = CAL_ALL.get_indexer(raw.dates)
            adj = np.r_[False, (cp[1:] == cp[:-1] + 1) & (cp[1:] >= 0)]
        else:
            adj = np.r_[False, np.diff(raw.dates.values).astype("timedelta64[D]").astype(int) <= 4]
        q = raw.dates.get_indexer(d.dates)
        Hr, Lr, Cr = raw.H.max(axis=1), raw.L.min(axis=1), raw.C[:, -1]
        sma20 = pd.Series(Cr).rolling(20, min_periods=20).mean().to_numpy(dtype=float)
        ctx = []
        for qi in q:
            ok = qi >= 1 and adj[qi]
            prev = (Hr[qi - 1], Lr[qi - 1], Cr[qi - 1]) if ok else (np.nan, np.nan, np.nan)
            trend = np.sign(Cr[qi - 1] - sma20[qi - 1]) if qi >= 1 and np.isfinite(sma20[qi - 1]) else np.nan
            ctx.append({"prev": prev, "trend": trend})
        out[name] = (d, ctx)
    return out


def build(d, ctx, fn, name):
    D, n = d.C.shape
    s = I.DaySignals.empty(D, name)
    s.exit_bar[:] = n - 1
    dyn = None
    for i in range(D):
        r = fn(d.O[i], d.H[i], d.L[i], d.C[i], ctx[i])
        if r is None:
            continue
        s.entry_bar[i], s.direction[i], s.entry_kind[i] = r["e"], r["dir"], r["kind"]
        s.entry_level[i], s.stop[i] = r["lvl"], r["stop"]
        if r.get("dyn") is not None:
            if dyn is None:
                dyn = np.full((D, n), np.nan)
            dyn[i] = r["dyn"]
        else:
            s.target[i] = r["tgt"]
    if dyn is not None:
        s.target = dyn
    return s


def pooled(series_by_market):
    """Equal weight of the markets in sample (first..last kept session) on each day."""
    idx = sorted(set().union(*[s.index for s in series_by_market.values()]))
    idx = pd.DatetimeIndex(idx)
    M = pd.DataFrame({k: s.reindex(idx) for k, s in series_by_market.items()})
    for k, s in series_by_market.items():
        live = (idx >= s.index[0]) & (idx <= s.index[-1])
        M[k] = M[k].fillna(0.0).where(live)
    return M.mean(axis=1).fillna(0.0)


def causality_intraday(mk, fn, n_days=60):
    """Bars at and after the entry are replaced by noise: the decision must not change."""
    d, ctx = mk
    bad = 0
    days = rng.permutation(len(d))[:400]
    tested = 0
    for i in days:
        r = fn(d.O[i], d.H[i], d.L[i], d.C[i], ctx[i])
        if r is None:
            continue
        cut = r["e"] + (1 if r["kind"] == 2 else 0)
        O, H, L, C = (a.copy() for a in (d.O[i], d.H[i], d.L[i], d.C[i]))
        noise = C[cut - 1] * np.cumprod(1 + rng.normal(0, 0.003, len(C) - cut))
        O[cut:], H[cut:], L[cut:], C[cut:] = noise, noise * 1.002, noise * 0.998, noise
        r2 = fn(O, H, L, C, ctx[i])
        same = r2 is not None and all(np.isclose(r[k], r2[k], equal_nan=True) for k in ("e", "dir", "stop", "lvl"))
        bad += not same
        tested += 1
        if tested >= n_days:
            break
    return tested, bad


# =============================================================================== run
def main():
    t0 = time.time()
    trials_before = REG.trial_sharpes().values
    INST = load_instruments()
    print(f"Loaded {len(INST)} daily instruments; trials registered before this iteration: {len(trials_before)}")

    # ---- causality: signals on truncated histories must equal the full-history signals
    probe = ["SPY", "TLT", "GLD", "EUR", "BTC-USD", "UNG"]
    for num, name, fam, fn, spec in DAILY:
        for nm in probe:
            x = INST[nm]
            full = fn(x)
            if full is None:
                continue
            for cut in (700, len(x["C"]) // 2, len(x["C"]) - 37):
                tx = {k: (v[:cut] if isinstance(v, np.ndarray) else v) for k, v in x.items()}
                tx["dates"] = x["dates"][:cut]
                assert np.array_equal(fn(tx), full[:cut]), f"look-ahead in #{num} on {nm} at {cut}"
    print("Causality check (daily rules, truncated histories): passed")

    res, daily_net = {}, {}
    for num, name, fam, fn, spec in DAILY:
        per = {}
        for nm, x in INST.items():
            p = fn(x)
            if p is not None:
                per[nm] = bucket(realise(x, p))
        cls, tot = aggregate(per)
        net = tot["net"]
        a = newey_west_alpha(net, tot["bench"].rename("bench").to_frame(), lags=10)
        cls_sr = {c: float(sr(v["net"].dropna().values)) for c, v in cls.items()}
        ent = sum(v["entries"] for v in cls.values())
        ly = sum(v["live_years"] for v in cls.values())
        r = {"num": num, "name": name, "family": fam, "kind": "daily", "spec": spec,
             "net": stats(net), "gross_sharpe": float(sr(tot["gross"].values)),
             "half1": float(sr(net[net.index < SPLIT].values)), "half2": float(sr(net[net.index >= SPLIT].values)),
             "by_class": cls_sr, "breadth": [int(sum(v > 0 for v in cls_sr.values())), len(cls_sr)],
             "alpha_t": float(a["t_alpha"]), "beta_vs_long": float(a["bench"]),
             "trades_per_instrument_year": float(ent / ly) if ly else 0.0,
             "time_in_market": float(tot["invested"][tot["invested"] > 0].mean()) if (tot["invested"] > 0).any() else 0.0}
        res[num] = r
        daily_net[f"U{num:02d}"] = net
        print(f"  #{num:2d} {name:34s} done ({time.time() - t0:.0f}s)")

    # ---- pairs
    pb, eqw, periods, per_pnl = pairs_book(INST)
    net = pb["net"]
    a = newey_west_alpha(net, eqw.rename("bench").to_frame(), lags=10)
    res[18] = {"num": 18, "name": "Pairs trading (equity ETFs)", "family": "price-action/quant", "kind": "pairs",
               "spec": {"universe": "32 equity ETFs", "formation": 504, "adf_crit": -3.34, "pairs": 5, "z": [2, 0], "period": "6m"},
               "net": stats(net), "gross_sharpe": float(sr(pb["gross"].values)),
               "half1": float(sr(net[net.index < SPLIT].values)), "half2": float(sr(net[net.index >= SPLIT].values)),
               "breadth": [int(sum(p > 0 for p in per_pnl)), len(per_pnl)], "alpha_t": float(a["t_alpha"]),
               "beta_vs_long": float(a["bench"]), "pairs_found_per_period": float(np.mean([p[2] for p in periods])),
               "trades_per_year": float(sum(p[3] for p in periods) / (len(CAL) / 252))}
    daily_net["U18"] = net
    print(f"  #18 pairs done ({time.time() - t0:.0f}s); pairs found per period {res[18]['pairs_found_per_period']:.1f}")

    # ---- intraday
    MK = load_markets()
    for num, name, fam, fn, spec in INTRADAY:
        for mk_name, mk in MK.items():
            tested, bad = causality_intraday(mk, fn)
            assert bad == 0, f"look-ahead in #{num} on {mk_name}: {bad}/{tested}"
    print("Causality check (intraday rules, bars after entry scrambled): passed")
    intraday_net, sigs = {}, {}
    for num, name, fam, fn, spec in INTRADAY:
        by_mk, by_mk_g, by_mk_c, ntr, nyr = {}, {}, {}, 0, 0.0
        sigs[num] = {}
        for mk_name, (d, ctx) in MK.items():
            s = build(d, ctx, fn, name)
            sigs[num][mk_name] = s
            by_mk[mk_name], tr = I.simulate(d, s, cost_bps=1.0, stop_slip_bps=1.0)
            by_mk_g[mk_name], _ = I.simulate(d, s, cost_bps=0.0, stop_slip_bps=0.0)
            by_mk_c[mk_name], _ = I.simulate(d, s, cost_bps=2.5, stop_slip_bps=1.0)
            ntr += len(tr)
            nyr += len(d) / 252
        net = pooled(by_mk)
        mk_sr = {k: float(sr(v.values)) for k, v in by_mk.items()}
        r = {"num": num, "name": name, "family": fam, "kind": "intraday", "spec": spec,
             "net": stats(net), "gross_sharpe": float(sr(pooled(by_mk_g).values)),
             "cfd_2_5bp_sharpe": float(sr(pooled(by_mk_c).values)),
             "half1": float(sr(net[net.index < ISPLIT].values)), "half2": float(sr(net[net.index >= ISPLIT].values)),
             "by_market": mk_sr, "breadth": [int(sum(v > 0 for v in mk_sr.values())), len(mk_sr)],
             "trades_per_market_year": float(ntr / nyr)}
        res[num] = r
        intraday_net[f"U{num:02d}"] = net
        print(f"  #{num:2d} {name:34s} done ({time.time() - t0:.0f}s)")

    # ---- criteria 1-3, then the expensive null only where 1-3 pass
    for num, r in res.items():
        need = 3 if r["kind"] == "daily" else (4 if r["kind"] == "intraday" else None)
        k, K = r["breadth"]
        c3 = (k >= (3 if K >= 4 else K) if r["kind"] == "daily" else
              (k >= 4 if r["kind"] == "intraday" else (K > 0 and k / K >= 0.5)))
        r["criteria"] = {"1 net Sharpe > 0, t >= 2": bool(r["net"]["sharpe"] > 0 and r["net"]["t"] >= 2),
                         "2 positive in both halves": bool(r["half1"] > 0 and r["half2"] > 0),
                         "3 breadth": bool(c3)}
    for num, name, fam, fn, spec in INTRADAY:
        r = res[num]
        if all(r["criteria"].values()):
            real = r["net"]["sharpe"]
            nulls = []
            for _ in range(200):
                bm = {}
                for mk_name, (d, ctx) in MK.items():
                    bm[mk_name], _ = I.simulate(d, I.random_direction(d, sigs[num][mk_name], rng), 1.0, 1.0)
                nulls.append(float(sr(pooled(bm).values)))
            r["null_p"] = float(np.mean(np.array(nulls) >= real))
        else:
            r["null_p"] = None
        r["criteria"]["4 beats random-direction trades"] = bool(r["null_p"] is not None and r["null_p"] < 0.05)
    for num, r in res.items():
        if r["kind"] != "intraday":
            r["criteria"]["4 alpha vs always-long, t >= 2"] = bool(r["alpha_t"] >= 2)

    # ---- deflated Sharpe with all registered trials plus these 20
    allnet = {**daily_net, **intraday_net}
    trials = np.r_[trials_before, [res[n]["net"]["sharpe"] for n in sorted(res)]]
    for num, r in res.items():
        s = allnet[f"U{num:02d}"]
        dsr = deflated_sharpe(s, pd.Series(0.0, index=s.index), trials)
        r["dsr"] = float(dsr["deflated_sharpe_prob"])
        r["dsr_expected_max_sharpe"] = float(dsr["expected_max_sharpe_annual_under_null"])
        r["criteria"]["5 deflated Sharpe >= 0.95"] = bool(r["dsr"] >= 0.95)
        c = list(r["criteria"].values())
        r["verdict"] = "PASS" if all(c) else ("PROMISING" if all(c[:3]) else "REJECT")

    # ---- P0 diagnostic for PASS / PROMISING
    p0 = pd.read_csv(ROOT / "results/improve/it10_daily.csv", index_col=0, parse_dates=True)["P0_netting"]
    for num, r in res.items():
        if r["verdict"] == "REJECT":
            continue
        s = allnet[f"U{num:02d}"].reindex(p0.index).fillna(0.0)
        s_scaled = s * p0.std() / s.std() if s.std() > 0 else s
        chg, p = paired(p0.values, (0.8 * p0 + 0.2 * s_scaled).values)
        r["p0_diagnostic"] = {"corr_with_P0": float(np.corrcoef(p0.values, s.values)[0, 1]),
                              "P0_sharpe": float(sr(p0.values)), "mix_sharpe": float(sr((0.8 * p0 + 0.2 * s_scaled).values)),
                              "change": chg, "p_change_le_0": p}

    # ---- registry (20 counted trials)
    data_desc = {"daily": "56 daily instruments (ETFs, G10 FX, BTC/ETH) 2004-2026 (seen)",
                 "pairs": "32 equity ETFs daily 2004-2026 (seen)",
                 "intraday": "6 index CFDs, 1-minute cash sessions 2010-2026 (seen)"}
    for num in sorted(res):
        r = res[num]
        m = {"is_sharpe": r["net"]["sharpe"], "t": r["net"]["t"], "gross_sharpe": r["gross_sharpe"],
             "half1": r["half1"], "half2": r["half2"], "breadth": f"{r['breadth'][0]}/{r['breadth'][1]}",
             "dsr": r["dsr"]}
        m.update({"alpha_t": r["alpha_t"]} if "alpha_t" in r else {"null_p": r["null_p"] if r["null_p"] is not None else float("nan")})
        REG.log_experiment("it11-user20", r["family"], f"U{num:02d} {r['name']}", r["spec"], data_desc[r["kind"]], m,
                           "candidate" if r["verdict"] != "REJECT" else "rejected")

    # ---- outputs
    (OUT / "it11_results.json").write_text(json.dumps({str(k): res[k] for k in sorted(res)}, indent=1, default=float))
    pd.DataFrame(daily_net).to_csv(OUT / "it11_daily_net_daily_rules.csv")
    pd.DataFrame(intraday_net).to_csv(OUT / "it11_daily_net_intraday_rules.csv")

    print("\n" + "=" * 132)
    print(f"{'#':>3} {'strategy':40s} {'net SR':>7} {'t':>5} {'gross':>6} {'half1':>6} {'half2':>6} {'breadth':>8} "
          f"{'alpha t/null p':>14} {'DSR':>6}  verdict")
    for num in sorted(res):
        r = res[num]
        c4 = f"{r['alpha_t']:.2f}" if "alpha_t" in r else ("-" if r["null_p"] is None else f"p {r['null_p']:.3f}")
        print(f"{num:>3} {r['name'][:40]:40s} {r['net']['sharpe']:7.2f} {r['net']['t']:5.2f} {r['gross_sharpe']:6.2f} "
              f"{r['half1']:6.2f} {r['half2']:6.2f} {r['breadth'][0]:>4}/{r['breadth'][1]:<3} {c4:>14} {r['dsr']:6.3f}  {r['verdict']}")
    print("\nBy asset class (daily rules, net Sharpe):")
    for num in sorted(res):
        r = res[num]
        if "by_class" in r:
            print(f"  #{num:2d} " + "  ".join(f"{c} {v:+.2f}" for c, v in r["by_class"].items())
                  + f" | trades/instrument/yr {r['trades_per_instrument_year']:.1f}, beta vs long {r['beta_vs_long']:+.2f}")
    print("By market (intraday rules, net Sharpe at 1 bp; pooled at 2.5 bp CFD cost):")
    for num in sorted(res):
        r = res[num]
        if "by_market" in r:
            print(f"  #{num:2d} " + "  ".join(f"{k} {v:+.2f}" for k, v in r["by_market"].items())
                  + f" | CFD {r['cfd_2_5bp_sharpe']:+.2f} | trades/market/yr {r['trades_per_market_year']:.0f}")
    r = res[18]
    print(f"Pairs: {r['pairs_found_per_period']:.1f} pairs per period, {r['trades_per_year']:.1f} trades/yr, "
          f"{r['breadth'][0]}/{r['breadth'][1]} periods with trades profitable")
    for num in sorted(res):
        if "p0_diagnostic" in res[num]:
            z = res[num]["p0_diagnostic"]
            print(f"P0 diagnostic #{num}: corr {z['corr_with_P0']:+.2f}; P0 {z['P0_sharpe']:.2f} -> 80/20 mix {z['mix_sharpe']:.2f} "
                  f"(change {z['change']:+.3f}, p {z['p_change_le_0']:.3f})")
    print(f"\nCounted trials after this iteration: {REG.n_trials()} | runtime {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
