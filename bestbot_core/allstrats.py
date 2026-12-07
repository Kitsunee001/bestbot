"""Every strategy that worked in this project, in one place (2026-12-07, user request: "get everything that worked
and implement it in the bot ... and then backtest it"). Read-only and paper: nothing here places orders, and the
live configuration (config/bot.json) decides what BestBot alerts on.

THE STRATEGIES (quant-trend-research iterations 1-30; ALL_STRATEGIES.md lists the evidence for each):
  PASS
    P1 bitcoin trend, version B (share of 9 trend rules long), 1:1       live in BestBot (alerts)
    P2 the same rule on ether and XRP, 1:1, equal weight                 computed here
    P3 volatility-managed index basket: 8 index CFDs, each
       min(1, 15% / 20-day volatility) / 8, 1:1                         computed here (also BestBot menu 12)
    P4 12-month time-series momentum across 36 markets, 1:1              computed here
    P5 RSI(2) dip-buying on the 8 index CFDs (all-in)                    computed here
  PROMISING
    Q1 US Tech 100 brackets (noise boundary, 1-sigma stop, 3R target)    live in BestBot (alerts)
    Q2 the same with the opening-gap filter                              option: "us100_gap_filter" in config/bot.json
    Q8 IBS mean reversion on the 8 index CFDs                            computed here
    Q3-Q7 five more US Tech 100 intraday rules (iteration 28: ORB 60, ORB 1-2 min, initial balance, VWAP reclaim,
       opening gap continuation): in the backtest only, not computed live.
DATA: Yahoo daily bars (data/raw/forward/), the same source as BestBot's other paper tests. Futures-based markets use
  Yahoo's continuous front-month series, so 12-month signals there can differ slightly from Capital.com's
  roll-adjusted prices (natural gas most).
PAPER: each computed sleeve's paper return since 2026-12-07 (its own capital, Capital.com costs), from the same data.
BACKTEST: results/all_strategies_backtest.json (quant-trend-research iteration 31, 2010-07..2026-11). It includes the
  portfolios: ALL-PASS (P1-P5 at 1:1, equal capital), EVERYTHING (P1-P5, Q1, Q3-Q8 at 1:1) and BESTBOT+ (45% bitcoin
  + 15% ether/XRP at 1:1 + 40% US Tech 100 brackets with the gap filter at 5:1), next to BestBot as it runs.

  BestBot all            # targets now, paper since 2026-12-07, and the backtest
  BestBot all --offline  # with the data already saved
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FORWARD = ROOT / "data" / "raw" / "forward"
BACKTEST = ROOT / "results" / "all_strategies_backtest.json"
OUT = ROOT / "logs" / "paper" / "all_strategies.json"
START = pd.Timestamp("2026-12-07")
# Capital.com CFD: (Yahoo ticker, class, minimum size, cost a side, currency); costs from iteration 29 (2026-12-07)
MARKETS = {
    "US500": ("^GSPC", "indices", 0.01, 1.41e-4, "USD"), "US100": ("^NDX", "indices", 0.001, 1.33e-4, "USD"),
    "US2000": ("^RUT", "indices", 0.01, 1.91e-4, "USD"), "US30": ("^DJI", "indices", 0.001, 1.20e-4, "USD"),
    "J225": ("^N225", "indices", 0.1, 1.83e-4, "JPY"), "DE40": ("^GDAXI", "indices", 0.001, 1.35e-4, "EUR"),
    "UK100": ("^FTSE", "indices", 0.01, 1.47e-4, "GBP"), "EU50": ("^STOXX50E", "indices", 0.01, 2.23e-4, "EUR"),
    "US10Y": ("ZN=F", "bonds", 0.1, 4.82e-4, "USD"), "USBOND": ("ZB=F", "bonds", 0.1, 6.0e-4, "USD"),
    "GOLD": ("GC=F", "metals", 0.01, 1.69e-4, "USD"), "SILVER": ("SI=F", "metals", 1.0, 6.8e-4, "USD"),
    "PLATINUM": ("PL=F", "metals", 0.01, 24.2e-4, "USD"), "PALLADIUM": ("PA=F", "metals", 0.01, 24.8e-4, "USD"),
    "COPPER": ("HG=F", "metals", 10.0, 2.56e-4, "USD"), "WTI": ("CL=F", "energy", 1.0, 4.43e-4, "USD"),
    "BRENT": ("BZ=F", "energy", 1.0, 4.21e-4, "USD"), "NATGAS": ("NG=F", "energy", 10.0, 9.34e-4, "USD"),
    "GASOLINE": ("RB=F", "energy", 10.0, 6.14e-4, "USD"), "HEATOIL": ("HO=F", "energy", 10.0, 4.79e-4, "USD"),
    "CORN": ("ZC=F", "agriculture", None, 10e-4, "USD"), "WHEAT": ("ZW=F", "agriculture", None, 10e-4, "USD"),
    "SOYBEAN": ("ZS=F", "agriculture", None, 10e-4, "USD"), "CATTLE": ("LE=F", "agriculture", None, 10e-4, "USD"),
    "HOGS": ("HE=F", "agriculture", None, 10e-4, "USD"),
    "EURUSD": ("EURUSD=X", "forex", 100.0, 1.32e-4, "USD"), "GBPUSD": ("GBPUSD=X", "forex", 100.0, 1.46e-4, "USD"),
    "USDJPY": ("JPY=X", "forex", 100.0, 1.38e-4, "JPY"), "AUDUSD": ("AUDUSD=X", "forex", 100.0, 1.45e-4, "USD"),
    "USDCAD": ("CAD=X", "forex", 100.0, 1.70e-4, "CAD"), "USDCHF": ("CHF=X", "forex", 100.0, 1.78e-4, "CHF"),
    "NZDUSD": ("NZDUSD=X", "forex", 100.0, 2.19e-4, "USD"),
    "BTC": ("BTC-USD", "crypto", 0.0001, 6.2e-4, "USD"), "ETH": ("ETH-USD", "crypto", 0.001, 7.26e-4, "USD"),
    "LTC": ("LTC-USD", "crypto", 0.1, 21.4e-4, "USD"), "XRP": ("XRP-USD", "crypto", 1.0, 22.7e-4, "USD"),
}
INDEXES = [n for n, m in MARKETS.items() if m[1] == "indices"]
FX_USD = {"USD": 1.0, "EUR": 1.0933, "GBP": 1.3096, "JPY": 1 / 159.561, "CAD": 1 / 1.4253, "CHF": 1 / 0.8366}


# =============================================================================== data
def fetch(name: str, refresh: bool) -> pd.DataFrame:
    from qtr.data import download_yahoo
    tk = MARKETS[name][0]
    safe = tk.replace("^", "IDX_").replace("=", "_")
    path = FORWARD / f"yahoo_{safe}.csv"
    start = "2014-01-01" if MARKETS[name][1] == "crypto" else "2024-06-01"
    try:
        df = download_yahoo(tk, start=start, refresh=refresh, cache_dir=FORWARD)
    except Exception:
        if not path.exists():
            raise
        df = pd.read_csv(path, index_col=0, parse_dates=True)
    df = df.copy()
    if "raw_close" in df:                      # unadjusted prices: what the CFD quotes
        k = (df["raw_close"] / df["close"]).replace([np.inf, -np.inf], np.nan).fillna(1.0)
        for c in ("open", "high", "low"):
            df[c] = df[c] * k
        df["close"] = df["raw_close"]
    df = df[df["close"] > 0].dropna(subset=["close"])
    for c in ("open", "high", "low"):
        df[c] = df[c].where(df[c] > 0, df["close"])
    df["high"] = df[["high", "open", "close"]].max(axis=1)
    df["low"] = df[["low", "open", "close"]].min(axis=1)
    return df


def today_utc() -> pd.Timestamp:
    return pd.Timestamp(datetime.now(timezone.utc).date())


# =============================================================================== the frozen rules
def rsi(c: pd.Series, n: int = 2) -> pd.Series:
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def rsi2_signal(df: pd.DataFrame) -> pd.Series:
    """P5: long when RSI(2) < 10 and close > SMA(200); out when close > SMA(5). Decided at the close."""
    c = df["close"]
    r = rsi(c, 2).to_numpy()
    tr = (c > c.rolling(200, min_periods=200).mean()).to_numpy()
    ex = (c > c.rolling(5, min_periods=5).mean()).to_numpy()
    state, out = 0.0, np.zeros(len(c))
    for i in range(len(c)):
        if state > 0:
            state = 0.0 if ex[i] else 1.0
        else:
            state = 1.0 if (np.isfinite(r[i]) and r[i] < 10 and tr[i]) else 0.0
        out[i] = state
    return pd.Series(out, index=df.index)


def ibs_signal(df: pd.DataFrame) -> pd.Series:
    """Q8: long at the close when (close - low) / (high - low) < 0.2, out at the next close."""
    rng = (df["high"] - df["low"]).where(df["high"] > df["low"])
    return ((df["close"] - df["low"]) / rng < 0.2).astype(float).fillna(0.0)


def v1_weight(df: pd.DataFrame) -> pd.Series:
    """P3: min(1, 15% / 20-day realized volatility) per index (the sleeve holds 1/8 of each)."""
    vol = df["close"].pct_change().rolling(20, min_periods=20).std() * math.sqrt(260)
    return np.minimum(1.0, 0.15 / vol).fillna(0.0)


def share_b(df: pd.DataFrame, coin: str) -> pd.Series:
    """P1/P2: version B's share of the 9 trend rules long, decided at each close."""
    from bot import crypto_trend_paper as CT
    x = CT.instrument(df[["open", "high", "low", "close", "volume"]].fillna(0.0), coin)
    longs = []
    for num, name, fam, fn, sp in CT.trend_rules():
        longs.append(np.nan_to_num(np.asarray(fn(x), float)) > 0)
    return pd.Series(np.mean(longs, axis=0), index=df.index)


