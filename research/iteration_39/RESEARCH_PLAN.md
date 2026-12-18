# Iteration 39: research plan and pre-registration

*Written 2026-12-18, before any backtest of this iteration was run, and committed on its own so the git history shows
it came first. Islam's brief calls this "Iteration 36"; the labels 36, 37 and 38 were already used earlier the same
day for ten quick cloud tests (see `everything_tried.md`), so this iteration is **39**. Research only: nothing here is
imported by BestBot's live code, and nothing changes a live setting, a paper test or a report.*

## 1. Where it runs and what that limits
- This iteration runs in a cloud container. It can reach Yahoo Finance's chart API and Binance's public data archive
  (`data.binance.vision`). It cannot reach FRED/ALFRED, BLS, the Treasury, the Fed, CFTC, exchange APIs (Binance
  `fapi`, Bybit, Deribit) or any consensus-forecast provider (checked 2026-12-18; the network refuses them).
- The licensed US Tech 100 minute data, the research project `quant-trend-research` and the live order logs
  (`logs/capital/orders.jsonl` on the PC, `orders.jsonl` on the phone) are only on Islam's devices.
- So every US Tech 100 / US 500 test here uses **daily ETF bars as the underlying (QQQ for US Tech 100, SPY for US
  500)**, and is labelled "ETF underlying, simulated CFD costs", never "Capital.com result". Anything needing minutes
  inside the US session is marked **needs the PC**.

## 2. Common protocol (all modules)
- **Periods** (project convention, `bestbot_core/backtest.py`): validation 2021-01-01..2022-12-31, out-of-sample (OOS)
  2023-01-01..2026-11/12; training is everything before 2021 that the data has. Bitcoin positioning data only starts
  in 2020, so module 6 uses training 2020-09-01..2022-12-31, validation 2023-01-01..2024-06-30, OOS
  2024-07-01..2026-11-30.
- **Selection:** each hypothesis is a *family* with a small grid written below. The family's pick is the configuration
  with the best **training** net Sharpe. Validation and OOS never choose anything. All configurations of all families
  are reported, including OOS, but only the training-chosen pick is judged.
- **Pass rules** for a trading family's pick (fixed now):
  - P1 training net Sharpe > 0;
  - P2 validation net Sharpe > 0;
  - P3 OOS net Sharpe >= 0.30 and OOS net return >= 1% a year on the capital it uses, at 1:1;
  - P4 Holm-corrected one-sided p < 0.10 that OOS mean daily net return > 0 (stationary bootstrap, mean block 10
    days, 2,000 resamples, seed 39), the correction taken over **every trading family of the iteration**;
  - P5 OOS net Sharpe > 0 at twice the costs;
  - P6 at least half of the pick's grid neighbours have positive training **and** validation Sharpe;
  - P7 tradable on Capital.com at $1,000 or less without raising leverage (small-account check);
  - P8 adding it to the cloud-computable BestBot benchmark (bitcoin trend version B) does not lower OOS Sharpe.
  - Overlays on an existing rule (they change when the existing rule holds) must also beat the plain rule's net Sharpe
    in validation and OOS.
  - Status: P1-P8 all true = **Passed**; P1-P3 true but not all of P4-P8 = **Promising, needs further testing**; P1, P2
    or P3 false = **Rejected**; data missing = **Blocked**; descriptive only = **Information**.
- Every configuration's training Sharpe enters a Deflated Sharpe Ratio (Bailey and Lopez de Prado) for its family; the
  DSR is reported, not used as a gate.
- Prediction (non-trading) tests: an out-of-sample R-squared / mean-squared-error comparison against a stated baseline,
  with a Diebold-Mariano test (HAC, lag 7); passes if the augmented model's MSE is lower in validation **and** OOS with
  DM p < 0.05 in OOS.

## 3. Costs (fixed now; `lib/costs.py`)
| Item | Base | Source / reason |
|---|---|---|
| US Tech 100 and US 500, each side | 2.0 bp | Project uses 1 bp + 1 bp slippage (`bestbot_core/engines.py`); opens and closes are wider than mid-session |
| Index overnight financing, long | (13-week T-bill + 2.5%) / 360 per calendar night | Capital.com's index formula is benchmark rate plus a fee; 2.5% assumed, stated as an assumption. The project's own text says no fee at 1:1; this iteration charges it anyway, to be conservative |
| Index overnight financing, short | max(0, 2.5% - T-bill) / 360 per night | same assumption |
| Bitcoin, each side | 7.2 bp | Capital.com spread used by `bestbot_core/btc_leverage.py` |
| Bitcoin overnight, long at 1:1 | none | project (`btc_leverage.py`) |
| Bitcoin overnight, short | 0.06164% a night | Capital.com's published crypto rate (README); assumed to apply to shorts |
| Dividends | adjusted closes for overnight holds; same-day trades use same-day prices adjusted for ex-dividend opens | CFD longs are credited dividends, shorts debited |
Costs are doubled for P5.

