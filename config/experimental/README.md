# Experimental configurations: paper only (iteration 28, 2026-12-07)

BestBot's live signals and orders never read these files. They don't change the live configuration (`config/bot.json`,
`config/capital.json`) or any frozen paper test, and nothing here places orders. `btc_trend_1x.json` now runs on paper:
`BestBot leverage` (menu 11) compares it with the 2:1 balanced profile. Its rules are coded in
`bestbot_core/btc_leverage.py`. `mix_v1_btc_60_40.json` also runs on paper: `BestBot mix` (menu 12), coded in
`bestbot_core/mix_paper.py`. Each file freezes one
candidate from the CFD small-account research campaign, so it can be paper-tested before anyone decides anything.
The full evidence is in `quant-trend-research/CFD_RESEARCH_REPORT.md`.

| File | Candidate | Why it's here | Status |
|---|---|---|---|
| `btc_trend_1x.json` | Bitcoin trend version B at 1:1 instead of 2:1 | Capital.com's overnight fee on leveraged crypto (0.062% a night, about 22.5% a year) made 2:1 worse than 1:1 in 2023-26. Unleveraged positions pay no overnight fee. | live since 2026-12-07 (your decision: `"btc_leverage": 1` in `config/bot.json`, not this file); menu 11 keeps 1:1 and 2:1 side by side on paper |
| `portfolio_btc1x_us100.json` | 60% bitcoin trend at 1:1 + US Tech 100 brackets at 0.5-1% risk per trade | The most robust configuration for every account size tested ($20-$1,000) | candidate; paper first |
| `us100_brackets_gap_filter.json` | US Tech 100 brackets, only when the opening gap points the trade's way (top 30% of training) | Smaller drawdowns out of sample, with 65% fewer trades; Sharpe not higher | paper only |
| `orb60_long_gap_aligned.json` | New: a 60-minute opening-range breakout, long only, gap up | The most robust new strategy (PBO 0.02, survives double costs, positive on the S&P 500), but weak out of sample (Sharpe 0.12) | paper only |
| `mix_v1_btc_60_40.json` (iteration 29) | 60% volatility-managed basket of 8 index CFDs + 40% bitcoin trend, both at 1:1 | The strongest mix of the multi-market research (`quant-trend-research/MULTI_MARKET_REPORT.md`): Sharpe 1.34, +16.5%/yr, worst -21% (2010-26); chosen after seeing the results | paper test running: `BestBot mix` (menu 12, `bestbot_core/mix_paper.py`) |
| `audit55_candidate.json` (audit 55, 2027-01-01) | The live settings unchanged, with the strategies that lost money or made the mix worse switched off | No change to the live strategies passed the audit's tests, so only the losers differ | offline only; nothing reads it |

Review date for all: 2027-06-07 (6 months of forward data), then 2027-12-07.
