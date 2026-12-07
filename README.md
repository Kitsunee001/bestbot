# BestBot

*Built 2026-12-07 from everything the research project learned (`LEARNINGS.md`). Both strategies are
**unvalidated**: their paper tests started on 2026-12-07. BestBot never places a real-money order without your typed
YES and three separate switches. This is research, not investment advice.*

## What it trades
- **Bitcoin long-only trend:** after each daily close, it holds the share of 9 trend rules that point up.
- **US Tech 100 intraday momentum:** long, short or flat at 30-minute checks during US hours, with an optional 1-sigma protective stop. It closes everything before 16:00 New York, so there's no overnight fee.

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
| 6 | Capital.com connection status (reads only) |

**Commands, for shortcuts and servers:** `BestBot.exe alerts | execute | paper | report | settings | capital | check`. From the source folder, `python bestbot.py <command>` does the same, and `python bestbot.py backtest` re-runs the backtest.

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
- **`bot\`, `qtr\`, `research\`:** unchanged copies of the tested code from the research project (2026-12-07). `tests\` checks that BestBot reproduces the research results exactly at 1:1.
- **`data\`:** the data snapshots and saved minute bars.
- **`results\`:** the backtest results and the experiment log.
- **`deploy\`:** the server files.
- **Rebuild the exe** after code changes with `..\quant-trend-research\.venv\Scripts\python tools\build_exe.py`.