## 4. The pre-registered families

### Module 1, execution (priority 1)
- **E1.1 Bitcoin order delay (information):** version B's daily changes executed at 00:00 UTC plus 0, 1, 5, 15, 30, 60
  and 240 minutes on Binance BTCUSDT one-minute opens; cost of each delay in bp a year against no delay, 2018-2026.
- **E1.2 Bitcoin limit orders (information):** each rebalance places a limit order x bp better than the 00:00 mid
  (x = 2, 5, 10); it fills only if the one-minute low (high for sells) goes through the limit by half the spread
  (3.6 bp) plus 1 bp within W minutes (W = 15, 60); otherwise a market order at the end of W. Compared with a market
  order at 00:00, adverse selection included (fills happen when the price moves against the unfilled side).
- **E1.3 Order-log analyzer (tool):** `scripts/m1_order_log_report.py` reads the live order log that
  `bot/capital_com.py` already writes (decision mid, bid/offer, requested price, fill, slippage, spread, wait,
  latency) and reports slippage and spread by market, hour, session, side, size, volatility and spread bucket. It runs
  read-only on the PC or the phone's log. Its numbers can't be produced here.
- **E1.4 US Tech 100 entry delays and spread filters:** need the minute data and the order log: **needs the PC**.

### Module 2, overnight gap reversal (QQQ = US Tech 100, SPY = US 500)
Gap g = dividend-adjusted open / previous adjusted close - 1; z = g / standard deviation of the previous 20 daily
close-to-close returns (known before the open). Trade at the 09:30 open, exit at the 16:00 close (no overnight fee).
- **F2.1-QQQ, F2.1-SPY:** fade positive gaps (short) when z > k, k = 0.5, 1.0, 1.5, 2.0.
- **F2.2-QQQ, F2.2-SPY:** fade negative gaps (long) when z < -k, same k.
- **F2.3-QQQ:** fade either side when |z| > k only when VIX at the previous close > 20 (stress), same k.
- Neighbours: the adjacent k. Confirmation in the first 5/15/30 minutes (experiments C, D, G): **needs the PC**.

### Module 3, European session (signals known before the US open)
Europe gap e = DAX 09:00 Frankfurt open / previous DAX close - 1, z_e = e / sd of 20 previous DAX daily returns. The
Frankfurt open (09:00 Europe/Berlin) is 02:00-04:00 New York across all DST combinations, always before 09:30 New York;
dates are matched by calendar date; a day with either market shut is skipped. Trades are QQQ / SPY open-to-close.
- **F3.1-QQQ, F3.1-SPY momentum:** trade in the direction of e when |z_e| > k, k = 0.5, 1.0, 1.5.
- **F3.2-QQQ, F3.2-SPY reversal:** trade against e, same k.
- **F3.3 divergence:** US gap and Europe gap have opposite signs, both |z| > 0.5: follow Europe or follow the US gap,
  in QQQ and SPY (4 configurations).
- **F3.4 Asia:** Nikkei 225's same-date close-to-close return z_a (closes 01:00-02:00 New York) predicts QQQ open-to-
  close: momentum or reversal, |z_a| > 0.5 or 1.0 (4 configurations).
- **V3 volatility (prediction):** does |e| and the DAX's previous-day range predict QQQ's |open-to-close| beyond QQQ's
  own 20-day volatility and |US gap|? OLS fitted on training.
- European intraday momentum / breakouts inside the session: **needs the PC** (CFD minute data).

### Module 4, macro surprises
- **Blocked:** no point-in-time consensus forecasts are reachable (paid sources; investing.com-type calendars are not
  allowed by the network and their terms). ALFRED/BLS release dates are refused by the network. No proxy is
  substituted. What would unlock it is listed in DATA_SOURCES.md.

