"""Backup daily crypto prices from Coinbase (2026-12-09; every live price came from Yahoo, so a Yahoo outage would
silence the crypto alerts).

When the Yahoo download fails or stops before yesterday, the missing complete UTC days are filled from Coinbase
Exchange's public candles (api.exchange.coinbase.com: no key, no account, reachable from GitHub's US runners).
  - Open, high, low and close come from Coinbase. Its closes match Yahoo's within about 0.1% (both use UTC days).
  - Volume: Coinbase reports its own exchange only (about 30 times less than Yahoo's all-exchange figure, in coins
    rather than dollars). The trend rules include a volume breakout, so the backup volume is converted to dollars and
    scaled by the median Yahoo/Coinbase ratio of the days both sources cover.
The backup is used only by the live alerts and the alt-coin prices, never by the frozen paper trackers' files.

  python -m bestbot_core.backup_prices --check     # compare the last days of both sources (needs the network)
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
API = "https://api.exchange.coinbase.com/products/{product}/candles"
PRODUCTS = {"BTC-USD": "BTC-USD", "ETH-USD": "ETH-USD", "XRP-USD": "XRP-USD"}
OVERLAP_DAYS = 60                       # days fetched before the first missing one, to scale the volume


def coinbase_daily(product: str, start: pd.Timestamp, end: pd.Timestamp, get=None) -> pd.DataFrame:
    """Daily bars [start, end) in UTC days: open, high, low, close, base-currency volume. At most 300 per request."""
    import requests
    get = get or (lambda url, params: requests.get(url, params=params, timeout=20,
                                                  headers={"User-Agent": "bestbot-backup-prices"}))
    rows, s = [], pd.Timestamp(start).normalize()
    end = pd.Timestamp(end).normalize()
    while s < end:
        e = min(s + pd.Timedelta(days=299), end)
        r = get(API.format(product=product), {"granularity": 86400, "start": f"{s:%Y-%m-%dT00:00:00Z}",
                                              "end": f"{e:%Y-%m-%dT00:00:00Z}"})
        r.raise_for_status()
        rows += r.json()
        s = e
    if not rows:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    df = pd.DataFrame(rows, columns=["t", "low", "high", "open", "close", "volume"]).drop_duplicates("t")
    df.index = pd.to_datetime(df.pop("t"), unit="s").dt.normalize().rename("date")
    df = df.sort_index()[["open", "high", "low", "close", "volume"]].astype(float)
    return df[(df.index >= pd.Timestamp(start).normalize()) & (df.index < end)]


def extend(df: pd.DataFrame | None, symbol: str, today: pd.Timestamp | None = None, get=None
           ) -> tuple[pd.DataFrame | None, str]:
    """df (Yahoo daily bars) with the complete UTC days it lacks up to yesterday added from Coinbase."""
    today = (today if today is not None else pd.Timestamp.now(tz="UTC").tz_localize(None)).normalize()
    if df is None or df.empty or symbol not in PRODUCTS:
        return df, "no backup"
    complete = df[df.index < today]
    last = complete.index.max()
    if last >= today - pd.Timedelta(days=1):
        return df, "up to date"
    cb = coinbase_daily(PRODUCTS[symbol], last - pd.Timedelta(days=OVERLAP_DAYS), today, get)
    both = complete.index.intersection(cb.index)
    usd = cb["volume"] * cb["close"]
    ratio = (complete.loc[both, "volume"] / usd.loc[both]).replace([np.inf, -np.inf], np.nan).dropna()
    ratio = ratio[ratio > 0]
    scale = float(ratio.median()) if len(ratio) >= 10 else float("nan")
    new = cb[cb.index > last].copy()
    if new.empty:
        return df, "backup had no newer day"
    new["volume"] = usd.loc[new.index] * scale if np.isfinite(scale) else np.nan
    new["raw_close"] = new["close"]
    if not np.isfinite(scale):                         # not enough overlap: carry the last volume (rule #10 stays neutral)
        new["volume"] = float(complete["volume"].iloc[-1])
    out = pd.concat([complete, new[[c for c in complete.columns if c in new.columns]]]).sort_index()
    return out, (f"{len(new)} day(s) from Coinbase (backup; volume scaled x{scale:,.1f} on {len(ratio)} shared days)"
                 if np.isfinite(scale) else f"{len(new)} day(s) from Coinbase (backup; volume carried)")


def with_backup(fetch):
    """Wrap a (symbol, refresh) -> (df, note) price fetcher: on refresh, fill missing days from Coinbase."""
    def fetched(symbol: str, refresh: bool = True):
        df, note = fetch(symbol, refresh)
        if not refresh:
            return df, note
        try:
            df2, n2 = extend(df, symbol)
        except Exception as e:                         # the backup failing too: keep what Yahoo gave
            return df, f"{note}; Coinbase backup failed ({type(e).__name__})"
        return df2, note if n2 in ("up to date", "no backup") else f"{note}; {n2}"
    fetched.__wrapped__ = fetch
    return fetched


def check() -> None:
    from qtr.data import download_yahoo
    for sym in PRODUCTS:
        y = download_yahoo(sym, start="2026-10-01", refresh=True, cache_dir=ROOT / "data" / "raw" / "forward")
        today = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
        cb = coinbase_daily(PRODUCTS[sym], today - pd.Timedelta(days=8), today)
        both = y.index.intersection(cb.index)[-7:]
        diff = (cb.loc[both, "close"] / y.loc[both, "close"] - 1) * 1e4
        print(f"{sym}: {len(both)} shared days, close difference Coinbase vs Yahoo: "
              f"median {diff.median():+.1f} bp, largest {diff.abs().max():.1f} bp")


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
