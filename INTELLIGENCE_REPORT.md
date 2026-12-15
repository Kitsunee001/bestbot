# BestBot "intelligence engine" brief: what was built, tested and found (2026-12-14)

The brief asked for an intelligence layer, portfolio risk management, execution monitoring, data protection,
reconciliation, adaptive sizing, cross-asset research and a dashboard. I audited the code first. Much of it already
existed; the rest was sized to what protects this account: about $20, traded by hand from alerts. No order has
ever gone through BestBot's executor: `logs/capital/` holds no order records. This is research, not investment
advice.

## A. Audit: what already existed (verified in the code)
| Brief part | Already in BestBot | Where |
|---|---|---|
| Human approval for real money | Every order needs a typed YES, unless the user turns on `auto_trade` (2026-12-15); hosted copies can't place orders | `bot/capital_com.py`, `bestbot_core/live.py` |
| No blind retry after an uncertain result (9) | A timeout or missing confirmation writes `state/capital/UNCONFIRMED` and blocks every order until you check | `Executor._send` |
| Idempotent orders, restart recovery (9) | Orders move positions to a target computed from the broker's actual positions, read each time | `Executor.target`, `holdings` |
| Stop-loss verification (9) | Read back from `GET /positions/{dealId}` after each fill; missing or over the limit offers a close | `Executor._verify_stop` |
| Execution records (4) | Bid/offer before sending, requested price, fill, slippage, spread, latency, broker time | `logs/capital/orders.jsonl` |
| Cost vs edge (4) | Spread filter per market (US Tech 100 breaks even near 4.4 bp, limit 3 bp) | `config/bot.json` `max_spread_bp` |
| Per-trade risk caps, minimum sizes (7) | `max_trade_risk_usd`, bitcoin worst-day cap, sizes in minimum steps, never rounded up | `capital_com.py`, `live.py` |
| Daily loss stop (3D) | Blocks only risk-adding orders; alert-side stop for the brackets | `capital_com.py`, `brackets.py` |
| Strategy health (6) | Drop since 7 Dec vs each strategy's worst backtest drop, daily line + Discord warning | `bestbot_core/health.py` |
| Hosting reliability (11) | Relay with wait timers (on-time checks verified), PC timer backup, failure alerts, tests CI, pinned versions, secret scanning | `.github/workflows/`, `tools/` |
| Data fallback (5) | Coinbase fills missing crypto days; the minute feed converts to New York time and drops bars outside the session | `backup_prices.py`, `bot/p0.py` |

## B. What I added (all signals and live settings unchanged)
1. **Data-quality gate** (`bestbot_core/data_quality.py`). Before each US Tech 100 check and each daily crypto target,
   the prices are checked. Every threshold sits beyond anything seen in clean data:
   - Minute bars: a 1-minute move above 3% (the largest in clean 2010–2026 Nasdaq data was 2.94%), a move from the
     open above 15%, an opening gap above 10%, more than 20 unchanged minutes in a row (missing data), and zero or
     inconsistent prices.
   - Crypto: a daily move above 60%, or Yahoo's close more than 2% from Coinbase's on a complete day. They agreed
     within 0.07% on every day checked.

   Bad data means no new trade from that pass, one Discord warning per market per day, and a retry on the next run.
   Positions keep their resting stop-loss and take-profit.
2. **Portfolio risk and halt** (`bestbot_core/portfolio_risk.py`, menu 15 / `BestBot risk`).
   - **The report:** 20/60/90-day correlations, money and worst cases at today's targets, and each market's share
     of the risk.
   - **The model portfolio's result:** day, 7 days and drop from the peak. It's a daily-summary line.
   - **The halt:** it fires beyond BESTBOT+'s worst backtest day, 7 days or drop (−6.7% / −10.9% / −18.9%; limits
     7% / 11% / 19%, configurable).
     - Entry alerts get a "HALT, don't take" title; exits are untouched.
     - `--execute` refuses risk-adding orders; exits go through.
     - Discord gets one message, and the reason is saved in `state/portfolio_halt.json`.
     - Only you can remove it: delete the file, or run `BestBot halt-reset`.
     - It halts once per breach and re-arms after recovery.
3. **Take-profit read-back** (`Executor._verify_stop`): checked like the stop-loss. A missing take-profit, or one
   more than 5% of its distance off, prints and pings your phone with the level to set.
4. **State integrity and run records:** `save_state` writes a temporary file and swaps it in, so a crash never
   leaves half a state file. Each hosted run appends `logs/runs.jsonl` with the run id, start, end, checks done,
   last bitcoin bar, alerts sent, halt and error.

How they fit: the existing strategy passes make the signals. Around them:
- the data gate decides whether a pass may look for an entry;
- the halt marks entries and blocks risk-adding orders;
- the executor keeps its per-trade caps, spread filter, daily stop and typed YES.

