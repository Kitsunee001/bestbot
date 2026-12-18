# Iteration 39: data quality

*From `scripts/01_data_quality.py` (full output in `results/data_quality.json`).*

## Findings that changed how the data is used
- **Yahoo's index opens are unreliable.** On ^GSPC the open equals the previous close on 54% of days (reliable only
  from 2008); ^NDX 30% (from 2001); ^FTSE 67%. **Gap studies therefore use QQQ and SPY opens** (1.2% and 1.9% of days
  stale, mostly holidays and early years). Stale-open days are dropped from the European-open signals.
- **Dividends move ETF opens.** Gaps are computed on dividend-adjusted opens (open x adjusted close / close), so an
  ex-dividend morning isn't read as a down gap.
- **Binance funding is capped at +/-0.30% per 8 hours** (both extremes are hit). Extreme-funding signals are censored
  at the cap.
- **Open interest:** 499 of 661,190 five-minute snapshots are zero or missing; they are dropped before taking each
  day's last snapshot. 3 of 2,298 days have fewer than 250 snapshots. The top-trader long/short ratio is missing on 14%
  of snapshots, so only the all-accounts ratio (0.9% missing) is used.
- **Binance hourly bars:** 170 missing hours of 81,301 (104 in 2018, exchange outages). They earn zero in the hourly
  engine rather than being filled.
- **Binance changed its timestamps** from milliseconds to microseconds in 2025; the loader converts both.
- **Perpetual klines for 2019** are not in the archive: positioning starts 2020-01 (funding) and 2020-09 (open
  interest).

## Checks run on every Yahoo series
Duplicates (none in any series), missing opens, opens equal to the previous close, days with moves above 15% (VIX and
yields have many, as expected; QQQ one, 2001), calendar gaps over 5 days (exchange closures such as 2001-09 and the
DAX's year-end breaks), non-positive prices (none).

## Bias checks
- **Look-ahead:** every signal uses data stamped before its decision time. Index gaps use the previous 20 closes for
  scale; European and Asian signals use same-date opens/closes that precede 09:30 New York in every DST combination
  (the Frankfurt open is 02:00-04:00 New York, Tokyo's close 01:00-02:00); bitcoin positioning uses funding
  settlements and open-interest snapshots stamped before 00:00 UTC; thresholds are training-period percentiles.
  `tests/test_iteration39.py` checks that changing future prices doesn't change past signal inputs.
- **Survivorship:** none of the instruments were chosen for having survived; all are the same ETFs and contracts the
  previous iterations used. Constituent-level breadth was not attempted, so it can't be survivorship-biased.
- **Revisions:** no revisable economic series is used (module 4 is blocked).
- **Yahoo continuous futures** (NQ=F, ZN=F, ...) are back-adjusted by Yahoo in an undocumented way; they are used only
  in the bond regressions, never for P/L.
