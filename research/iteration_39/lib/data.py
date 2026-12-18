"""Data acquisition for iteration 39. Every loader caches raw files under research/iteration_39/data/ (git-ignored)
and records where they came from in data/manifest.json.

Sources (see DATA_SOURCES.md):
  - Yahoo Finance chart API v8 (query1.finance.yahoo.com), daily bars. Dates are exchange-local trading days.
  - Binance public data (data.binance.vision): spot klines, USD-M futures funding, metrics, premium index. UTC.
"""
from __future__ import annotations

import io
import json
import logging
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
UA = {"User-Agent": "research-client"}
log = logging.getLogger("iter39.data")


def _manifest(key: str, info: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    p = DATA / "manifest.json"
    m = json.loads(p.read_text()) if p.exists() else {}
    m[key] = {**info, "fetched_utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds")}
    p.write_text(json.dumps(m, indent=1, sort_keys=True))


def _get(url: str, tries: int = 5, pause: float = 2.0) -> requests.Response | None:
    for k in range(tries):
        r = requests.get(url, headers=UA, timeout=60)
        if r.status_code == 200:
            return r
        if r.status_code == 404:
            return None
        log.warning("%s -> %s, retry %d", url, r.status_code, k + 1)
        time.sleep(pause * (k + 1) * 3)
    raise RuntimeError(f"failed: {url}")


def yahoo_daily(symbol: str, refresh: bool = False) -> pd.DataFrame:
    """Daily OHLCV (unadjusted open/high/low/close plus adjclose) indexed by exchange-local trading date."""
    path = DATA / "yahoo" / f"{symbol.replace('^', 'IDX_').replace('=', '_')}.csv"
    if path.exists() and not refresh:
        return pd.read_csv(path, index_col=0, parse_dates=True)
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?period1=0&period2=1900000000"
           f"&interval=1d&events=div%2Csplit")
    j = _get(url).json()["chart"]["result"][0]
    tz = j["meta"]["exchangeTimezoneName"]
    q = j["indicators"]["quote"][0]
    adj = j["indicators"].get("adjclose", [{}])[0].get("adjclose", q["close"])
    idx = pd.to_datetime(j["timestamp"], unit="s", utc=True).tz_convert(tz).tz_localize(None).normalize()
    df = pd.DataFrame({"open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"],
                       "adjclose": adj, "volume": q["volume"]}, index=idx, dtype=float)
    df.index.name = "date"
    df = df[~df.index.duplicated(keep="last")].dropna(subset=["close"])
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path)
    _manifest(f"yahoo:{symbol}", {"url": url, "tz": tz, "rows": len(df), "first": str(df.index[0].date()),
                                 "last": str(df.index[-1].date())})
    time.sleep(1.5)
    return df


def _vision_zip(url: str) -> pd.DataFrame | None:
    r = _get(url)
    if r is None:
        return None
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        raw = z.read(z.namelist()[0])
    first = raw.split(b"\n", 1)[0]
    header = 0 if any(c.isalpha() for c in first.decode()[:20]) else None
    return pd.read_csv(io.BytesIO(raw), header=header)


def _months(start: str, end: str) -> list[str]:
    return [p.strftime("%Y-%m") for p in pd.period_range(start, end, freq="M")]


KLINE_COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "trades",
              "taker_base", "taker_quote", "ignore"]


def _ms(x: pd.Series) -> pd.DatetimeIndex:
    x = x.astype("int64")
    x = np.where(x > 1e15, x // 1000, x)             # Binance moved spot files to microseconds in 2025
    return pd.to_datetime(x, unit="ms", utc=True)


def binance_klines(market: str, symbol: str, interval: str, start: str, end: str, refresh: bool = False) -> pd.DataFrame:
    """market: 'spot' or 'futures/um'. Monthly kline files, open time in UTC."""
    tag = market.replace("/", "_")
    path = DATA / "binance" / f"{tag}_{symbol}_{interval}.pkl"
    if path.exists() and not refresh:
        return pd.read_pickle(path)
    parts = []
    for m in _months(start, end):
        url = f"https://data.binance.vision/data/{market}/monthly/klines/{symbol}/{interval}/{symbol}-{interval}-{m}.zip"
        d = _vision_zip(url)
        if d is None:
            log.warning("missing %s", url)
            continue
        d.columns = KLINE_COLS
        parts.append(d)
    df = pd.concat(parts, ignore_index=True)
    df.index = _ms(df["open_time"])
    df = df[["open", "high", "low", "close", "volume", "quote_volume", "trades", "taker_quote"]].astype(float)
    df = df[~df.index.duplicated()].sort_index()
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_pickle(path)
    _manifest(f"binance:{tag}:{symbol}:{interval}", {"source": "data.binance.vision monthly klines", "rows": len(df),
                                                       "first": str(df.index[0]), "last": str(df.index[-1])})
    return df


def binance_funding(symbol: str, start: str, end: str, refresh: bool = False) -> pd.DataFrame:
    path = DATA / "binance" / f"funding_{symbol}.pkl"
    if path.exists() and not refresh:
        return pd.read_pickle(path)
    parts = []
    for m in _months(start, end):
        d = _vision_zip(f"https://data.binance.vision/data/futures/um/monthly/fundingRate/{symbol}/"
                        f"{symbol}-fundingRate-{m}.zip")
        if d is not None:
            parts.append(d)
    df = pd.concat(parts, ignore_index=True)
    df.index = _ms(df["calc_time"])
    df = df[["last_funding_rate"]].astype(float).rename(columns={"last_funding_rate": "funding"})
    df = df[~df.index.duplicated()].sort_index()
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_pickle(path)
    _manifest(f"binance:funding:{symbol}", {"source": "data.binance.vision futures/um monthly fundingRate",
                                             "rows": len(df), "first": str(df.index[0]), "last": str(df.index[-1])})
    return df


def binance_metrics(symbol: str, start: str, end: str, refresh: bool = False, workers: int = 8) -> pd.DataFrame:
    """5-minute open interest and long/short ratios (USD-M futures), one file per UTC day."""
    from concurrent.futures import ThreadPoolExecutor
    path = DATA / "binance" / f"metrics_{symbol}.pkl"
    if path.exists() and not refresh:
        return pd.read_pickle(path)
    days = [d.strftime("%Y-%m-%d") for d in pd.date_range(start, end, freq="D")]
    urls = [f"https://data.binance.vision/data/futures/um/daily/metrics/{symbol}/{symbol}-metrics-{d}.zip"
            for d in days]
    with ThreadPoolExecutor(workers) as ex:
        parts = list(ex.map(_vision_zip, urls))
    missing = [d for d, p in zip(days, parts) if p is None]
    df = pd.concat([p for p in parts if p is not None], ignore_index=True)
    df.index = pd.to_datetime(df["create_time"], utc=True)
    df = df.drop(columns=["create_time", "symbol"]).apply(pd.to_numeric, errors="coerce")
    df = df[~df.index.duplicated()].sort_index()
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_pickle(path)
    _manifest(f"binance:metrics:{symbol}", {"source": "data.binance.vision futures/um daily metrics", "rows": len(df),
                                             "first": str(df.index[0]), "last": str(df.index[-1]),
                                             "missing_days": missing})
    return df
