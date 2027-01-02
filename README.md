# BestBot

*Built 2026-12-07 from everything the research project learned (`LEARNINGS.md`). Both strategies are
**unvalidated**: their paper tests started on 2026-12-07. BestBot never places a real-money order without your typed
YES and three separate switches. This is research, not investment advice.*

## What it trades
- **Bitcoin long-only trend:** after each daily close, it holds the share of 9 trend rules that point up.
- **US Tech 100 intraday momentum:** it enters long or short at 30-minute checks during US hours. It closes everything at 15:30 New York since 2026-12-18 (`"us100_exit_time": "15:30"`; it was 16:00), so there's no overnight fee.
  - With `"us100_exits": "bracket"` (the current setting), each trade carries a stop-loss 1 sigma from the entry and a take-profit at 3 times that distance, and exits only at one of them or at the close.
  - **1:3 means risking 1 to aim for 3. It is not a 3x return.** In the backtest, most trades ended at the stop-loss or at the 16:00 close; see menu 10 for the exact shares and the average result per trade.

## How good is it? (December 2026)
Backtests after costs, with the corrected engine (iterations 45 to 48). They aren't your account's results.

| Since January 2023 | A year | Sharpe | Worst drop |
|---|---|---|---|
| All live strategies together (BESTBOT+ below) | +17.9% | 1.14 (90% range 0.12 to 2.04) | −25% |
| US Tech 100 alone at 1:1, 6 minutes late | +2.9% | 0.57 (90% range −0.33 to 1.45) | −10% |

- **Most of it came in 2023 and 2024.** 2025 lost 14%.
- **US Tech 100 isn't a proven edge.** Zero is inside its range, and the same rule loses after costs on US 500, Germany 40, Japan 225 and UK 100.
- **Never quote +17.7% for US Tech 100.** That older figure was another rule: 5:1, instant entry and no gap filter.
- **No broker results yet.** Real fills, spread and slippage haven't been measured. `python -m bestbot_core.telemetry --orders <order log>` shows them by market, strategy and hour once there are some, and `python -m bestbot_core.trade_report <account.json> --orders <order log>` keeps BestBot's trades apart from yours.

## Leverage profiles
**These tables are from 7 December 2026, before the engine was corrected.** They show another rule than the live one, and too low a fee for bitcoin above 1:1. Use the section above.

The profiles were chosen on 2015–2020 data only. See `BACKTEST_REPORT.md` for every period, the risk across start
dates and each strategy's leverage curve.

| Profile | Bitcoin | US Tech 100 | 2023–26 yearly growth | 2023–26 worst drop |
|---|---|---|---|---|
| conservative (default) | 70% at 1:1 | 30% at 3:1, with the stop | +17.8% | −20% |
| balanced | 60% at 2:1 | 40% at 5:1, with the stop | +27.7% | −38% |
| **balanced, bitcoin at 1:1 (live since 2026-12-07)** | 60% at 1:1 | 40% at 5:1, with the stop | +19.6% | −28% |
| aggressive | 100% at 3:1 | none | +38.2% | −56% (−73% in 2021–22) |
| reference_1x | 50% at 1:1 | 50% at 1:1, with the stop | +12.3% | −14% |

The table uses the backtest's costs and the rule's own exits. With Capital.com's published fee and the bracket exits BestBot uses live, 2023–26:

| Bitcoin | Per year | Worst drop | 2021–22 per year | 2021–22 worst drop |
|---|---|---|---|---|
| 2:1 (balanced) | +22.5% | −37% | +32.8% | −22% |
| 1:1 (live) | +21.3% | −24% | +41.1% | −14% |

**Before you choose:**
- **EU retail caps:** retail accounts in the EU allow at most 2:1 on crypto, so the aggressive profile isn't available there.
- **Overnight fees:** bitcoin above 1:1 pays them every night. Capital.com's published rate is 0.06164% of the position a night, about 22.5% a year (read 2026-12-07). These figures were made with a lower fee (T-bill + 4% a year). The engine uses the published rate since 2026-12-23. At the published rate, bitcoin at 2:1 made less than at 1:1 in 2023–26 (+18.2% vs +19.9% a year), with more than twice the worst drop (−46% vs −21%). Menu 11 compares the two on paper.

## Use it
Double-click **`dist\BestBot\BestBot.exe`** for the menu:

