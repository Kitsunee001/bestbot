"""G10 currency data: daily spot (Yahoo) + central-bank policy rates (BIS) -> excess returns.

A long position in currency c funded in USD earns spot appreciation plus the interest differential:
    r_c,t = S_c,t / S_c,t-1 - 1 + (i_c - i_USD) / 252
with S in USD per unit of c, rates in decimal, taken from the previous month's end (known in advance).
Japan's rate is missing in BIS before mid-2009 and is set to 0.25% (BoJ range 0-0.5%; JPY was the
lowest-yielding currency throughout, so carry ranks are insensitive to the exact value).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .data import download_yahoo

ROOT = Path(__file__).resolve().parents[1]
FX = {"EUR": ("EURUSD=X", False), "GBP": ("GBPUSD=X", False), "JPY": ("JPY=X", True), "AUD": ("AUDUSD=X", False),
      "CAD": ("CAD=X", True), "CHF": ("CHF=X", True), "NZD": ("NZDUSD=X", False), "SEK": ("SEK=X", True),
      "NOK": ("NOK=X", True)}
BIS_CODE = {"USD": "US", "EUR": "XM", "GBP": "GB", "JPY": "JP", "AUD": "AU", "CAD": "CA", "CHF": "CH", "NZD": "NZ",
            "SEK": "SE", "NOK": "NO"}


def spot_usd(end="2026-12-01") -> pd.DataFrame:
    """USD value of one unit of each currency (Yahoo daily close)."""
    out = {}
    for c, (t, invert) in FX.items():
        s = download_yahoo(t)["close"]
        s = s[(s > 0) & (s.index < pd.Timestamp(end))]
        s = 1.0 / s if invert else s
        out[c] = despike(s)
    return pd.DataFrame(out).sort_index()


def despike(s: pd.Series, jump: float = 0.03) -> pd.Series:
    """Remove one-day bad prints: a price > `jump` away from BOTH neighbours in the same direction,
    while the neighbours differ by less than half that spike, is replaced by the neighbours' average. Persistent moves
    (e.g. CHF 2015-01-15, GBP 2016-06-24) are untouched."""
    s = s.copy()
    for _ in range(3):
        prev, nxt = s.shift(1), s.shift(-1)
        up = (s / prev - 1 > jump) & (s / nxt - 1 > jump)
        dn = (s / prev - 1 < -jump) & (s / nxt - 1 < -jump)
        spike = np.minimum((s / prev - 1).abs(), (s / nxt - 1).abs())
        ok = (nxt / prev - 1).abs() < 0.5 * spike     # neighbours agree relative to the size of the spike
        bad = (up | dn) & ok
        if not bad.any():
            break
        s[bad] = ((prev + nxt) / 2)[bad]
    return s


def policy_rates() -> pd.DataFrame:
    b = pd.read_csv(ROOT / "data/raw/bis/cbpol_monthly.csv", usecols=["REF_AREA", "TIME_PERIOD", "OBS_VALUE"])
    p = b.pivot_table(index="TIME_PERIOD", columns="REF_AREA", values="OBS_VALUE")
    p.index = pd.PeriodIndex(p.index, freq="M")
    p = p.rename(columns={v: k for k, v in BIS_CODE.items()})[list(BIS_CODE)]
    p.loc[: "2009-12", "JPY"] = p.loc[: "2009-12", "JPY"].fillna(0.25)
    return p.ffill() / 100.0


def excess_returns(end="2026-12-01"):
    spot = spot_usd(end)
    rates = policy_rates()
    # rate known for day t = value at the end of the previous month
    lagged = rates.shift(1)
    month = spot.index.to_period("M")
    diff = pd.DataFrame({c: lagged[c].reindex(month).values - lagged["USD"].reindex(month).values for c in FX},
                        index=spot.index)
    spot_ret = spot.pct_change(fill_method=None)   # spot already de-spiked (see despike)
    bad = pd.DataFrame(False, index=spot.index, columns=spot.columns)
    ex = spot_ret + diff / 252.0
    return ex, diff, spot, int(bad.sum().sum())
