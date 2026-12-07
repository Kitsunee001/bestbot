# BestBot

*Built 2026-12-07 from everything the research project learned (`LEARNINGS.md`). Both strategies are
**unvalidated**: their paper tests started on 2026-12-07. BestBot never places a real-money order without your typed
YES and three separate switches. This is research, not investment advice.*

## What it trades
- **Bitcoin long-only trend:** after each daily close, it holds the share of 9 trend rules that point up.
- **US Tech 100 intraday momentum:** it enters long or short at 30-minute checks during US hours. It closes everything before 16:00 New York, so there's no overnight fee.
  - With `"us100_exits": "bracket"` (the current setting), each trade carries a stop-loss 1 sigma from the entry and a take-profit at 3 times that distance, and exits only at one of them or at the close.
  - **1:3 means risking 1 to aim for 3. It is not a 3x return.** In the backtest, most trades ended at the stop-loss or at the 16:00 close; see menu 10 for the exact shares and the average result per trade.

## Leverage profiles
The profiles were chosen on 2015–2020 data only. See `BACKTEST_REPORT.md` for every period, the risk across start
dates and each strategy's leverage curve.

| Profile | Bitcoin | US Tech 100 | 2023–26 yearly growth | 2023–26 worst drop |
|---|---|---|---|---|
| conservative (default) | 70% at 1:1 | 30% at 3:1, with the stop | +17.8% | −20% |
| balanced | 60% at 2:1 | 40% at 5:1, with the stop | +27.7% | −38% |
| aggressive | 100% at 3:1 | none | +38.2% | −56% (−73% in 2021–22) |
| reference_1x | 50% at 1:1 | 50% at 1:1, with the stop | +12.3% | −14% |

**Before you choose:**
- **EU retail caps:** retail accounts in the EU allow at most 2:1 on crypto, so the aggressive profile isn't available there.
- **Overnight fees:** bitcoin above 1:1 pays them every night.

## Use it
Double-click **`dist\BestBot\BestBot.exe`** for the menu:

| Choice | What it does |
|---|---|
| 1 | Live trade signals sized by your profile. Keep the window open. |
| 2 | The same, plus orders on Capital.com that you confirm one by one |
| 3 | Paper results of every profile since 2026-12-07 |
| 4 | The backtest report |
| 5 | Your settings and position sizes |
| 6 | Capital.com connection status: positions with their worst-case losses, and today's result against the daily loss limit (reads only) |
| 7–9 | Run the signals in the background on this PC; check on that copy; stop it |
| 10 | Performance by market (US Tech 100, bitcoin): win rate, profit factor, average R:R, maximum drawdown, net P/L, and the execution quality of BestBot's orders |

**Commands, for shortcuts and servers:** `BestBot.exe alerts | execute | paper | report | settings | capital | performance | check`. From the source folder, `python bestbot.py <command>` does the same, and `python bestbot.py backtest` re-runs the backtest.

## Settings
- **`config\bot.json`:**
  - `profile`: `conservative`, `balanced`, `aggressive` or `reference_1x`;
  - `account_usd`: the money the bot plans with. Position sizes are the account × weight × leverage.
- **`config\capital.json`:**
  - the Capital.com mode, market codes and limits;
  - orders are capped at $25 each and $50 in total until you raise `max_order_usd` and `max_total_usd`.