| Choice | What it does |
|---|---|
| 1 | Live trade signals sized by your profile. Keep the window open. |
| 2 | The same, plus orders on Capital.com that you confirm one by one. With `"auto_trade": true` in `config/capital.json`, orders go out without asking, within your limits, and each one is sent to your phone (bitcoin and US Tech 100 only; the phone app also trades Ether and XRP since 2026-12-18; the event trades stay alerts) |
| 3 | Paper results of every profile since 2026-12-07 |
| 4 | The backtest report |
| 5 | Your settings and position sizes |
| 6 | Capital.com connection status: positions with their worst-case losses, and today's result against the daily loss limit (reads only) |
| 7–9 | Run the signals in the background on this PC; check on that copy; stop it |
| 10 | Performance by market (US Tech 100, bitcoin): win rate, profit factor, average R:R, maximum drawdown, net P/L, and the execution quality of BestBot's orders |
| 11 | Bitcoin at 1:1 vs 2:1 on paper since 2026-12-07, with Capital.com's overnight fee. Paper only: your live settings don't change. |
| 12 | Paper test since 2026-12-07: 60% volatility-managed index basket + 40% bitcoin trend, both at 1:1. Paper only. |
| 13 | Every strategy that worked (iterations 1–31): the combined backtest, each strategy's target after the close, and paper results since 2026-12-07. See `ALL_STRATEGIES.md`. Paper and research only. |
| 14 | Paper test since 2026-12-15: US Tech 100 brackets out at 15:30 instead of 16:00 (iteration 34's lead). The live exit moves only if, on 2027-12-15, 15:30 made more over the year with no deeper worst drop. It's also a line in the daily summary. Paper only. |
| 15 | Portfolio risk: correlations over 20/60/90 days, exposure and worst cases at today's targets, each market's share of the risk, and the portfolio halt. `BestBot halt-reset` removes a halt. |

**Commands, for shortcuts and servers:** `BestBot.exe alerts | execute | paper | report | settings | capital | performance | leverage | mix | check`. From the source folder, `python bestbot.py <command>` does the same, and `python bestbot.py backtest` re-runs the backtest.

## BESTBOT+ (live since 2026-12-07, your decision)
After the review of every strategy that worked (`ALL_STRATEGIES.md`, menu 13), BestBot runs BESTBOT+:
- **Bitcoin trend:** 45% of the account at 1:1.
- **Ether and XRP:** 7.5% each, on the same trend rule at 1:1. Since 2026-12-18 the phone app places these orders (the PC still only alerts), without a stop-loss and under the same worst-day cap as bitcoin. Each alert gives the size in Capital.com's minimum steps (0.001 ETH, 1 XRP) and what a repeat of the coin's worst day would cost. Since 2027-01-01 both stay in cash while they move like bitcoin: when the results of bitcoin's and ether's rule over the last 180 days have a correlation above 0.70 (`LINK_LIMIT` in `bestbot_core/altcoins.py`).
- **US Tech 100 brackets:** 40% at 5:1, with the **opening-gap filter**. A trade is alerted only when the day's opening gap points its way by more than 0.12%, which keeps about 60% of trades.
- **14-stock holding: built, switched OFF** (`"stocks": 0` in `config/bot.json`, asked for on 2027-01-02). The same money in each of 14 big US stocks, at 1:1, no switching (`bestbot_core/stock_hold.py`). The stocks were picked knowing they had won, so its backtest proves nothing. It needs a phone app that knows these markets, shares at 1:1 with no overnight fee, and far more than $20.
- **US Tech 100 slow holding: built, switched OFF** (`"slow_us": 0` in `config/bot.json`; your choice of 2026-12-24 is up to 40%). It holds the QQQ fund at 1:1 and holds less when prices swing more: 10% divided by the yearly volatility of the last 20 days, at most 1. It decides once a day at 15:30 New York from closes up to the day before.
  - It passed iteration 48: better than plain holding for the risk taken on 4 of 5 other indices. It earns the market's normal rise, doesn't predict prices, and adds loss in a falling market.
  - It is worth it only without an overnight fee, so the phone refuses it unless your leverage for shares is 1:1. It uses only cash the other strategies leave free. The smallest order is 0.01 QQQ (about $7), so at $20 it almost never buys.
  - Before switching it on: phone app 1.10, QQQ tradable on your account, shares at 1:1, and one night held without a fee.

**Backtest, 2010–26** (in-sample, and from before the engine was corrected; see "How good is it?"):
- BESTBOT+: Sharpe 1.59, +29.1% a year, worst drop −19%.
- The previous setup: Sharpe 1.37, +30.1% a year, worst drop −23%.

**Going back:** delete `btc_weight`, `alt_coins` and `us100_gap_filter` from `config/bot.json`. Do it in the exe folder too.

## Bitcoin 1:1 vs 2:1 on paper (menu 11)
**Live since 2026-12-07 (your decision):** balanced with bitcoin at 1:1, set by `"btc_leverage": 1` in `config\bot.json`. The US Tech 100 part is unchanged. Menu 11 (`BestBot.exe leverage`) keeps two paper copies of the balanced profile side by side, from 2026-12-07:
- the profile as the backtest chose it, with bitcoin at 2:1;
- the same with bitcoin at 1:1, which is now live.

Both use Capital.com's published costs: 7.2 bp a side on bitcoin trades, and 0.06164% a night on leveraged bitcoin, none at 1:1.

**What it shows, for each copy:**
- net return after costs and the worst drop;
- overnight fees and trading costs in dollars;
- bitcoin exposure and the margin used;
- each bitcoin trade's result and how much it gave back from its best point;
- position sizes in 0.0001 BTC steps.

Both use the same margin, because Capital.com takes the full value at 1:1 and half at 2:1. 2:1 doubles the exposure and pays the fee on it.

**Your real overnight charges:** menu 10 now lists them on their own, and menu 11 sets them next to the 2:1 paper fees.

**Decision rule** (frozen 2026-12-07, reviewed 2027-06-07 and 2027-12-07): 1:1 stays unless 2:1's extra return is larger than its extra worst drop.

**On Capital.com:**
- The fee exemption also needs Capital.com's leverage setting for cryptocurrencies at 1:1. You change it yourself: the bot never changes account settings, and menu 6 warns when it isn't 1:1.
- A smaller position under the 2:1 setting still pays the fee.
- Check the deal ticket's overnight fee before relying on it.

**Going back to 2:1:** delete the `btc_leverage` line from `config\bot.json`. Do it in the exe folder too, because the exe keeps its own copy. The leverage is your decision; BestBot never changes it.

## Paper: index basket + bitcoin trend (menu 12)
Menu 12 (`BestBot.exe mix`) paper-tests the strongest mix from the multi-market research: 60% volatility-managed index basket + 40% bitcoin trend, both at 1:1.
- **Source:** quant-trend-research iteration 29, `MULTI_MARKET_REPORT.md`.
- **Backtest, 2010–26:** Sharpe 1.34, +16.5% a year, worst drop −21%.
- **2023–26 alone:** +16.5% a year, worst drop −11%.
- **Caution:** the mix was chosen after seeing those results, so the forward paper record is the real test.

**Paper only.** Nothing is traded, and your live settings don't change.

**The frozen rules (2026-12-07):**
- **Index sleeve, 60%:** the 8 index CFDs (US500, US100, US2000, US30, J225, DE40, UK100, EU50). Each is held long at min(1, 15% ÷ its 20-day volatility) ÷ 8, decided at that index's close.
- **Bitcoin sleeve, 40%:** BestBot's bitcoin trend at 1:1.
- **Rebalancing:** both sleeves are reset to 60/40 on the first day of each month.
- **Costs:** Capital.com's spreads.
- **Fingerprint:** the rule code's fingerprint is saved on the first run, and every run says if it changed.

**Data:** Yahoo daily closes. These are price indices (except the DAX), so the paper result misses the dividends a long index CFD receives. It's on the conservative side.

**Reviews:** 2027-06-07 and 2027-12-07. The mix stays a candidate if its paper return is positive and its worst drop is no deeper than −25%.

**To trade it for real (not now):**
- **Account size:** about $2,000+, so that all 8 index CFDs reach Capital.com's minimum sizes. The menu shows the positions for a $2,500 account.
- **Leverage setting:** Capital.com's leverage for indices must be 1:1 for the no-fee rule. That would also hold BestBot's US Tech 100 trades in that account to 1:1.

## Settings
**One configuration (2026-12-23):** `config/bot.json` on the main branch holds the account size, the strategy settings, the market codes and the limits for the hosted bot, the PC and the phone.
- The hosted bot publishes it with the orders. The phone app takes its limits from there and never goes above its own built-in ones.
- The PC compares its copy before opening anything. `BestBot.exe config` shows the differences and `BestBot.exe config --update` takes the shared one.
- When the copies differ, are damaged, or can't be read, nothing new opens. Closing still works.
- `config/capital.json` is about one computer only: demo or real money, and automatic orders or not. A limit written there can only lower the shared one.
- On a Capital.com account smaller than `account_usd` by over 20%, sizes shrink with it, but not below Capital.com's smallest order, which uses the account's leverage (your decision, 2026-12-25). The loss limits are at most a share of the account: 25% a day, 5% per US Tech 100 trade at its stop-loss, and 50% for a repeat of a coin's worst day.
- **Smallest coin orders:** when at least 5 of the 9 rules are long and the target is below Capital.com's smallest order, BestBot buys that order, unless it is over 25% larger than all of the coin's money (since 2026-12-25).

- **`config\bot.json`:**
  - `profile`: `conservative`, `balanced`, `aggressive` or `reference_1x`;
  - `btc_leverage` (optional): replaces the profile's bitcoin leverage. It's `1` since 2026-12-07; delete the line to use the profile's own;
  - `us100_gap_filter` (optional, off): `true` alerts a US Tech 100 trade only when the opening gap points its way by more than 0.12% (iteration 26a's rule; about 60% of trades kept). It's part of BESTBOT+ in `ALL_STRATEGIES.md`;
  - `portfolio_limits` (optional): the portfolio halt's limits, default `{"daily_loss": 0.07, "week_loss": 0.11, "drawdown": 0.19}` (beyond BESTBOT+'s worst backtest day, week and drop). On a breach, entry alerts are marked HALT and `--execute` refuses orders that add risk, until you delete `state/portfolio_halt.json` (on GitHub for the hosted copy) or run `BestBot halt-reset`. Price data that fails the checks of `bestbot_core/data_quality.py` blocks new trades until it's clean;
  - `event_alerts` (optional, on): Fed-day, pre-holiday, month-end and turn-of-the-month trade alerts (`bestbot_core/events.py`, iterations 33-34 and 38; turn of the month is not proven, see the file): buy US indices at the close before a scheduled Fed decision or a market holiday (sell the next day), or for the month's last 3 sessions when they trail Treasuries by more than 2% month to date; alerts only, sized from your US Tech 100 money (when every leg is below Capital.com's minimum, the alert says "no trade at your size" and is not pushed); `false` turns them off;
  - `daily_summary` (optional, on): the hosted copy sends one "BestBot is running" message a day after 21:15 UTC, with the US Tech 100 checks done, the alerts sent and the crypto targets; `false` turns it off;
  - `account_usd`: the money the bot plans with. Position sizes are the account × weight × leverage.
