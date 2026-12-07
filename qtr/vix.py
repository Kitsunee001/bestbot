"""VIX futures data (CBOE, free) and a constant-maturity 30-day futures series.

Sources
  current:  https://cdn.cboe.com/data/us/futures/market_statistics/historical_data/VX/VX_<expiry>.csv
  archive:  https://cdn.cboe.com/resources/futures/archive/volume-and-price/CFE_<M><YY>_VX.csv
Quotes before 2007-03-26 (trade date) were 10x the VIX level; they are rescaled.

Constant maturity (method of the S&P 500 VIX Short-Term Futures index, approximated with calendar
days): on day t, A = first monthly contract expiring after t, B = the next; weight on A =
(dB - 30) / (dB - dA), clipped to [0, 1]. The daily excess return of a long position uses the weights
and contracts fixed at t-1 and the settlement prices at t (an expiring contract settles at its
final settlement value). Collateral interest is not included (excess return).
"""
from __future__ import annotations

import io
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "cboe_vx"
CODES = "FGHJKMNQUVXZ"


def expiry_rule(year: int, month: int) -> pd.Timestamp:
    """Wednesday 30 days before the third Friday of the following month (holiday shifts ignored)."""
    y, m = (year + 1, 1) if month == 12 else (year, month + 1)
    first = pd.Timestamp(year=y, month=m, day=1)
    third_friday = first + pd.Timedelta(days=(4 - first.weekday()) % 7 + 14)
    return third_friday - pd.Timedelta(days=30)


def download_all(start=(2004, 5), end=(2027, 8)) -> list[Path]:
    RAW.mkdir(parents=True, exist_ok=True)
    S = requests.Session()
    S.headers.update({"User-Agent": "Mozilla/5.0 (research-client)"})
    out = []
    y, m = start
    while (y, m) <= end:
        dest = RAW / f"VX_{y}{m:02d}.csv"
        if not dest.exists():
            exp = expiry_rule(y, m)
            cands = [f"https://cdn.cboe.com/data/us/futures/market_statistics/historical_data/VX/VX_{(exp - pd.Timedelta(days=k)).date()}.csv"
                     for k in (0, 1, -1, 2)]
            cands.append(f"https://cdn.cboe.com/resources/futures/archive/volume-and-price/CFE_{CODES[m - 1]}{y % 100:02d}_VX.csv")
            for u in cands:
                try:
                    r = S.get(u, timeout=30)
                except Exception:
                    time.sleep(3)
                    continue
                if r.status_code == 200 and r.text.startswith("Trade Date"):
                    dest.write_text(r.text)
                    break
                time.sleep(0.3)
        if dest.exists():
            out.append(dest)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def load_contracts() -> pd.DataFrame:
    """Long table: date, contract (YYYYMM), settle, expiry."""
    rows = []
    for f in sorted(RAW.glob("VX_*.csv")):
        ym = f.stem.split("_")[1]
        recs = []
        for line in f.read_text().splitlines()[1:]:          # some archive lines carry an extra field
            parts = line.split(",")
            if len(parts) >= 7 and parts[0]:
                try:
                    recs.append((parts[0].strip(), float(parts[6])))
                except ValueError:
                    pass
        df = pd.DataFrame(recs, columns=["date", "settle"])
        df["date"] = pd.to_datetime(df["date"], format="mixed")
        df = df[df["settle"] > 0]
        if df.empty:
            continue
        y, m = int(ym[:4]), int(ym[4:])
        # quotes were 10x the VIX level until the contract redesign on 2007-03-26 (by trade date)
        df.loc[df["date"] < pd.Timestamp("2007-03-26"), "settle"] /= 10.0
        last = df["date"].max()
        rule = expiry_rule(y, m)
        df["expiry"] = last if last <= rule + pd.Timedelta(days=3) and last >= rule - pd.Timedelta(days=3) else rule
        df["contract"] = ym
        rows.append(df)
    return pd.concat(rows).sort_values(["date", "expiry"]).reset_index(drop=True)


def constant_maturity(tab: pd.DataFrame, days: int = 30) -> pd.DataFrame:
    """Daily constant-maturity futures level and the excess return of a long position."""
    px = tab.pivot_table(index="date", columns="contract", values="settle")
    exp = tab.groupby("contract")["expiry"].first()
    dates = px.index
    level, ret, wA_s = [], [], []
    prev = None
    for t in dates:
        live = exp[(exp > t)].sort_values()
        live = live[[c for c in live.index if c in px.columns and pd.notna(px.at[t, c])]]
        if len(live) < 2:
            level.append(np.nan); ret.append(np.nan); wA_s.append(np.nan); prev = None
            continue
        A, B = live.index[0], live.index[1]
        dA, dB = (live.iloc[0] - t).days, (live.iloc[1] - t).days
        wA = float(np.clip((dB - days) / (dB - dA), 0, 1))
        level.append(wA * px.at[t, A] + (1 - wA) * px.at[t, B])
        wA_s.append(wA)
        if prev is not None:
            pA, pB, w = prev
            fa0, fb0 = px.at[prev_t, pA], px.at[prev_t, pB]
            fa1 = px.at[t, pA] if pd.notna(px.at[t, pA]) else np.nan
            fb1 = px.at[t, pB]
            ret.append((w * (fa1 - fa0) + (1 - w) * (fb1 - fb0)) / (w * fa0 + (1 - w) * fb0))
        else:
            ret.append(np.nan)
        prev, prev_t = (A, B, wA), t
    return pd.DataFrame({"cm_level": level, "long_cm_return": ret, "w_front": wA_s}, index=dates)