## Real money on Capital.com
1. **Create an API key** in Capital.com (*Settings → API integrations*). Save it as three Windows user environment variables: `CAPITAL_API_KEY`, `CAPITAL_IDENTIFIER` and `CAPITAL_API_PASSWORD`. Never share them.
2. **Find the market codes:** run `BestBot.exe capital --find "US Tech 100"` and `BestBot.exe capital --find Bitcoin`. Put them under `"epics"` in `config\capital.json`.
3. **Set leverage in your Capital.com account** to match your profile. The bot never changes account settings.
4. **Try it on the demo account first.** That's the default `"mode": "demo"`.
5. **Switch on real money.** It needs three switches:
   - `"mode": "live"` in `config\capital.json`;
   - the user environment variable `QTR_ENABLE_LIVE_TRADING` set to `I_ACCEPT_REAL_MONEY_RISK`;
   - choosing menu 2 and typing `I UNDERSTAND THE RISK` each time.

   Every order then waits for your **YES**. An empty file named `KILL` in `state\capital\` blocks every order.

## Hosting
See `HOSTING.md`: your own PC (free, no sign-up), or a free cloud server that sends the signals to your phone. The hosted copy never trades.
- **On your PC:** menu 7, or `BestBot.exe background`, runs the signals in the background. `status` shows its latest log lines, and `stop` stops it cleanly.
- **One copy at a time:** only one copy runs signals at once. Stop the background copy before using menu 2 for orders.

## Live-trading safeguards
All of these are set in `config\capital.json`. Menu 5 shows the current values.

| What | How it works | Setting (default) |
|---|---|---|
| **Slippage tracking** | Each order row in `logs\capital\orders.jsonl` records: <ul><li>the bid and offer just before sending, and the requested price (offer to buy, bid to sell);</li><li>the fill price and the slippage in points, basis points and dollars (positive = worse);</li><li>the spread;</li><li>the decision, sent and broker times;</li><li>the execution time in milliseconds.</li></ul> Menu 10 sums it up per market. | — |
| **Worst-case loss per trade** | <ul><li>A trade may lose at most this at its stop-loss, counting the stop distance, the spread, a slippage allowance and the conversion fee. Above it, the size is cut, or the trade skipped if even the minimum doesn't fit.</li><li>After each fill, the stop actually set on the position is read back and checked. A missing stop, or one above the limit, is reported and the position offered for closing.</li><li>The alerts give the same worst case for the size they state and say "skip" above your limit.</li></ul> | `max_trade_risk_usd` ($0.50); `stop_slippage_bp` (5); `fx_fee_pct` (0) |
| **Bitcoin's worst case** | The trend rule has no stop-loss, so its loss can't be capped exactly. The whole bitcoin position, after each order, must stay under this limit if bitcoin repeated its worst day: −39% from the previous close on 12 March 2020. At $20 on the balanced profile that's about $8–9. | `max_btc_stress_loss_usd` ($10); `btc_stress_drop_pct` (39) |
| **Daily loss stop** | <ul><li>Today's result since 00:00 UTC, in your account's currency, is the equity change since BestBot's first look today. It's saved, so restarts don't reset it, and corrected with Capital.com's transaction history: earlier trades count, deposits don't.</li><li>Once the loss reaches the limit, nothing adds risk until 00:00 UTC; exits still go through. It's announced once, on your phone too if `QTR_WEBHOOK_URL` is set.</li><li>The hosted alerts do the same with the alerted US Tech 100 trades (model prices): after the day's alerted trades have lost the limit, no more are alerted that day.</li></ul> | `daily_loss_stop` (5; 0 turns it off) |
| **Performance by market** | Menu 10, for US Tech 100 and bitcoin separately: <ul><li>win rate, profit factor, average R:R (average gain ÷ average loss), maximum drawdown and net P/L;</li><li>three views: your Capital.com trades (from its transaction history, including trades you place by hand from the alerts), the alerted trades since 2026-12-07, and the backtest reference.</li></ul> | — |

**What these can't do:**
- **Stops can slip:** a stop can fill beyond its level in a gap. Only a guaranteed stop caps the loss exactly, and BestBot doesn't use one.
- **Trades you place by hand:** BestBot can't check them before you place them. Their results show in menu 10, and their stops in menu 6.
- **The hosted copy can't see your account.** Its daily stop uses model prices.

## Protections from the research
- **Spread filter:** no new position opens when the spread is wider than `max_spread_bp` in `config\bot.json`: 3 bp for US Tech 100, 50 bp for bitcoin. US Tech 100 intraday momentum breaks even at about 4.4 bp. Exits are never blocked.
- **Minimum-step sizes:** the alerts give each trade in Capital.com's minimum steps (0.001 US Tech 100 contract, 0.0001 BTC). They say "skip" when your size is below one step.
- **EU leverage cap:** a warning shows when a profile uses more than the EU retail limit of 2:1 on crypto.

## What's inside
- **`bestbot_core\`:** BestBot's own code:
  - the leverage engines;
  - the account model;
  - the backtest and optimization;
  - the paper results;
  - the live layer.
- **`bot\`, `qtr\`, `research\`:** copies of the tested code from the research project (2026-12-07). The signal code is unchanged; `tests\` checks that BestBot reproduces the research results exactly at 1:1.
  - BestBot extends three files: `bot\capital_com.py` (take-profits and the live-trading safeguards), `bot\notifier.py` (checks Discord's answer) and `bot\alerts.py` (the test alert says whether it was delivered).
- **`data\`:** the data snapshots and saved minute bars.
- **`results\`:** the backtest results and the experiment log.
- **`deploy\`:** the server files.
- **Rebuild the exe** after code changes with `..\quant-trend-research\.venv\Scripts\python tools\build_exe.py`.
