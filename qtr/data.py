"""Market data acquisition, caching and calendar alignment.

Design rules
------------
* Prices are total-return adjusted (dividends + splits) OHLC from Yahoo Finance
  (``auto_adjust=True``). Back-adjustment multiplies a whole history segment by a
  constant, so percentage returns and price/moving-average ratios are unchanged:
  no look-ahead is introduced for return-based signals.
* Every ticker is aligned to one reference trading calendar (SPY = NYSE days).
  Values before a ticker's inception stay NaN, so assets enter the universe
  point-in-time, only once they actually traded.
* Gaps *after* inception are forward-filled (flat bar, zero volume) and flagged;
  the engine refuses to open new positions on a flagged bar.
* Raw downloads are cached as CSV so every result can be reproduced offline.
"""
from __future__ import annotations

import io
import logging
import time
import zipfile
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"

# Research snapshot end (exclusive). Fixed so results are reproducible; the last
# bar used is 2026-11-30 (the last complete month before the study date).
RESEARCH_END = "2026-12-01"


@dataclass
class MarketData:
    """Calendar-aligned OHLCV panel (each field: DataFrame dates x tickers)."""

    open: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    close: pd.DataFrame
    volume: pd.DataFrame
    rf_daily: pd.Series  # simple risk-free return earned by cash on day t
    filled: pd.DataFrame = field(default=None)  # True where the bar was forward-filled
    periods_per_year: int = 252

    def __post_init__(self):
        if self.filled is None:
            self.filled = pd.DataFrame(False, index=self.close.index, columns=self.close.columns)

    @property
    def tickers(self) -> list[str]:
        return list(self.close.columns)

    @property
    def index(self) -> pd.DatetimeIndex:
        return self.close.index

    def slice(self, start=None, end=None) -> "MarketData":
        sl = slice(start, end)
        return replace(
            self,
            open=self.open.loc[sl], high=self.high.loc[sl], low=self.low.loc[sl],
            close=self.close.loc[sl], volume=self.volume.loc[sl],
            rf_daily=self.rf_daily.loc[sl], filled=self.filled.loc[sl],
        )

    def subset(self, tickers) -> "MarketData":
        t = list(tickers)
        return replace(
            self,
            open=self.open[t], high=self.high[t], low=self.low[t], close=self.close[t],
            volume=self.volume[t], filled=self.filled[t],
        )


# --------------------------------------------------------------------------- yahoo
def _cache_path(ticker: str, cache_dir: Path | None = None) -> Path:
    safe = ticker.replace("^", "IDX_").replace("=", "_").replace("/", "_")
    return Path(cache_dir or RAW_DIR) / f"yahoo_{safe}.csv"


