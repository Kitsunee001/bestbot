# Every strategy that worked (iterations 1–31, 2026-12-07)

This lists every strategy the research kept as **PASS** or **PROMISING**, with its evidence, where it now lives in BestBot, and the account size it needs on Capital.com. At the end is the backtest of all of them together.

Menu 13 (`BestBot.exe all`) shows:
- the backtest;
- each strategy's target for the next session;
- the paper results since 2026-12-07.

> **Two warnings:**
> - **Nothing here is validated.** Every year of history was used to pick these strategies, so the combined backtest is in-sample. The forward paper record that began on 2026-12-07 is the real test.
> - **What BestBot alerts on is set by `config/bot.json`.** Menu 13 doesn't change it.
>
> This is research, not investment advice.

## The list

| | Strategy | Market | Evidence (Sharpe: training / validation / 2023–26) | Verdict | In BestBot | Account needed |
|---|---|---|---|---|---|---|
| P1 | Bitcoin trend, version B (share of 9 trend rules long), 1:1 | BTC | 1.48 / 1.36 / 0.99; +39% a year, worst −37% | PASS | **Live alerts** (60% of the account) | from $20 |
| P2 | The same rule on ether and XRP, 1:1 | ETH, XRP | 0.28 / 1.10 / 0.87 (basket); ETH 1.00, XRP 0.70 full period | PASS | Menu 13 (targets, paper) | from about $20 |
| P3 | Volatility-managed index basket: 8 index CFDs, each at min(1, 15% / 20-day vol) / 8, 1:1 | US500, US100, US2000, US30, J225, DE40, UK100, EU50 | 0.68 / 0.52 / 1.21; +8% a year, worst −19% | PASS | Menu 13; also menu 12 (60/40 with bitcoin) | about $1,000 alone, $2,000+ as 60% of a mix |
| P4 | 12-month time-series momentum, by class, 1:1 | 36 markets: indices, bonds, metals, energy, grains, forex, crypto | 0.66 / 0.86 / 0.54; +3% a year, worst −11% | PASS | Menu 13 | about $5,000 (31 markets held) |
| P5 | RSI(2) dip-buying (RSI(2) < 10 above SMA 200, out above SMA 5) | 8 index CFDs | 0.62 / 0.18 / 0.42 (all-in); timing not better than random (p = 0.19) | PASS | Menu 13 | about $1,000 |
| Q1 | US Tech 100 brackets: noise boundary, 1-sigma stop, 3R target | US100 | 0.62 / 1.25 / 0.63 at 1x | PROMISING | **Live alerts** (40%, at 5:1) | from $20 |
| Q2 | Q1 with the opening-gap filter (gap in the trade's direction > 0.12%) | US100 | 1.15 / 1.31 / 0.68 at 1x; fewer trades, smaller drops | PROMISING | **Option:** `"us100_gap_filter": true` in `config/bot.json` (off) | from $20 |
| Q3 | ORB 60 minutes, long, gap-up days, stop at the middle | US100 | 0.74 / 1.24 / 0.11 | PROMISING | Backtest only | |
| Q4 | ORB 1–2 minutes | US100 | 0.23 / 0.07 / 0.51 | PROMISING | Backtest only | |
| Q5 | Initial balance breakout | US100 | 0.08 / 0.47 / 0.23 | PROMISING | Backtest only | |
| Q6 | VWAP reclaim | US100 | 0.22 / 0.48 / 0.43 | PROMISING | Backtest only | |
| Q7 | Opening gap continuation | US100 | 0.37 / 0.11 / 0.15 | PROMISING | Backtest only | |
| Q8 | IBS mean reversion (close in the bottom 20% of the day's range) | 8 index CFDs | 0.07 / 0.13 / 0.55 | PROMISING | Menu 13 | about $1,000 |
| N1 | Pre-FOMC drift: buy at the close before each scheduled Fed decision, sell before 14:00 NY on decision day (iteration 33) | US500 + US100 | 0.61 / 1.26 / 0.49; about +0.2% a trade, 8 a year | Not proven (iteration 47: +11 bp a trade since 2023, 21 trades, t 0.76); was PASS | **Live alerts** since 2026-12-14 (`bestbot_core/events.py`; your US Tech 100 money, split equally) | about $26 (US100 leg) to $70 (both) |
| N2 | Pre-holiday: buy at the close two sessions before each NYSE holiday, sell at the close of the last session before it (iteration 33) | US500, US100, US2000, US30 | 0.17 / 1.11 / 0.78; about 9 a year | Not proven (iteration 47: +3 bp a trade in 2001-09, unseen years) | **Live alerts** since 2026-12-14 (same module) | about $50 (US2000 leg) to $140 (all four) |
| N3 | Month-end rebalancing: when US 500 or US Tech 100 trails 7-10 year Treasuries (IEF) by more than 2% month to date, buy it at the close of the 4th-to-last session and sell at the month's last close (iteration 34, X4) | US500, US100 | 0.88 / 0.08 / 0.57; about +0.9% a trade, 2-3 a year per index; weak in 2019-22 | Not proven (iteration 47: −6 bp a trade in 2001-09, unseen years); was PASS, new edge (Holm p 0.012 over 13 families) | **Live alerts** since 2026-12-14 (same module) | about $26 (US100 leg) to $70 |

**Kept by the research but not added, because they can't be traded as Capital.com CFDs or aren't strategies:**
- **Crypto funding carry:** needs perpetual futures and spot together.
- **The P0 portfolio:** needs futures-level costs. It has its own forward test in quant-trend-research.
- **Cross-sectional momentum on ETFs:** it was rejected on the 36 CFD markets.
- **Supertrend 15 minutes and Ichimoku 1 hour:** about zero after CFD costs.
- **The past-winners ensemble and DCA:** selection and deposit methods, not strategies.
- **Classic daily bitcoin rules:** the same trend as P1.

## The backtest of everything (2010-07 to 2026-11, Capital.com costs)

| Portfolio | Sharpe | Per year | Worst drop | 2023–26 |
|---|---|---|---|---|
| **BestBot as it runs:** 60% BTC 1:1 + 40% US100 brackets 5:1 | 1.37 | +30.1% | −23% | 1.14, +21.7%, worst −23% |
| **BESTBOT+:** 45% BTC + 15% ETH/XRP 1:1 + 40% US100 brackets with the gap filter 5:1 | **1.59** | +29.1% | **−19%** | 1.24, +20.4%, worst −19% |
| BESTBOT+ with plain brackets | 1.37 | +28.4% | −21% | 1.18, +22.5%, worst −21% |
| ALL-PASS: P1–P5 at 1:1, equal capital | 1.33 | +14.3% | −15% | 1.28, +13.4%, worst −11% |
| EVERYTHING: P1–P5, Q1, Q3–Q8 at 1:1, equal capital | 1.45 | +7.1% | −5% | 1.43, +7.1%, worst −5% |
| EVERYTHING with gap-filtered brackets | 1.47 | +7.1% | −5% | 1.43, +7.0%, worst −5% |
| 60% index basket + 40% BTC (menu 12) | 1.31 | +16.7% | −23% | 1.39, +16.6%, worst −11% |

**How it was combined:** each portfolio holds its strategies as sub-accounts, reset to their weights on the first day of each month. The bitcoin data starts in 2014-09; before that, the bitcoin share sits in cash. Weights proportional to 1/volatility did worse: 3–7% a year.

**What the backtest says:**
- **Everything at once is the steadiest, but earns little.** The worst drop is −5%, but at 1:1 the money is spread over many low-return strategies: +7% a year.
- **The strongest fit for your account is BESTBOT+.** It's your current setup plus ether/XRP trend and the gap filter: about the same return as now, with a better Sharpe and a smaller worst drop. I chose it after seeing these results, so paper first.
- **One account can't hold everything without fees.** Capital.com sets leverage per asset class. The index strategies (P3, P5, Q8 and P4's index part) are fee-free only with indices at 1:1. That would hold the US Tech 100 brackets to 1:1 too. So they need a separate account, or a smaller US100 sleeve.

## What BestBot does now
- **Live since 2026-12-07 (your decision): BESTBOT+.** The settings are in `config/bot.json`:
  - bitcoin trend at 45% of the account (`"btc_weight": 0.45`);
  - ether and XRP on the same rule at 7.5% each (`"alt_coins"`). The phone app has placed these orders since 2026-12-18; the PC only alerts;
  - US Tech 100 brackets at 40% with the opening-gap filter (`"us100_gap_filter": true`).

  To go back, delete those three settings.
- **Built on 2026-12-24, switched off: the slow US Tech 100 holding** (`"slow_us"`, iteration 48's S3, `bestbot_core/slow_us.py`). It waits for proof on your account that QQQ costs no overnight fee at 1:1. See the README.
- **Since 2026-12-14 (your go-ahead): Fed-day, pre-holiday and month-end alerts** (N1-N3). Alerts only, no stop-loss (as tested); `"event_alerts": false` turns them off. The Fed dates run to 2028-01-26; a warning comes 60 days before they run out.
- **Menu 13:**
  - every computed strategy's target after each close (P2–P5, Q8), with sizes for your account;
  - their paper results since 2026-12-07;
  - this backtest.
- **Menus 11 and 12:** the bitcoin 1:1 vs 2:1 paper comparison and the 60/40 paper mix.
- **Menu 14 (since 2026-12-15):** paper test of US Tech 100 brackets out at 15:30 instead of 16:00. In iteration 34 it was better in every period but wasn't the pre-registered pick. The decision is on 2027-12-15; live is unchanged until then.
- **Research:** the code and data are in `quant-trend-research/research/allin31/` (backtest) and `results/allin31/`.