### Pushed back on, and why
- **Web dashboard (part 10): not built.** It would put your account data online and need a login system, and you
  already get a daily Discord summary and menus 10–15. If you still want one, the safe version is a read-only HTML
  file generated on your PC.
- **Slippage and spread intelligence (part 4):** there is no data to analyse. Your trades are by hand, so no fills
  are recorded, and the hosted copy has no Capital.com login to sample spreads. The executor already records all of
  it the day you use `--execute`.
- **Partial fills (part 9):** Capital.com market orders fill whole or are rejected. Rejections are already handled.
- **Strategy-health statistics on trades (part 6):** with one week of live data, win rate and profit factor are
  noise. The existing drop-vs-worst-backtest check is the meaningful early warning; trade statistics can come after
  about 30 trades.
- **A seven-layer architecture:** built as three small gates in front of the existing code, not a framework.

## C. Tests
- **Locally:** 138 run, 138 passed, 0 failed, 0 skipped (10 new tests).
- **GitHub (commit 567ca69):** 130 passed, 8 skipped, 0 failed. The skipped ones need the licensed Nasdaq minute
  panel, which is on the PC only.
- **Failure scenarios tested with a fake broker:**
  - a missing take-profit, a wrong one, and one that can't be read back;
  - the halt blocking a risk-adding order while the exit goes through;
  - bad ticks, frozen minutes, a high below the low, impossible gaps;
  - a Coinbase/Yahoo mismatch;
  - warnings sent once per day, and the halt firing once and re-arming;
  - installing the guards twice without stacking.

  The existing tests already cover timeouts (UNCONFIRMED), missing stops and the daily loss stop.
- **Dry run:** a full hosted pass with a throwaway state folder and no webhook. Every pass ran, the daily summary
  showed the portfolio and paper-test lines, and the run record was written.
- **No real orders** were placed. Every broker test uses the fake broker, and the dry run had no credentials.

## D. Research (pre-registered: `quant-trend-research/research/it35/PREREG.md`; 4 counted trials, 503 → 507)
All four families were judged as changes to live: the pick must beat live in 2019–22 and 2023–26, significantly,
after Holm correction.

| Family | Hypothesis | Pick (training) | Sharpe 2010-18 / 19-22 / 23-26 | Live | p (Holm) | Verdict |
|---|---|---|---|---|---|---|
| S adaptive sizing (9 methods) | De-risking in high volatility, high correlation or drawdowns improves risk-adjusted returns | portfolio vol target 25% | 1.59 / 1.99 / 1.24 | 1.58 / 1.97 / 1.24 | 0.46 (1.0) | REJECT |
| XA Treasury information (9) | Rising yields hurt Nasdaq longs | skip longs after IEF −0.5% | 1.10 / 1.29 / 0.69 | 1.09 / 1.37 / 0.75 | 0.86 (1.0) | REJECT |
| XB cross-asset volatility (6) | Bitcoin, gold or bond stress predicts Nasdaq intraday trend quality | no filter is best in training | — | 1.09 / 1.37 / 0.75 | — | REJECT |
| XC bitcoin overnight (2) | Bitcoin's overnight move carries risk appetite into the Nasdaq open | no filter is best in training | — | same | — | REJECT |

- **Sizing detail** (full period, the live model daily-rebalanced):
  - live Sharpe 1.61, 95% interval 1.08–2.12, +31% a year, worst −19%, Sortino 2.07, Calmar 1.68;
  - the volatility targets cut return (+17–30%) for a drawdown of −15% to −19%;
  - the per-sleeve target cut it to +14% (worst −13%);
  - halving after a drawdown made no clear difference.

  The chance of halving the account within 3 years was 0% for every method (block bootstrap). Verdict: keep fixed
  sizing.
- **Closing behaviour (part 8D)** wasn't re-tested. Iteration 34 ran 101 exit variants, and "flat at 15:30" has
  been on paper since 15 December.
