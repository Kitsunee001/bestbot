# Iteration 39: data sources

*Checked 2026-12-18 from the cloud container. "Refused" means the container's network policy blocked the host; it
says nothing about whether the source has the data.* Every file is downloaded by `scripts/00_fetch_data.py` into
`data/` (git-ignored; re-download to reproduce) and listed with its URL, row count and dates in `data/manifest.json`.

## Used
| Data | Source | Coverage | Timestamps | Licence / terms | Used by |
|---|---|---|---|---|---|
| Daily bars: QQQ, SPY, ^NDX, ^GSPC, NQ=F, ES=F, ^VIX | Yahoo Finance chart API v8 | QQQ 1999-03, SPY 1993-01 .. 2026-12-18 | exchange-local trading date (New York); open = 09:30 official open, close = 16:00 | Yahoo's terms: personal, non-commercial research | 2, 3, 5, 7 |
| Daily bars: ^GDAXI, ^STOXX50E, ^FTSE, ^N225 | Yahoo | DAX 1987, Nikkei 1970 .. 2026-12 | local trading date (Berlin, Zurich, London, Tokyo); DST handled by the exchange's own calendar | as above | 3 |
| Yields ^IRX, ^FVX, ^TNX, ^TYX; bond ETFs SHY, IEF, TLT; futures ZT=F, ZN=F, ZB=F | Yahoo | yields 1970, ETFs 2002-07-30, futures 2000 | trading date (Chicago / New York) | as above | 5 |
| ETFs RSP, QQQE, SMH, SOXX | Yahoo | RSP 2003-05, QQQE 2012-03, SMH 2000-06 | New York trading date | as above | 7 |
| BTC-USD daily | Yahoo (BestBot's own research snapshot `data/raw/yahoo_BTC-USD.csv` to 2026-11-30, read through `bestbot_core.engines.btc_inputs`) | 2014-09 .. 2026-11-30 | UTC day | as above | 1, 6, 8 benchmark (version B) |
| BTCUSDT spot klines 1m, 1h, 1d | Binance public data, data.binance.vision | 2017-08-17 .. 2026-11-30 | open time, UTC (milliseconds; microseconds from 2025, converted) | Binance public data, free | 1, 6, 8 |
| BTCUSDT USD-M perpetual 1d klines | data.binance.vision | 2020-01-01 .. 2026-11-30 (2019 files absent) | UTC | as above | 6 (basis) |
| BTCUSDT funding rate | data.binance.vision | 2020-01-01 .. 2026-11-30, every 8 hours (00, 08, 16 UTC) | settlement time, UTC | as above | 6 |
| BTCUSDT open interest and long/short ratios ("metrics") | data.binance.vision | 2020-09-01 .. 2026-12-16, 5-minute snapshots | snapshot time, UTC | as above | 6 |

**Underlying, not CFD.** Every index result is QQQ or SPY (ETFs), standing in for Capital.com's US Tech 100 and US 500
CFDs with the cost model of `RESEARCH_PLAN.md` section 3. Bitcoin results use Binance's price path with Capital.com's
spread. None of it is a Capital.com price or fill.

## Wanted but not reachable from the cloud
| Data | Needed for | Status |
|---|---|---|
| Capital.com historical bid/ask and BestBot's own fills (`logs/capital/orders.jsonl`, the phone's `orders.jsonl`) | Module 1 slippage by session, size, volatility | On Islam's PC and phone only. `scripts/m1_order_log_report.py` reads them |
| Licensed US Tech 100 minute data (HistData NSXUSD, used by the project) | Module 1 US Tech 100 delays; module 2 first 5/15/30 minutes; module 3 European-hours CFD moves | On the PC only |
| Point-in-time consensus forecasts (CPI, payrolls, PCE, ISM, retail sales) | Module 4 | Paid (Bloomberg, Refinitiv, Trading Economics). No free point-in-time source is known; calendar sites are refused by the network and their terms forbid scraping |
| ALFRED / FRED first-release values and release dates; BLS and BEA release schedules | Module 4 | fred.stlouisfed.org, api.stlouisfed.org and bls.gov refused by the network |
| Fed decision times | Module 4 | federalreserve.gov refused (BestBot's `bestbot_core/events.py` only holds 2027 dates) |
| Treasury par yields (2-year) | Module 5 | home.treasury.gov refused; ZT=F (2-year note future) and SHY stand in for the short end; this is stated wherever used |
| Exchange APIs (Binance fapi, Bybit, Deribit) and liquidation history | Module 6 | refused; Binance's public archive has no BTCUSDT liquidation history for the period |
| Historical index constituents (Nasdaq-100, S&P 500 membership with delisted names) and their daily bars | Module 7 advance/decline, % above VWAP, new highs/lows, up/down volume | no free point-in-time source; ETFs used instead (RSP, QQQE, SMH), which carry no survivorship bias because they are traded funds |
| CFTC Commitments of Traders | not required | refused |

## What would unlock the most
1. **BestBot's own order logs** (PC and phone): free, already being written, the only honest source for module 1.
2. **The PC's US Tech 100 minute data**: unlocks the intraday half of modules 1, 2 and 3.
3. **A point-in-time economic calendar with consensus** (paid): the only way to do module 4 properly.
4. **fred.stlouisfed.org / api.stlouisfed.org allowed** in the cloud environment: real 2-year yields and first-release
   macro values (not consensus).
