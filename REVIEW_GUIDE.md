# BestBot: a guide for reviewing the execution logic and risk controls

*Written 2026-12-07 for an outside review. BestBot trades two unvalidated strategies (bitcoin trend, US Tech 100
intraday momentum) on Capital.com CFDs. It only places an order after the user types YES. Nothing here is investment
advice.*

## How an order happens
1. **A signal.**
   - `bot/alerts.py`: the bitcoin trend target is computed once a day.
   - `bestbot_core/brackets.py` `make_pass`: the US Tech 100 checks run every 30 minutes.
2. **Sizing.** `bestbot_core/live.py` `settings`: account × weight × leverage (`config/bot.json`, `config/profiles.json`).
   BESTBOT+ (2026-12-07): `btc_weight` and `alt_coins` (ether, XRP: `bestbot_core/altcoins.py`, alerts only, wrapped after `btc_pass`) and `us100_gap_filter` (`brackets.GAP_MIN`); tests: `tests/test_bestbot_plus.py`, `tests/test_allstrats.py`.
   `btc_leverage` in `config/bot.json` replaces the profile's bitcoin leverage: 1:1 since 2026-12-07 (tests:
   `tests/test_btc_leverage.py`).
3. **Spread filter.** No new position opens when the live spread is above `max_spread_bp` (`live.spread_filter`,
   `brackets.bracket_order`). Exits are never blocked.
4. **`Executor.target`** (`bot/capital_com.py`). This is the one place orders are built. In order, it:
   - reads the positions held from the account (`holdings`);
   - caps sizes (see the $35/$65 limits below);
   - blocks everything if the kill switch is on, or an earlier order's outcome is unknown (`_check`);
   - removes orders that add risk once the daily loss stop is reached (`daily_result`, `adds_risk`);
   - cuts or removes opening orders above the worst-case loss limits (`_fit_risk`);
   - shows the order with its worst case and today's result, and waits for a typed YES (`_confirm`, `ask_yes`; it
     expires after 300 s).
5. **Sending** (`Executor._send`).
   - It reads a fresh quote, sends the market order, and polls the confirmation.
   - It records the execution (`execution_fields`) to `logs/capital/orders.jsonl`.
   - If the outcome is unknown, it writes `state/capital/UNCONFIRMED`, which blocks every later order.
6. **After the fill** (`Executor._verify_stop`).
   - The stop-loss resting on the new position is read back from `GET /api/v1/positions/{dealId}`, because the
     confirmation carries no stop level, and its worst case is checked again.
   - A missing stop, or one over the limit, is reported (desktop and phone) and the position offered for closing
     (`_offer_close`).

**Real money needs three switches** (`environment`):
- `"mode": "live"` in the config;
- a CLI flag, set when the user types a phrase each session;
- an environment variable.

Credentials come only from environment variables (`CapitalCom._creds`) and are never logged. `live.run` refuses
`execute` without an interactive console, so the hosted copy (GitHub Actions) can only send alerts.

## The controls, with where to check them