### Module 5, bond to equity (weekly decisions at Friday's close, held the next week, long or flat)
- **F5.1-QQQ, F5.1-SPY bond momentum:** hold the index when the bond ETF's h-day return > 0; bond in {SHY, IEF, TLT},
  h in {21, 63, 126, 252} (12 configurations each). Extra rule: the pick must also beat the index's own h-day
  momentum rule and buy-and-hold in OOS Sharpe, or it adds nothing beyond index momentum.
- **F5.2-QQQ, F5.2-SPY curve:** hold when the 10y-minus-13-week yield spread (^TNX - ^IRX) changed by >0 (steepening)
  or <0 (flattening) over h in {21, 63, 126} (6 configurations each).
- **R5 regressions (information):** next 21-day index return on bond returns and yield changes over 1, 5, 21, 63, 126,
  252 days, with the index's own momentum over the same window as a control; Newey-West t-stats on training, OOS
  R-squared.

### Module 6, bitcoin derivatives positioning (Binance USD-M BTCUSDT; decision at 00:00 UTC)
Features use only data stamped before 00:00 UTC: the three funding settlements of the day, the last 5-minute open
interest snapshot (23:55), perpetual-minus-spot daily close, the accounts long/short ratio at 23:55. Thresholds are
percentiles of the **training** period, frozen.
- **F6.A crowded longs (overlay):** version B, but flat for H days after a day when the 7-day return and funding are
  both above their q-th training percentile and open interest (in coins) rose over 7 days; q in {0.8, 0.9},
  H in {3, 7}.
- **F6.B leverage flush (event):** long bitcoin for H days after a day when the 3-day return and 3-day open-interest
  change are both below their q-th percentile and funding is negative; q in {0.1, 0.2}, H in {3, 7}.
- **C6 trend confirmation (information):** version B's daily returns split by funding terciles and open-interest
  direction.
- **V6 volatility (prediction):** next 7-day log realized volatility (hourly returns); baseline HAR (1, 7, 30-day
  realized volatility); augmented with funding, its absolute value, 7-day open-interest change, basis and the
  long/short ratio.
- Liquidation history: not in Binance's public archive for the period; **blocked**.

### Module 7, breadth (ETF-based; constituent breadth is blocked)
- **F7.1-SPY:** hold SPY next week when RSP (equal weight) minus SPY h-day return is >0 or <0, h in {21, 63}
  (4 configurations).
- **F7.1-QQQ:** the same with QQQE (Nasdaq-100 equal weight, from 2012) against QQQ.
- **F7.2 semis:** hold QQQ when SMH minus QQQ h-day return >0 or <0, h in {21, 63}.
- **F7.3 breakout with breadth:** after QQQ closes at a 63-day high, hold H days only when QQQE minus QQQ 21- or 63-day
  return is > 0; H in {5, 10} (4 configurations); the same breakouts with weak breadth are reported beside it.
- Advance/decline, % above VWAP, new highs/lows, up/down volume: need point-in-time constituents: **blocked**.

### Module 8, bitcoin calendar (Binance BTCUSDT hourly, UTC)
- **D8 (information):** mean, volatility and HAC t-stats by weekday, weekend vs weekday, hour of day, volume by hour
  and weekday, per period.
- **F8.1 weekend long:** enter Friday 16:00 or Saturday 00:00, exit Monday 00:00 or Monday 14:00 (4 configurations).
- **F8.2 skip weekends (overlay on version B):** version B but flat in the same 4 windows.
- **F8.3 after a big Friday:** Friday's return z (vs 30-day sd) beyond k = 1.0 or 1.5: weekend continuation or
  reversal (4 configurations; shorts pay the short fee).
- **F8.4 Monday:** weekend return (Sat 00:00 - Mon 00:00) beyond k = 0 or 1 sd: follow or fade on Monday 00-24 UTC
  (4 configurations).
- **F8.5 sessions:** hold only during Asia 00-08, Europe 08-13, US 13-21 or late 21-24 UTC each day (4).
- Turn of the month on bitcoin was tested and rejected in iteration 36 (test Sharpe 0.18): not repeated.

## 5. Not repeated
Everything in `everything_tried.md` sections 2-5: shorting bitcoin, bitcoin stops, volatility pauses, adaptive
sizing, DCA, turn of the month, the 20 popular indicators, opening-gap continuation, the bond-fall filter on US Tech
100 trades, bitcoin/gold/bond stress filters, bitcoin's overnight move as a US Tech 100 filter.