def download_yahoo(ticker: str, start: str = "1920-01-01", end: str | None = None,
                   refresh: bool = False, retries: int = 4, cache_dir: Path | None = None) -> pd.DataFrame:
    """Daily adjusted OHLCV for one ticker, cached to ``data/raw``.

    Returns columns: open, high, low, close (adjusted), volume, raw_close.
    """
    path = _cache_path(ticker, cache_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not refresh:
        df = pd.read_csv(path, index_col=0, parse_dates=True)
    else:
        import yfinance as yf  # imported lazily: not needed for cached runs

        last_err = None
        df = None
        for attempt in range(retries):
            try:
                adj = yf.download(ticker, start=start, end=end, auto_adjust=True,
                                  actions=False, progress=False, multi_level_index=False)
                raw = yf.download(ticker, start=start, end=end, auto_adjust=False,
                                  actions=False, progress=False, multi_level_index=False)
                if adj is None or adj.empty:
                    raise RuntimeError(f"empty download for {ticker}")
                df = pd.DataFrame({
                    "open": adj["Open"], "high": adj["High"], "low": adj["Low"],
                    "close": adj["Close"], "volume": adj["Volume"],
                    "raw_close": raw["Close"].reindex(adj.index),
                })
                df.index = pd.DatetimeIndex(df.index).tz_localize(None).normalize()
                df.index.name = "date"
                break
            except Exception as exc:  # network / rate limit: back off and retry
                last_err = exc
                wait = 2 ** attempt
                log.warning("download %s failed (%s), retry in %ss", ticker, exc, wait)
                time.sleep(wait)
        if df is None:
            raise RuntimeError(f"could not download {ticker}: {last_err}")
        df.to_csv(path)
    if end is not None:
        df = df.loc[df.index < pd.Timestamp(end)]
    return df


def load_rf_daily(index: pd.DatetimeIndex, end: str | None = RESEARCH_END,
                  refresh: bool = False, cache_dir: Path | None = None) -> pd.Series:
    """Daily cash return from the 13-week T-bill yield (^IRX, % p.a.).

    The yield observed at close t-1 is applied to day t (known in advance).
    """
    irx = download_yahoo("^IRX", start="1960-01-01", end=end, refresh=refresh, cache_dir=cache_dir)["close"]
    irx = irx.where(irx > -5).reindex(index.union(irx.index)).ffill().reindex(index)
    rf = (irx.shift(1) / 100.0 / 252.0).fillna(0.0).clip(lower=0.0)
    rf.name = "rf_daily"
    return rf


def load_market_data(tickers: list[str], start: str | None = None, end: str = RESEARCH_END,
                     calendar_ticker: str = "SPY", refresh: bool = False,
                     with_rf: bool = True, periods_per_year: int = 252,
                     cache_dir: Path | None = None) -> MarketData:
    """Download (or read cache) and align a universe onto one trading calendar."""
    frames = {t: download_yahoo(t, end=end, refresh=refresh, cache_dir=cache_dir) for t in tickers}
    if calendar_ticker in frames:
        cal = frames[calendar_ticker].index
    else:
        cal = download_yahoo(calendar_ticker, end=end, refresh=refresh, cache_dir=cache_dir).index
    if start is not None:
        cal = cal[cal >= pd.Timestamp(start)]

    out = {}
    filled = pd.DataFrame(False, index=cal, columns=tickers)
    for f in ("open", "high", "low", "close", "volume"):
        out[f] = pd.DataFrame(index=cal, columns=tickers, dtype=float)
    for t, df in frames.items():
        df = df[~df.index.duplicated(keep="last")].sort_index()
        aligned = df.reindex(cal)
        first = df["close"].first_valid_index()
        live = cal >= first if first is not None else np.zeros(len(cal), bool)
        missing = aligned["close"].isna() & live
        close = aligned["close"].where(live).ffill().where(live)
        for f in ("open", "high", "low"):
            out[f][t] = aligned[f].where(~missing, close).where(live)
        out["close"][t] = close
        out["volume"][t] = aligned["volume"].where(~missing, 0.0).where(live)
        filled[t] = missing
    rf = (load_rf_daily(cal, end=end, refresh=refresh, cache_dir=cache_dir) if with_rf
          else pd.Series(0.0, index=cal))
    return MarketData(open=out["open"], high=out["high"], low=out["low"], close=out["close"],
                      volume=out["volume"], rf_daily=rf, filled=filled,
                      periods_per_year=periods_per_year)


# --------------------------------------------------------------------------- Ken French
FF_DAILY_URL = ("https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
                "F-F_Research_Data_Factors_daily_CSV.zip")


def load_french_market_daily(refresh: bool = False) -> pd.DataFrame:
    """US total market daily returns since 1926 (Kenneth R. French data library).

    Returns DataFrame with columns ``mkt`` (total return incl. dividends) and ``rf``.
    """
    import requests

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / "french_ff3_daily.csv"
    if not path.exists() or refresh:
        r = requests.get(FF_DAILY_URL, timeout=60, headers={"User-Agent": "research-client"})
        r.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            name = [n for n in z.namelist() if n.lower().endswith(".csv")][0]
            text = z.read(name).decode("latin-1")
        rows = []
        for line in text.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 5 and parts[0].isdigit() and len(parts[0]) == 8:
                rows.append(parts[:5])
        df = pd.DataFrame(rows, columns=["date", "mkt_rf", "smb", "hml", "rf"])
        df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
        df = df.set_index("date").astype(float) / 100.0
        df.to_csv(path)
    df = pd.read_csv(path, index_col=0, parse_dates=True)
    return pd.DataFrame({"mkt": df["mkt_rf"] + df["rf"], "rf": df["rf"]})


def market_data_from_returns(returns: pd.DataFrame, rf: pd.Series,
                             periods_per_year: int = 252) -> MarketData:
    """Build a close-only MarketData from a return series (open=high=low=close)."""
    close = (1.0 + returns.fillna(0.0)).cumprod() * 100.0
    close = close.where(returns.notna().cummax())
    vol = pd.DataFrame(1e9, index=close.index, columns=close.columns)
    return MarketData(open=close.copy(), high=close.copy(), low=close.copy(), close=close,
                      volume=vol, rf_daily=rf.reindex(close.index).fillna(0.0),
                      periods_per_year=periods_per_year)


FF_IND10_URL = ("https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
                "10_Industry_Portfolios_daily_CSV.zip")


def load_french_industries_daily(refresh: bool = False) -> pd.DataFrame:
    """Value-weighted daily returns of the 10 Fama-French US industry portfolios (1926-)."""
    import requests

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / "french_10ind_daily_vw.csv"
    if not path.exists() or refresh:
        r = requests.get(FF_IND10_URL, timeout=60, headers={"User-Agent": "research-client"})
        r.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            name = [n for n in z.namelist() if n.lower().endswith(".csv")][0]
            text = z.read(name).decode("latin-1")
        header, rows = None, []
        for line in text.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if header is None and len(parts) == 11 and parts[0] == "" and parts[1]:
                header = parts[1:]
                continue
            if header is not None:
                if len(parts) == 11 and parts[0].isdigit() and len(parts[0]) == 8:
                    rows.append(parts)
                elif rows and not parts[0].isdigit():
                    break  # end of the first (value-weighted) block
        df = pd.DataFrame(rows, columns=["date"] + header)
        df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
        df = df.set_index("date").astype(float)
        df = df.where(df > -99.0) / 100.0
        df.to_csv(path)
    return pd.read_csv(path, index_col=0, parse_dates=True)