def t1_target(df: pd.DataFrame, cls: str) -> float:
    """P4: sign of the last 252 daily returns x min(10, 10% / EWMA volatility), as of the last month end."""
    r = df["close"].pct_change().dropna()
    if len(r) < 300:
        return 0.0
    me = r.groupby(r.index.to_period("M")).apply(lambda s: s.index[-1])
    last_me = me.iloc[-1] if me.iloc[-1] < r.index[-1] or len(me) < 2 else me.iloc[-2]
    hist = r[r.index <= last_me]
    ppy = 365 if cls == "crypto" else 260
    vol = math.sqrt(float((hist ** 2).ewm(com=60, min_periods=60).mean().iloc[-1]) * ppy)
    mom = float(hist.iloc[-252:].sum())
    return float(np.sign(mom) * min(10.0, 0.10 / vol)) if vol > 0 else 0.0


def sleeve_returns(df: pd.DataFrame, target: pd.Series, cost: float) -> pd.Series:
    """Daily return of a target (share of the sleeve's capital) held from the next bar, with costs on changes."""
    h = target.shift(1).fillna(0.0)
    r = df["close"].pct_change().fillna(0.0)
    return h * r - cost * (target - target.shift(1).fillna(0.0)).abs().shift(1).fillna(0.0)


# =============================================================================== the computation
def units_text(name: str, usd: float, price: float) -> str:
    _tk, cls, mn, _c, ccy = MARKETS[name]
    if usd <= 0:
        return "no position"
    if mn is None:
        return f"${usd:,.0f} (minimum size not read)"
    unit_usd = price * FX_USD.get(ccy, 1.0) if cls != "forex" else (1.0 if name.startswith("USD") else price)
    n = math.floor(usd / (mn * unit_usd) + 1e-9)
    return f"{n * mn:g} units (${n * mn * unit_usd:,.0f})" if n else f"${usd:,.0f} wanted: below the minimum size"


