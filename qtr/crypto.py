"""Perpetual-swap funding history (Binance, Bybit, Deribit public APIs) -> daily funding (UTC days).

Daily funding = sum of the funding rates paid during the UTC day (a short position RECEIVES it when > 0).
"""
from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "crypto"
H = {"User-Agent": "research-client"}
START_MS = 1567296000000          # 2019-09-01
END = pd.Timestamp("2026-12-01")


def _get(url, params, tries=5):
    for k in range(tries):
        try:
            r = requests.get(url, params=params, timeout=30, headers=H)
            r.raise_for_status()
            return r.json()
        except Exception:
            time.sleep(2 * (k + 1))
    raise RuntimeError(f"failed: {url} {params}")


def binance_funding(sym):
    rows, start = [], START_MS
    while True:
        js = _get("https://fapi.binance.com/fapi/v1/fundingRate", {"symbol": sym, "startTime": start, "limit": 1000})
        if not js:
            break
        rows += [(int(x["fundingTime"]), float(x["fundingRate"])) for x in js]
        start = js[-1]["fundingTime"] + 1
        if len(js) < 1000:
            break
        time.sleep(0.25)
    return _daily(rows)


def bybit_funding(sym):
    rows, end = [], int(END.timestamp() * 1000)
    while True:
        js = _get("https://api.bybit.com/v5/market/funding/history",
                  {"category": "linear", "symbol": sym, "endTime": end, "limit": 200})["result"]["list"]
        if not js:
            break
        rows += [(int(x["fundingRateTimestamp"]), float(x["fundingRate"])) for x in js]
        end = int(js[-1]["fundingRateTimestamp"]) - 1
        if end < START_MS or len(js) < 200:
            break
        time.sleep(0.25)
    return _daily(rows)


def deribit_funding(instrument):
    rows = []
    t = pd.Timestamp("2019-09-01")
    while t < END:
        t2 = min(t + pd.Timedelta(days=30), END)
        js = _get("https://www.deribit.com/api/v2/public/get_funding_rate_history",
                  {"instrument_name": instrument, "start_timestamp": int(t.timestamp() * 1000),
                   "end_timestamp": int(t2.timestamp() * 1000)})["result"]
        rows += [(int(x["timestamp"]), float(x["interest_1h"])) for x in js]
        t = t2
        time.sleep(0.25)
    return _daily(rows)


def _daily(rows):
    s = pd.Series({pd.Timestamp(ms, unit="ms"): v for ms, v in rows}).sort_index()
    s = s[~s.index.duplicated()]
    return s.groupby(s.index.normalize()).sum().loc[:END - pd.Timedelta(days=1)]


def load_all(refresh=False) -> pd.DataFrame:
    RAW.mkdir(parents=True, exist_ok=True)
    f = RAW / "funding_daily.csv"
    if f.exists() and not refresh:
        return pd.read_csv(f, index_col=0, parse_dates=True)
    df = pd.DataFrame({
        "binance_BTC": binance_funding("BTCUSDT"), "binance_ETH": binance_funding("ETHUSDT"),
        "bybit_BTC": bybit_funding("BTCUSDT"), "bybit_ETH": bybit_funding("ETHUSDT"),
        "deribit_BTC": deribit_funding("BTC-PERPETUAL"), "deribit_ETH": deribit_funding("ETH-PERPETUAL"),
    })
    df.to_csv(f)
    return df
