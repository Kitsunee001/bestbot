"""Stage 3: download every dataset iteration 39 uses (idempotent; cached under data/). Run from the repo root:
    python research/iteration_39/scripts/00_fetch_data.py
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import data as D  # noqa: E402

YAHOO = ["QQQ", "SPY", "^NDX", "^GSPC", "NQ=F", "ES=F", "^VIX", "^GDAXI", "^STOXX50E", "^FTSE", "^N225",
         "^IRX", "^FVX", "^TNX", "^TYX", "SHY", "IEF", "TLT", "ZN=F", "ZT=F", "ZB=F", "RSP", "QQQE", "SMH", "SOXX",
         "BTC-USD"]
END = "2026-11"

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for s in YAHOO:
        df = D.yahoo_daily(s)
        print(f"yahoo {s:10s} {len(df):6d} rows {df.index[0].date()} .. {df.index[-1].date()}", flush=True)
    for iv in ("1h", "1d"):
        k = D.binance_klines("spot", "BTCUSDT", iv, "2017-08", END)
        print("spot", iv, len(k), k.index[0], k.index[-1], flush=True)
    k = D.binance_klines("futures/um", "BTCUSDT", "1d", "2019-09", END)
    print("perp 1d", len(k), k.index[0], k.index[-1], flush=True)
    f = D.binance_funding("BTCUSDT", "2019-09", END)
    print("funding", len(f), f.index[0], f.index[-1], flush=True)
    m = D.binance_metrics("BTCUSDT", "2020-09-01", "2026-12-16")
    print("metrics", len(m), m.index[0], m.index[-1], flush=True)
    if "--minute" in sys.argv:
        k = D.binance_klines("spot", "BTCUSDT", "1m", "2017-08", END)
        print("spot 1m", len(k), k.index[0], k.index[-1], flush=True)