def compute(refresh: bool = True, account: float | None = None) -> dict:
    from bestbot_core import live
    acct = float(account if account is not None else live.settings()["account_usd"])
    today = today_utc()
    data, notes = {}, {}
    for n in MARKETS:
        try:
            df = fetch(n, refresh)
            data[n] = df[df.index < today]
        except Exception as e:
            notes[n] = f"no data ({type(e).__name__})"
    out = {"run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "account_usd": acct, "notes": notes,
           "targets": {}, "paper": {}}
    win = lambda s: s[s.index >= START]
    paper = {}
    # P2: ether and XRP version B
    p2, rets = {}, []
    for coin in ("ETH", "XRP"):
        if coin in data and len(data[coin]) > 400:
            sh = share_b(data[coin], coin)
            p2[coin] = {"share": float(sh.iloc[-1]), "price": float(data[coin]["close"].iloc[-1])}
            rets.append(win(sleeve_returns(data[coin], sh, MARKETS[coin][3])))
    out["targets"]["P2 ether + XRP trend"] = p2
    if rets:
        paper["P2 ether + XRP trend"] = pd.concat(rets, axis=1).fillna(0.0).mean(axis=1)
    # P3, P5, Q8 on the index CFDs
    v1, r5, i8 = {}, {}, {}
    rv1, rr5, ri8 = [], [], []
    on5 = {}
    for n in INDEXES:
        if n not in data or len(data[n]) < 210:
            continue
        df = data[n]
        w = v1_weight(df) / len(INDEXES)
        s5, s8 = rsi2_signal(df), ibs_signal(df)
        v1[n] = {"weight": float(w.iloc[-1]), "price": float(df["close"].iloc[-1])}
        r5[n] = {"on": bool(s5.iloc[-1]), "price": float(df["close"].iloc[-1])}
        i8[n] = {"on": bool(s8.iloc[-1]), "price": float(df["close"].iloc[-1])}
        cost = MARKETS[n][3]
        rv1.append(win(sleeve_returns(df, w, cost)))
        ri8.append(win(sleeve_returns(df, s8 / len(INDEXES), cost)))
        on5[n] = (df, s5)
    if on5:                                             # P5 all-in: equal split among the indices whose signal is on
        cal = pd.DatetimeIndex(sorted(set().union(*[d.index for d, _ in on5.values()])))
        S = pd.DataFrame({n: s.reindex(cal).ffill().fillna(0.0) for n, (d, s) in on5.items()})
        W = S.div(S.sum(axis=1).replace(0, np.nan), axis=0).fillna(0.0)
        for n, (d, s) in on5.items():
            rr5.append(win(sleeve_returns(d, W[n].reindex(d.index).fillna(0.0), MARKETS[n][3])))
    out["targets"]["P3 vol-managed index basket"] = v1
    out["targets"]["P5 RSI(2) indices"] = r5
    out["targets"]["Q8 IBS indices"] = i8
    for label, parts in (("P3 vol-managed index basket", rv1), ("P5 RSI(2) indices", rr5), ("Q8 IBS indices", ri8)):
        if parts:
            paper[label] = pd.concat(parts, axis=1).fillna(0.0).sum(axis=1)
    # P4: 12-month trend, 36 markets, equal by class then within class, scaled to 1x
    raw = {n: t1_target(df, MARKETS[n][1]) for n, df in data.items()}
    classes = {}
    for n in raw:
        classes.setdefault(MARKETS[n][1], []).append(n)
    alloc = {n: raw[n] / len(classes) / len(classes[MARKETS[n][1]]) for n in raw}
    gross = sum(abs(v) for v in alloc.values())
    t1 = {n: {"weight": (v / gross if gross > 0 else 0.0), "price": float(data[n]["close"].iloc[-1])}
          for n, v in alloc.items()}
    out["targets"]["P4 12-month trend (36 markets)"] = t1
    # paper results of each computed sleeve
    for k, r in paper.items():
        eq = (1 + r).cumprod()
        out["paper"][k] = {"days": int(len(r)), "return": float(eq.iloc[-1] - 1) if len(r) else 0.0}
    out["data_through"] = max((str(df.index[-1].date()) for df in data.values()), default=None)
    try:
        out["backtest"] = json.loads(BACKTEST.read_text())
    except (OSError, ValueError):
        out["backtest"] = None
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, default=float))
    return out


