# Iteration 39: final research report

*2026-12-18. Islam's brief calls this "Iteration 36"; the labels 36-38 were already used earlier the same day, so it
is iteration 39. Research only. This is research, not investment advice.*

## The answer
**Can we find an additional, independent, statistically defensible source of return that improves BestBot under real
CFD conditions? Not from what can be tested in the cloud. None of 28 pre-registered trading families (124
configurations) passed.** Three reached "promising" by the mechanical rules, and the diagnostics show that two of
them add nothing beyond holding the index. Module 4 (macro surprises) is blocked by data, and the intraday halves of
modules 1-3 need the PC.

One forecasting result did pass: Binance positioning data (funding, long/short ratio) improves the forecast of
bitcoin's next-week volatility out of sample. That is useful for risk reporting, not a return source.

## Ranked table (OOS = 2023-01 .. 2026-11; positioning OOS = 2024-07 .. 2026-11; net of costs, 1:1)
| Rank | Research idea | OOS Sharpe | Annualized return | Max drawdown | Trades | Statistical confidence | Status |
|---|---|---:|---:|---:|---:|---|---|
| 1 | F5.2-QQQ: hold US Tech 100 after the yield curve flattened (63 days) | 0.91 | +13.7% | -20.0% | 13 | p 0.019, Holm 0.51, DSR 0.93 | Promising, needs further testing (no gain over buy-and-hold in the portfolio test) |
| 2 | F5.2-SPY: same on US 500 (126 days) | 0.89 | +6.9% | -8.3% | 11 | p 0.024, Holm 0.62, DSR 0.88 | Promising, needs further testing (same caveat) |
| 3 | F8.4: bitcoin on Monday follows the weekend's move (> 1 sd) | 0.37 | +3.5% | -21.2% | 28 | p 0.23, Holm 1.00, DSR 0.26 | Promising, needs further testing |
| 4 | V6: positioning predicts bitcoin's next-week volatility | NA | NA | NA | NA | DM p < 0.001 OOS, MSE -10% | Passed (forecast only) |
| 5 | F7.2: hold QQQ when semiconductors lead | 0.98 | +14.2% | NA | 12 | p 0.012, Holm 0.34 | Rejected (validation -0.24) |
| 6 | F8.1: hold bitcoin only over weekends | 0.73 | +15.5% | -31.9% | 205 | Holm 1.00 | Rejected (validation -0.31) |
| 7 | F5.1: bond momentum timing (QQQ / SPY) | 0.72 / 0.68 | +12.7% / +9.0% | -26% / -22% | 16 / 16 | Holm 1.00 | Rejected (validation) |
| 8 | F8.2: version B without weekends | 0.67 | +11.8% | -23.7% | 303 | Holm 1.00 | Rejected (worse than version B) |
| 9 | F7.1: equal-weight breadth timing (QQQ / SPY) | 0.51 / 0.39 | +6.6% / +3.9% | NA | 12 / 10 | Holm 1.00 | Rejected |
| 10 | F6.B: buy after a leverage flush | 0.48 | +1.5% | NA | 2 | Holm 1.00 | Rejected (validation; 2 events) |
| 11 | F2.x: fade large overnight gaps (5 families) | -0.35 to 0.32 | -1.2% to +0.5% | NA | 5-153 | Holm 1.00 | Rejected |
| 12 | F6.A: version B exits crowded longs | 0.27 | +3.2% | NA | NA | Holm 1.00 | Rejected (worse than version B) |
| 13 | F7.3: breakouts with strong breadth | 0.18 | +0.7% | NA | 3 | Holm 1.00 | Rejected |
| 14 | F3.x: European / Asian open into the US session (8 families) | -0.41 to 0.18 | -1.3% to +0.5% | NA | 19-303 | Holm 1.00 | Rejected |
| 15 | F8.3: weekend after a big Friday | -0.43 | -3.5% | NA | 34 | Holm 1.00 | Rejected |
| 16 | F8.5: bitcoin one session a day | -1.56 | -43.5% | NA | 1,430 | Holm 1.00 | Rejected (costs) |
| - | V3: DAX open predicts US-session volatility | NA | NA | NA | NA | better OOS, worse in validation | Rejected (forecast) |
| - | E1.1 / E1.2: bitcoin order delays and limit orders | NA | NA | NA | NA | descriptive | Information: no change |
| - | Module 4: macro surprises | NA | NA | NA | NA | NA | Blocked by unavailable data |
| - | Module 7 constituent breadth; modules 1-3 intraday parts | NA | NA | NA | NA | NA | Blocked here: needs the PC or paid data |

NA = not calculated (or not meaningful for that test). Every configuration of every family is in `results/tables/`.

## Highlights
- **Best standalone new candidate:** none passed. Closest by the rules: F5.2-QQQ (curve flattening), but it doesn't
  beat buy-and-hold inside the portfolio.
- **Best portfolio addition:** none. A 10% buy-and-hold US Tech 100 slice did as well as any candidate.
- **Best small-account candidate:** F8.4 (bitcoin, from about $5), but its edge is small and unproven.
- **Best execution improvement:** none. Bitcoin's 00:00 UTC market orders are already the cheapest option tested;
  limit orders were worse overall (adverse selection) and delays cost more the longer they are. The one execution
  rule that matters is the known one: never let an order slip a day (about -4.8% a year).
- **Most promising direction for another iteration:** (1) the order logs from the PC and phone, to measure real
  slippage and spreads (module 1); (2) on the PC's minute data, the intraday questions left open: whether "the open
  failed to continue the gap in the first 30 minutes" changes the gap picture, and European-hours CFD momentum;
  (3) a fresh, pre-registered "curve flattening" test from the 1990s on SPY with a real 2-year yield, judged only on
  whether it beats holding the index; (4) using the volatility forecast in BestBot's risk reports.
- **Never repeat:** daily-bar gap fades (any threshold); trading the US session off the DAX or Nikkei open on daily
  bars; bitcoin session-by-session timing (spread costs); version B without weekends; ETF breadth-ratio timing; bond
  momentum timing of the index.
- **Data that would unlock most:** BestBot's own order logs (free, on the PC/phone); the PC's US Tech 100 minute data;
  fred.stlouisfed.org allowed in the cloud; a paid point-in-time economic calendar with consensus; a survivorship-free
  constituent database.

## What the multiple-testing correction did
28 trading families were judged together. Five had an uncorrected OOS p below 0.05 (F7.2, F5.2-QQQ, F5.2-SPY, F5.1-SPY,
F5.1-QQQ), all of them long-or-flat index timing rules in a rising market. After Holm none is below 0.33, and three
of the five had already failed validation. That is the expected false-discovery pattern the protocol is built to catch.

## Final safety audit (run 2026-12-18)
- Changes are confined to `research/iteration_39/` (`git diff --stat main` lists nothing else).
- No live code, live config (`config/`), paper test (`state/`), report, dataset or result outside this folder was
  modified; no order was placed; nothing was merged or deployed.
- BestBot's own test suite: 151 passed, 8 skipped (same as before the work). Iteration tests (`research/iteration_39/tests`): 11 passed.
- Every result is reproducible from the commands in `README.md`; random seeds are fixed (39); data is re-downloaded
  by `scripts/00_fetch_data.py` (cached files are git-ignored, sources and dates in `DATA_SOURCES.md`).
