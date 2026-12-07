# What the research taught us (2026-12-04 to 2026-12-07)

*A summary of the research project (`..\quant-trend-research`). Full details are in its `ITERATION_LOG.md` and
`config/strategy_catalog.yaml`. Every result there is pre-registered and logged, including the failures. This is
research, not investment advice.*

## 1. Most strategies fail on data they weren't tuned on
- **67 strategies were catalogued and about 350 trials counted.** 47 of the strategies were rejected.
- **The usual pattern:** a strategy looks good on the years it was built on, then fades on later years or on other
  markets. That's why every test here is chosen on early data and checked on later data.
- **P0,** the first four-part portfolio on SPY/QQQ, failed its sealed final test. It now runs only as an openly
  unvalidated paper experiment.

## 2. The two strategies BestBot uses
| | Bitcoin long-only trend | US Tech 100 intraday momentum |
|---|---|---|
| Rule | holds the share of 9 trend rules pointing up, decided after each daily close | long, short or flat at 30-minute checks in US hours; flat every night |
| Backtest at 1:1 | +44% a year 2015–2026, worst drop −37%, Sharpe 1.40 (holding bitcoin: +61%, −83%, 1.06) | about +5% a year 2010–2026 at 1 bp per side, worst drop −12%, Sharpe 0.66 |
| Weak spot | narrowly failed on 20 other coins (Sharpe 0.66) | failed on four other stock indices; breaks even at about 2.2 bp per side |
| Overnight fee | none at 1:1 | none: nothing is held overnight |
| Win rate | about 40% | about 40% |

Both win less than half the time and make money because the winners are bigger than the losers. Expect losing
streaks.

## 3. Stops and profit targets (iteration 24)
- **US Tech 100's 1-sigma protective stop is promising:** the Sharpe stayed the same out of sample, and the worst
  trade shrank from −2.3% to −1.4%. BestBot's profiles use it.
- **Profit targets mostly hurt,** because they cut off the big winning days. A far target (3R) was about neutral,
  and it is being paper-tested.
- **Stops on bitcoin were rejected:** they cut the drops but lost return.

## 4. Leverage
- **High leverage wipes accounts out, with or without fees.**
  - Holding bitcoin, even with no overnight fee, lost almost everything from 91% of monthly start dates at 5:1, and
    from 100% at 20:1.
  - In BestBot's backtest, US Tech 100 at 20:1 had a −96% drop, and 50:1 or more wiped out nearly every start.
  - Bitcoin trend at 10:1 or more did the same.
- **Moderate leverage helps:** about 3:1 to 5:1 on US Tech 100 and up to 2:1 on bitcoin. That's what the
  optimization picked (see `BACKTEST_REPORT.md`).
- **Overnight fees:** Capital.com charges them on leveraged positions held overnight, about (T-bill + 4%) a year on
  the full position. Closing bitcoin every evening to avoid them costs more in spreads (about 36% a year at 5 bp)
  than the fee (about 8%).
- **EU retail accounts cap leverage** at 20:1 on major indices and 2:1 on crypto.

## 5. Other results
- **Volume rules on free Binance minute data (iteration 22):** both rejected.
- **Investing in instalments (DCA, iteration 23):** investing everything at once usually did better. A volatility-
  adjusted version was promising.
- **Crypto funding carry:** passed all 7 pre-registered tests, but earned only about 2.7% a year over T-bills and
  nothing in 2025–26. It is not traded.
- **Futures trend following:** a paper challenger since 2026-12-01. It needs paid data, so it isn't in BestBot.

## 6. What "optimized" means here
- **Only the account-level settings were optimized:** the mix of the two strategies, the leverage of each, and the
  stop on or off.
- **Each choice was made on 2015–2020 and checked on 2021–2026.** Re-tuning the signals on data already studied
  would make the backtest prettier and live results worse.
- **The real test is new data.** BestBot's paper results count from 2026-12-07, the same day as the research
  project's paper tests.