def show(out: dict) -> None:
    acct = out["account_usd"]
    bt = out.get("backtest")
    print("Every strategy that worked (paper and research; BestBot's live alerts follow config/bot.json).")
    if bt:
        print(f"\nBACKTEST {bt['window']} (Capital.com costs; in-sample: every strategy was chosen on these years)")
        print(f"  {'portfolio':58s} {'Sharpe':>6s} {'a year':>7s} {'worst':>6s}  2023-26")
        for name, p in bt["portfolios"].items():
            f, o = p["full"], p["out_of_sample"]
            print(f"  {name:58s} {f['sharpe']:6.2f} {f['cagr']:+7.1%} {f['max_dd']:6.0%}  {o['sharpe']:.2f}, "
                  f"{o['cagr']:+.1%}, worst {o['max_dd']:.0%}")
    print(f"\nTARGETS for the next session (decided at the last close; sizes for your ${acct:,.0f} account, "
          "Capital.com units rounded down):")
    t = out["targets"]
    print("  P1 bitcoin trend and Q1 US Tech 100 brackets: BestBot's live alerts ('BestBot settings').")
    for coin, v in t.get("P2 ether + XRP trend", {}).items():
        usd = acct * v["share"]
        print(f"  P2 {coin}: {v['share']:.0%} of its money -> {units_text(coin, usd, v['price'])}")
    v1 = t.get("P3 vol-managed index basket", {})
    if v1:
        print("  P3 index basket: " + ", ".join(f"{n} {v['weight'] * 8:.0%}" for n, v in v1.items()))
    on5 = [n for n, v in t.get("P5 RSI(2) indices", {}).items() if v["on"]]
    on8 = [n for n, v in t.get("Q8 IBS indices", {}).items() if v["on"]]
    print(f"  P5 RSI(2) long: {', '.join(on5) or 'none'};  Q8 IBS long: {', '.join(on8) or 'none'}")
    t1 = t.get("P4 12-month trend (36 markets)", {})
    longs = [n for n, v in t1.items() if v["weight"] > 0]
    shorts = [n for n, v in t1.items() if v["weight"] < 0]
    print(f"  P4 12-month trend: long {', '.join(longs) or 'none'}; short {', '.join(shorts) or 'none'}")
    if out["paper"]:
        print(f"\nPAPER since {START.date()} (each sleeve on its own capital): " +
              "; ".join(f"{k} {v['return']:+.2%} ({v['days']} days)" for k, v in out["paper"].items()))
    if out["notes"]:
        print("Data notes: " + "; ".join(f"{k}: {v}" for k, v in out["notes"].items()))
    print(f"Data through {out['data_through']}. At ${acct:,.0f} most index, forex and commodity positions are below "
          "Capital.com's minimum sizes; ALL_STRATEGIES.md says which account size each needs. These are paper "
          "results. This is research, not investment advice.")


def main(argv=None) -> None:
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    show(compute(refresh="--offline" not in argv))


if __name__ == "__main__":
    main()
