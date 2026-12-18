# Module 1: execution optimization

**Verdict: no execution change recommended from the data available here. Bitcoin's execution costs are small
(about 0.7% a year of the sleeve) and limit orders made them worse. The US Tech 100 side and real slippage need the
order logs on the PC and phone; the analyzer for them is built and tested.**

## 1-2. Questions and why they're new
The project already logs every order's decision mid, bid/offer, requested price, fill, slippage, spread, wait and
latency (`bot/capital_com.py execution_fields`, since 2026-12) and summarises it in menu 10. No study had asked how
much of the edge depends on when and how orders go out, beyond the one-day-late test (2021-26 return 14.8% to 10.0% a
year).

## 3-5. Data
- Binance BTCUSDT one-minute bars, 2017-08 .. 2026-11 (4.88 million bars), as the price path around 00:00 UTC.
- Version B's daily share changes from BestBot's own engine (`bestbot_core.engines.btc_inputs`, unchanged): 564
  rebalances, about 9.4 times the sleeve traded a year.
- **Limits:** Binance is not Capital.com. Capital.com's bitcoin price follows the main exchanges closely, but its
  spread (7.2 bp a side here) and its queue for limit orders are modelled, not observed. No historical Capital.com fill
  or spread is used or invented.

## 6-8. Rules tested (pre-registered, information only, not counted as trading trials)
- **E1.1 delays:** execute each rebalance at 00:00 UTC + 0, 1, 5, 15, 30, 60 or 240 minutes.
- **E1.2 limit orders:** limit x = 2, 5 or 10 bp better than the 00:00 mid; filled only if the minute low (high)
  trades through it by half the spread plus 1 bp within W = 15 or 60 minutes; otherwise a market order at minute W.
  Shortfall is measured against the 00:00 mid, so adverse selection (fills come when the price runs against you) is
  included: both paths end with the same position.

## 9-11. Results (bp of the bitcoin sleeve a year; positive = cost)
| | 2017-09..2020 | 2021-22 | 2023-26 | all |
|---|---:|---:|---:|---:|
| market order at 00:00 (spread only) | 63.6 | 65.1 | 73.9 | 67.5 |
| extra cost of a 1-min delay | -16.2 | -5.7 | 7.7 | -3.8 |
| 5 min | -2.5 | 59.8 | 4.3 | 13.5 |
| 15 min | 2.3 | 7.9 | 31.9 | 15.8 |
| 30 min | 131.8 | 4.1 | 40.0 | 65.1 |
| 60 min | 211.1 | -22.9 | 7.4 | 74.5 |
| 240 min | 309.3 | 0.1 | 33.0 | 125.5 |
| limit 2 bp, 15 min (fill rate 66%) | 125.4 | 46.0 | 93.6 | 94.0 |
| limit 10 bp, 15 min (50%) | 117.2 | 32.5 | 77.1 | 81.4 |
| limit 10 bp, 60 min (72%) | 157.0 | 50.1 | 53.7 | 89.7 |

(All six limit variants are in `results/m1_btc_execution.json`.)

## 12-20. What it means
- **Q1, how much is lost to execution:** about 0.7% a year of the sleeve in spread (modelled), against version B's
  +19.9% a year net in 2023-26. Delays up to 15 minutes cost a further 0.1-0.3% a year on average; 30-240 minutes cost
  0.65-1.25% a year, mostly from 2017-20. A full day late costs about 4.8% a year (earlier test). **Keeping the order
  going out within minutes matters; fine-tuning the minute doesn't.**
- **Q2-3, session and volatility:** minute volatility around 00:00 UTC is 6.5 bp, below the US-session peak (9.3 bp
  at 14:00 UTC) and Binance volume at 00:00 is about half the 14:00-15:00 peak (`minute_volatility_and_volume_by_utc_hour`).
  00:00 UTC is a reasonably quiet time to trade. Whether Capital.com's spread widens then can only come from the log.
- **Q4, can a simple filter help:** limit orders were worse than market orders in 2017-20 and overall, better in
  2021-22, and mixed in 2023-26. That's not stable: **rejected**. BestBot already skips new positions when the spread
  is above `max_spread_bp` (50 bp for bitcoin), which is left as it is.
- **Q5, does waiting pay:** no; average delay costs are positive at every horizon from 5 minutes.
- **Q6, US Tech 100:** needs the minute data and the order log (PC). The 20-minute entry expiry on the phone means
  delays of up to 20 minutes happen live; measuring their cost needs those files.
- **Capital.com feasibility, portfolio impact:** no new trades; nothing to size.
- **Status:** E1.1 and E1.2 **Information** (no change); E1.3 **built, blocked on data**; E1.4 **needs the PC**.

## Running the order-log analyzer on the PC
```
python research/iteration_39/scripts/m1_order_log_report.py                 # logs/capital/orders.jsonl
python research/iteration_39/scripts/m1_order_log_report.py path\to\phone\orders.jsonl
```
It reads only, writes `results/m1_order_log_report.json`, and reports slippage, spread and cost against the mid by
market, side, open/close, US session, UTC hour, weekend, spread tercile and size, flagging fewer than 30 fills as too
few to judge (the project's MIN_FILLS). It was tested on a synthetic log (`tests/test_iteration39.py`), never on real
fills.