- **`config\capital.json`:**
  - the Capital.com mode, market codes and limits;
  - your own lower limits, if you want any (the shared ones are in `config/bot.json`).

## Real money on Capital.com
**Check, order test and separate real-money settings (off):** `LIVE_EXECUTION.md` (2026-12-23).

1. **Create an API key** in Capital.com (*Settings → API integrations*). Save it as three Windows user environment variables: `CAPITAL_API_KEY`, `CAPITAL_IDENTIFIER` and `CAPITAL_API_PASSWORD`. Never share them.
2. **Find the market codes:** run `BestBot.exe capital --find "US Tech 100"` and `BestBot.exe capital --find Bitcoin`. Put them under `"epics"` in `config\capital.json`.
3. **Set leverage in your Capital.com account** to match your profile. The bot never changes account settings.
4. **Try it on the demo account first.** That's the default `"mode": "demo"`.
5. **Switch on real money.** It needs three switches:
   - `"mode": "live"` in `config\capital.json`;
   - the user environment variable `QTR_ENABLE_LIVE_TRADING` set to `I_ACCEPT_REAL_MONEY_RISK`;
   - choosing menu 2 and typing `I UNDERSTAND THE RISK` each time.

   Every order then waits for your **YES**, unless you add `"auto_trade": true` to `config\capital.json`. An empty file named `KILL` in `state\capital\` blocks every order.
6. **On your phone (2026-12-15):** the Android app in `android/` places the same trades by itself when your PC is off, and checks Capital.com before every order so nothing is placed twice. Setup is in `android/README.md`.

## Hosting
See `HOSTING.md`: your own PC (free, no sign-up), GitHub Actions (what runs now: the public `bestbot` repository, with a relay that starts every check on time around the clock), or a free cloud server. The hosted copy sends the signals to your phone and never trades; it also publishes the orders it would place (`state/trades.json`) for the phone app.
- **On your PC:** menu 7, or `BestBot.exe background`, runs the signals in the background. `status` shows its latest log lines, and `stop` stops it cleanly.
- **One copy at a time:** only one copy runs signals at once. Stop the background copy before using menu 2 for orders.

## Live-trading safeguards
All of these are set in `config\capital.json`. Menu 5 shows the current values.

| What | How it works | Setting (default) |
|---|---|---|
| **Strategy health** | Once a day, with the Discord summary: each live strategy's drop since 2026-12-07 (at 1:1) against the worst drop of its whole backtest (bitcoin trend −37%, ether + XRP trend −31%, US Tech 100 brackets with the gap filter −7%). The first time one goes past it, Discord gets a warning. `python -m bestbot_core.health` prints the table. | — |
| **Slippage tracking** | Each order row in `logs\capital\orders.jsonl` records: <ul><li>the bid and offer just before sending, and the requested price (offer to buy, bid to sell);</li><li>the fill price and the slippage in points, basis points and dollars (positive = worse);</li><li>the spread;</li><li>the decision, sent and broker times;</li><li>the execution time in milliseconds.</li></ul> Menu 10 sums it up per market. | — |
| **Worst-case loss per trade** | <ul><li>A trade may lose at most this at its stop-loss, counting the stop distance, the spread, a slippage allowance and the conversion fee. Above it, the size is cut, or the trade skipped if even the minimum doesn't fit.</li><li>After each fill, the stop actually set on the position is read back and checked. A missing stop, or one above the limit, is reported and the position offered for closing.</li><li>The alerts give the same worst case for the size they state and say "skip" above your limit.</li></ul> | `max_trade_risk_usd` ($0.50); `stop_slippage_bp` (5); `fx_fee_pct` (0) |
| **Bitcoin's worst case** | The trend rule has no stop-loss, so its loss can't be capped exactly. The whole bitcoin position, after each order, must stay under this limit if bitcoin repeated its worst day: −39% from the previous close on 12 March 2020. At $20 on the balanced profile that's about $8–9. | `max_btc_stress_loss_usd` ($10); `btc_stress_drop_pct` (39) |
| **Daily loss stop** | <ul><li>Today's result since 00:00 UTC, in your account's currency, is the equity change since BestBot's first look today. It's saved, so restarts don't reset it, and corrected with Capital.com's transaction history: earlier trades count, deposits don't.</li><li>Once the loss reaches the limit, nothing adds risk until 00:00 UTC; exits still go through. It's announced once, on your phone too if `QTR_WEBHOOK_URL` is set.</li><li>The hosted alerts do the same with the alerted US Tech 100 trades (model prices): after the day's alerted trades have lost the limit, no more are alerted that day.</li></ul> | `daily_loss_stop` (5; 0 turns it off) |
| **Performance by market** | Menu 10, for US Tech 100, bitcoin, ether and XRP separately: <ul><li>win rate, profit factor, average R:R (average gain ÷ average loss), maximum drawdown and net P/L;</li><li>three views: your Capital.com trades (from its transaction history, including trades you place by hand from the alerts), the alerted trades since 2026-12-07 (with the opening-gap filter when it's on), and the backtest reference (US Tech 100 and bitcoin);</li><li>US Tech 100, day by day: the alerts' result next to yours, the alerts you didn't trade and your trades without an alert;</li><li>`python bestbot.py performance --orders <file>` reads the phone app's order log ("Share the order log" in the app): its slippage and speed, and BestBot's own trades apart from the ones you placed by hand.</li></ul> | — |

**What these can't do:**
- **Stops can slip:** a stop can fill beyond its level in a gap. Only a guaranteed stop caps the loss exactly, and BestBot doesn't use one.
- **Trades you place by hand:** BestBot can't check them before you place them. Their results show in menu 10, and their stops in menu 6.
- **The hosted copy can't see your account.** Its daily stop uses model prices.

## Protections from the research
- **Spread filter:** no new position opens when the spread is wider than `max_spread_bp` in `config\bot.json`: 3 bp for US Tech 100, 50 bp for bitcoin and ether, 75 bp for XRP (its usual spread is 50 bp). US Tech 100 intraday momentum breaks even at about 4.4 bp. Exits are never blocked.
- **Minimum-step sizes:** the alerts give each trade in Capital.com's minimum steps (0.001 US Tech 100 contract, 0.0001 BTC). US Tech 100 alerts say "skip" when your size is below one step. Bitcoin, Ether and XRP alerts give the total to hold; below one step they say "hold none (sell any you have)", which is also right after a SELL.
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
- **`research\iteration_47\`, `research\iteration_48\`:** the newest execution and data tests, with their plans, results and reports.
- **`logs\decisions\`:** every decision with its exact inputs and the time of each stage. `replay()` in `bestbot_core\decisions.py` recalculates a saved US Tech 100 decision.
- **Rebuild the exe** after code changes with `..\quant-trend-research\.venv\Scripts\python tools\build_exe.py`.