- **Small-account feasibility** (the brief's 0.25–2% risk per trade), at today's prices with BestBot's own risk
  functions:

| Account | Risk % | US Tech 100 bracket (smallest $26.47, ~$0.13 at a 1σ stop) | Bitcoin (smallest $4.76, $1.88 on a worst day) | Event trades |
|---|---|---|---|---|
| $20 | 0.25–0.5% | skip | skip | skip |
| $20 | 1–2% | 1–3 × 0.001 | skip | skip |
| $100 | 1–2% | 7–15 × 0.001 | skip below 2% | Fed day ok; month-end from 1.5% |
| $500 | 0.5–2% | 18–75 × 0.001 | 1–5 × 0.0001 | ok |

  Under a strict 2% rule, bitcoin needs about $94. Your live setting holds bitcoin at $20 on its own worst-day cap
  ($10), which is about 9% of the account on a repeat of 12 March 2020. Nothing was changed: adaptive sizing failed
  validation, and the profile is your decision.

## E. Deployment
- **Changed files (BestBot, commit 567ca69):**
  - new: `bestbot_core/data_quality.py`, `bestbot_core/portfolio_risk.py`, `tests/test_data_quality.py`,
    `tests/test_portfolio_risk.py`;
  - changed: `bestbot_core/live.py` (installs the gate, the halt marker and run records), `daily_summary.py`
    (portfolio line), `bot/alerts.py` (`save_state` writes atomically), `bot/capital_com.py` (take-profit check,
    halt check), `bestbot.py` (menu 15, `risk`, `halt-reset`), `tests/test_safeguards.py`, `README.md`.
- **Untouched:** strategy rules and signals, `config/bot.json`, `config/capital.json`, `config/profiles.json`, the
  frozen paper tests (crypto tracker, variant, P0, mix, leverage, 15:30) and their fingerprints, the workflows.
- **Hosted system:** updated by the push; the next scheduled run uses it.
- **Executable:** BestBot.exe needs a rebuild for menu 15 and the executor changes
  (`tools/build_exe.py`, research venv). The hosted copy doesn't need it.
- **Manual steps:** none. Optionally, add `"portfolio_limits"` to `config/bot.json` to change the halt limits.
- **Revert:** `git revert 567ca69`. A halt can also be cleared by deleting `state/portfolio_halt.json`.

## F. After the first live runs (2026-12-15): bugs found on real data, all fixed
The replays used saved sessions. The first hosted runs met data the replays didn't have:
- **False crypto data warnings (567f3d3).**
  - The bug: at the 00:25 UTC check, Yahoo's daily file always lacks the day before, and the Coinbase backup fills it. The gate re-read Yahoo's raw file without that fill. So it compared Yahoo's close from two days back with Coinbase's close for yesterday.
  - The effect: after Monday's 4-6% drop it blocked the bitcoin, ether and XRP passes. It would have done so on any night with a move over 2%. The blocked signals were all "no change, hold 0%".
  - The fix: the gate now checks the close the target actually used. A hosted run confirmed it.
- **Month-end alert never firing (c611351).**
  - The bug: Yahoo returned IEF's 2026-12-14 row without prices. A NaN month-to-date return never compares below -2%, so the check would have recorded "no trade this month".
  - Why it matters now: December is live, with US 500 at -4.2% and US Tech 100 at -3.2% against IEF to the 11 December close.
  - The fix: rows without prices are dropped, so a missing close makes the next check retry.
- **A last day without a price passed the crypto gate (19dc924).** The coin targets fill missing prices with 0, so an empty last row would read as a crash and could send a false SELL. The gate now flags it.
- **"BUY" alerts that meant "nothing to buy" (bc4a424).** At $40 of US Tech 100 money, every Fed-day, pre-holiday and month-end leg is below Capital.com's minimum. These alerts now say "no trade at your size", aren't pushed, and send no exit reminder, so nothing invites rounding up.
- **Crypto SELL alerts that said "skip it" (found by simulating a trend flip, since no crypto trade has fired yet).** With $9 of bitcoin money, a fall from 100% to 44% wants $4, less than one 0.0001 BTC step, so the model holds none. The alert said "skip it", which reads as "keep your bitcoin". Bitcoin, Ether and XRP alerts now say "hold none (sell any you have)" and give every size as the total to hold. A BUY that rounds to nothing is titled "no trade at your size".
- **The executor never sold a single bitcoin step (found while adding `auto_trade`).** Its $5 rebalance band is bigger than one 0.0001 BTC step ($4.57), so a target of $4 kept the step until all 9 trend rules turned short. A target below one step now means no position, as the alerts say.
- **The phone kept old login details (found when the first phone login failed).** Saving details while automatic trading was on stopped and restarted the app's service. The old trading thread missed the brief stop signal and kept running with the old details, beside a new one. Two threads could also have traded the same signal. Each start now ends the old thread, and the new one waits for it. The login error also pointed phone users to the PC's environment variables and hid Capital.com's reason. It now shows Capital.com's error code, and after a refusal the phone waits 5 minutes, because Capital.com allows 20 logins per 5 minutes per key.
- **Checked and fine:**
  - The holiday stretch: the 24 December exit at 12:30-13:00 New York (early close), then 28-31 December and 14-15 January.
  - The paper tests, which skip early closes.
  - The relay's punctuality: median start 0.5 minutes after each slot since 9 December.
  - The 2027 Fed dates, read verbatim from federalreserve.gov.
