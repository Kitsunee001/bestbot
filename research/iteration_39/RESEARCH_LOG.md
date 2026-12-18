# Iteration 39 research log

All times 2026-12-18 UTC.
1. **16:15 audit.** Read `everything_tried.md`, README, LEARNINGS, ALL_STRATEGIES, `bestbot_core/backtest.py` (splits),
   `engines.py` (costs, version B engine), `events.py`, `capital_com.py` (the order log already records slippage,
   spread, wait and latency), `qtr/` (metrics, bootstrap, deflated Sharpe). Repo clean on `main`; BestBot tests 151
   passed, 8 skipped. Branch `claude/iteration-39-alpha-research`. Earlier same-day iterations 36-38 were cloud-only.
2. **16:17 data audit.** Probed hosts: Yahoo and data.binance.vision reachable; FRED, BLS, Treasury, Fed, CFTC, Binance
   fapi, Bybit, Deribit refused. Downloaded 26 Yahoo daily series, Binance spot 1m/1h/1d, perpetual 1d, funding and
   open-interest metrics. Data-quality checks: Yahoo index opens unreliable (use ETFs), funding capped at 0.3%.
3. **16:30 pre-registration.** Wrote `RESEARCH_PLAN.md`, `lib/evaluate.py` (protocol, pass rules) and committed them
   (commit 1d2d3f0) before any backtest.
4. **16:35-17:10 modules** run in order 2, 3, 5, 6, 8, 7, 1. Then the evaluation was changed only to export each pick's
   daily series (for the portfolio check) and every module was re-run once; all numbers were identical.
5. **17:15 summary.** Holm over 28 families; 3 promising, rest rejected. Diagnostics: a 10% buy-and-hold index slice
   matches the F5.2 portfolio gain; volatility forecast driven by funding and the long/short ratio.
6. **Reports and safety audit**, then the pull request (not merged).

Deviations from the plan: none in rules or grids. Two additions, both information only and labelled as such: the
buy-and-hold portfolio comparison and the single-feature volatility check.