| Control | Code | Test (`tests/`) |
|---|---|---|
| **Per-market cap** (`max_order_usd`, $35 in the user's config) | `Executor.target`: `cap_units` caps the *target position* in a market, so an order can never take it beyond the cap. | `test_safeguards.py::test_the_35_and_65_dollar_caps_hold_for_every_order` |
| **Total cap** (`max_total_usd`, $65) | `Executor.target`: `room_units` = the cap minus the value of positions in other markets (`_other_usd`, at their mid price, including positions placed by hand). An increase may only use the remaining room. | same test |
| **Worst-case loss per trade** (`max_trade_risk_usd`, $0.50) | `stop_risk_usd` adds the stop distance, the spread (a cushion), `stop_slippage_bp` and `fx_fee_pct`. `_fit_risk` cuts the size to fit, or skips the trade. `_verify_stop` checks the stop actually set. | `test_worst_case_limit_cuts_the_size_or_skips_the_trade`, `test_order_rows_record_execution_quality_and_the_stop_read_back`, `test_a_new_position_without_its_stop_is_reported_and_offered_for_closing` |
| **Bitcoin without a stop** (`max_btc_stress_loss_usd`, $10) | `stress_loss_usd`: the whole bitcoin position after the order, if bitcoin repeated its worst day (−39%, 12 March 2020), plus the spread and one night's fee. Other markets without a stop-loss aren't opened. | `test_bitcoin_has_a_worst_day_cap_and_other_markets_need_a_stop` |
| **Daily loss stop** (`daily_loss_stop`, 5 in the account's currency) | `Executor.daily_result` measures the equity change since the first look of the UTC day, saved in `state/capital/day.json`, plus P/L booked earlier that day, minus deposits and withdrawals (transaction history). Once reached, only orders that add risk are removed; exits go through. | `test_daily_loss_stop_blocks_new_risk_keeps_exits_and_survives_a_restart`, `test_daily_result_adds_earlier_trades_and_ignores_deposits`, `test_a_reduction_still_reopens_its_remainder_under_the_daily_stop` |
| **Daily stop in the hosted alerts** | `brackets.make_pass` adds up the alerted trades' model results (`model_pnl`). After −`daily_loss_stop`, no more entries are alerted that day. | `test_alerted_trades_stop_for_the_day_after_the_daily_loss` (replays 2024+ sessions) |
| **Execution records** | `execution_fields`: the bid and offer just before sending, the requested price (offer to buy, bid to sell), the fill, the slippage in points, bp and dollars (positive = worse), the spread, the decision, sent and broker times, and the latency in ms. | `test_execution_fields_sign_slippage_against_the_requested_side` |
| **Performance by market** | `bestbot_core/performance.py`. Per market: win rate, profit factor, average gain ÷ average loss, maximum drawdown and net P/L, from the transaction history. Also the live cost per side against the backtest's assumption (1 bp US Tech 100, 10 bp bitcoin). | `test_trade_statistics`, `test_real_trades_are_split_by_market`, `test_execution_view_summarizes_bestbots_fills` |

**The user's live settings** are in `config/capital.json`. It's kept out of the repository, which has the demo
defaults. They are:
- `"mode": "live"`;
- `max_order_usd` 35, `max_total_usd` 65;
- `daily_loss_stop` 5, `rebalance_min_usd` 5;
- `auto_exit` false;
- `auto_trade` absent, so off (2026-12-15: when true, no typed YES; the user turns it on);
- `max_trade_risk_usd` 0.5, `stop_slippage_bp` 5, `fx_fee_pct` 0;
- `btc_stress_drop_pct` 39, `max_btc_stress_loss_usd` 10.

## Known limits and open questions
- **The caps value positions at the mid price, not the fill.** A fill can be a few cents above them, and they limit
  position value, not margin or loss.
- **Stops can slip in gaps.** No guaranteed stop is used.
- **The bitcoin rule has no stop-loss by design** (stops and targets made it worse out of sample). Its cap is a stress
  scenario, not a guarantee.
- **Capital.com's API docs leave several things undefined.**
  - Whether `stopDistance` counts from the fill or from the current price; the spread is added as a cushion.
  - Whether positions report `stopLevel`. The documented sample has none, so a missing field is reported as "not
    reported" rather than "missing".
  - What the transaction field `size` means; it's read as the money amount.

  A demo order would settle all three.
- **The daily stop misses some moves.** Moves of open positions before the bot's first look of the day aren't counted.
- **Manual trades can't be checked in advance.** Trades placed by hand in the Capital.com app can't be checked before
  they're placed; they count in the caps, the daily result and the performance.
- **Reductions cost an extra spread.** They close whole deals and reopen the remainder, rather than netting opposite
  orders.
- **There are no fills to judge from yet.** The live tracking started on 2026-12-07; slippage against the backtest's
  assumption needs about 30 real fills per market before it says much.

## Running it
- **Tests:** `pip install -r requirements.txt pytest`, then `python -m pytest -q` (40 tests). The engine-parity tests
  need the 2010–2026 minute data, which isn't in the repository; without it they skip.
- **Without placing orders:** `python bestbot.py performance --offline` and `python bestbot.py replay --day 2026-12-04`
  run without a connection.
