# Iteration 48, engineering: execution, live system and deployment (24 December 2026)

Covers sections 2, 8 and 9 of the brief, and the code, tests and limits of section 11. Results of different kinds (real ticks, simulation, demo broker) are never added together. Latency is given as median, p95 and worst.

## 1. In short
- **BestBot's order path now works on Capital.com itself.** The demo test passed all 15 steps. Before today it had only run against a simulated broker.
- **Being faster is not a proven gain.** Tests on real ticks don't show that deciding 3 or 5 seconds early beats deciding after 20 seconds. The reason to deploy the on-time version is reliability and the faults it fixes.
- **One validated addition is built and switched off:** the slow QQQ holding. It waits for proof on the real account that it costs no overnight fee.
- **The new version is live since 24 December, 17:38 UTC**, with Islam's yes. A hosted run has used it (section 8). Its first real US Tech 100 check is Monday 28 December, 15:00 UTC.
- **The largest cost found is a setting, not code:** crypto held at more than 1:1 pays about 22.5% a year overnight. Measured by the research thread since 2023, that cuts the coins' gain from 12.5% to 7.7% a year.

## 2. What was wrong, and what changed
| Fault | Effect | Now |
|---|---|---|
| The hosted run starts 5 minutes after each half hour | US Tech 100 signals published 381 s late (median), 412 p95, 437 worst, 72 checks | A run starts early and waits for the finished bar: 4.8 to 5.0 s to the decision in the trial of 23 December (4 of 6 checks); 12 to 16 s is more likely when Yahoo is slower, as on 24 December (section 3). A clock fault stopped the other 2 and is fixed: 240 of 240 readings accepted. |
| Yahoo's previous close can be missing the next morning | The live version reads it as "no gap" and opens nothing that day, without a word (23 December) | The close comes from that day's minutes, or the check waits |
| Making a position smaller on a full account | The bot closed all of it, then refused to buy the rest back, because it ignored the cash the close frees | It counts that cash. Found while building the QQQ holding, reproduced by a test that fails on the old code. |
| Ctrl+V in a hidden Windows console field | Types an invisible character. Capital.com answers "Bad Request", which looks like a bad key. Two demo tries were lost to it. | A normal window asks for the details |
| The decision log had no time for when the program started, each price request or the end of the calculation | A late decision couldn't be explained | Logged with every decision, with the exact prices used |
| Costs were assumed, never compared with fills | No way to see where costs eat the profit | `python bestbot.py performance` and `bestbot_core/telemetry.py` show cost a side by market, strategy and New York hour, next to the backtest's assumption |

## 3. Can execution happen on time?
### Decide before the half hour, or just after it
Written down before the run (`02_before_the_bar.py`), on real bid and ask ticks: 786 sessions from 2023 to 2026, 930 from 2019 to 2022. The comparison is with a decision 20 s after the half hour, in basis points of the price per session.

| Decision | Difference 2023-26 | 95% range | p (Holm) | Verdict |
|---|---|---|---|---|
| 5 s before | +0.51 | -0.32 to +1.32 | 0.45 | Not proven |
| 3 s after | -0.09 | -0.56 to +0.37 | 0.69 | Not proven |

For context only (not tests): 5 s before was also better in 2019-22, at 9.14 against 8.15 bp a trade. The Sharpe ratios for 2023-26 move between 0.49 and 0.91 with no order by time: 10 s before 0.91, 5 s before 0.78, at the half hour 0.84, 1 s after 0.56, 3 s after 0.50, 20 s after 0.54, 381 s after 0.49. A decision 5 s early uses an unfinished bar and differs from the final one in 51 of 18,876 checks.

**Conclusion:** deciding a few seconds early is promising and unproven, so it isn't built. A streaming price feed that reacts within a second has no measured benefit.

### A program that never stops, or scheduled runs
Measured on 24 December in programs that ran without stopping and read Yahoo every 2 seconds (`01_bar_timing.py`), after each finished minute:

| Machine | Minutes | Bar first seen (median / p95 / worst) | Bar final (median / p95 / worst) | Later changes |
|---|---|---|---|---|
| GitHub | 60 | 10.1 / 12.2 / 14.2 s | 12.2 / 14.2 / 16.2 s | 0 |
| Another cloud machine | 13 | 11.5 / 11.8 / 12.1 s | 13.7 / 14.0 / 14.4 s | 0 |

"Final" means the same values in two reads in a row. No request was refused. A third run on the PC also saw no later change in 69 minutes, but the PC's clock was about 9 s slow, so its times aren't used.

**Conclusion:** the wait is for Yahoo, not for the machine. A program that never stops gets the same bar at the same moment as a scheduled run that starts early and waits, which is what is live now. So no server is needed, and scheduled runs stay. The PC's slow clock is also a reason not to make decisions there.

### Another timeframe
The slow QQQ holding decides once a day and its test already trades a full day late, so timing doesn't matter to it.

## 4. Decision to order: measured on Capital.com's demo server
24 December, 17:33 to 17:35 UTC, the smallest sizes, practice money. All 15 steps passed.

| Order | Send to confirmation | Slippage | Spread |
|---|---|---|---|
| US100 buy | 564 ms | 0.00 bp | 0.64 bp |
| US100 close | 514 ms | 0.11 bp | 0.64 bp |
| US100 close (after a lost answer) | 510 ms | -0.07 bp | 0.64 bp |
| BTCUSD buy | 546 ms | -0.01 bp | 10.08 bp |
| BTCUSD close | 606 ms | 0.26 bp | 10.08 bp |

- Median 546 ms, worst 606 ms. Five orders are too few for a p95.
- The stop-loss and take-profit were read back from the broker at the right levels.
- The same order sent again opened nothing. After a restart the position was found.
- An answer lost on purpose blocked new orders, was looked up, and wasn't sent twice.
- Orders that are too small are reported as refused, never as trades.
- Nothing was left open.

Half the spread plus slippage is about 0.3 to 0.4 bp a side on US100 (the backtest assumes 1.0) and about 5 bp on bitcoin (assumes 10). **This doesn't yet say the backtest is too careful:** it is five demo fills on a quiet half day, and demo fills can be better than real ones.

**Spreads on the real server** (read once on 24 December, no orders): US100's full spread over 60 sessions and 23,422 minutes is 0.65 bp, 95% of minutes under 0.69, worst 1.5. That is about 0.33 bp a side before slippage, against 1.0 assumed. One reading each on a holiday: bitcoin 10.1 bp, ether 11.2, XRP 50.0, QQQ 6.3.

**Where costs destroy the profit:**
- The fast US Tech 100 rule has nothing left at about 2 bp a side in total (research section).
- XRP costs about 25 bp a side, five times bitcoin.
- Above 1:1 leverage, the overnight fee on crypto costs more than every spread together.

## 5. Data
- **Same input, same decision:** 156 of 156 hosted decisions reproduce from their log.
- **Revised bars:** 56 of 6,630 minute closes changed later, by 2.06 bp at worst. No decision changed.
- **Best source for the signal:** QQQ minutes agree with an independent source on 98.1% of checks, the index itself on 94.8% (412 sessions). QQQ stays.
- **Missing data:** the previous close was missing on 1 of 14 saved sessions.
- **Capital.com's own prices** were read once with Islam's new key: 7,874 markets, 60 sessions of US100 minutes, 30 days of coin minutes around their daily order, and three years of oil in 15-minute bars. The files are in the private research repository.

## 6. The slow QQQ holding
Built in `bestbot_core/slow_us.py`, `phone/follower.py` (app 1.10) and `bot/capital_com.py`. **Off: `"slow_us": 0`.** Islam chose up to 40% on 24 December, once the account confirms there is no fee.

- **Rule:** hold QQQ at 1:1. Size is 10% divided by the yearly volatility of the last 20 days, at most 1, times 40% of the account. Decided at 15:30 New York from closes up to the day before.
- **Checked against the research code:** the same size on all 2,974 days (largest difference 3e-14).
- **On the phone:** it refuses the order if the account's leverage for shares isn't 1:1, and buys only with cash left after the margin of a US Tech 100 trade.
- **Different from the test:** orders under $5 are skipped, and a smaller size closes everything and buys the rest back. In a check of this holding alone, that moved the yearly result by +0.3 to +1.0 points at $50 and $100, about 0 at $250, and -0.6 to -0.7 at $1,000. The gain at small sizes is luck from rounding, not a better strategy.
- **Not built:** nothing changes on the 3 half days a year, and the portfolio halt's model returns don't include this holding yet.
- **Checked on the real account:** QQQ is tradable from 0.01 (about $6.80) and its spread is 6.2 to 6.3 bp (the test assumed 6.4 for a round trip).
- **Before switching it on:** leverage for shares at 1:1, and one night held without a fee.

## 7. Tests
- GitHub ran the whole suite on the merged version: passed. Cloud: 317 passed, 9 skipped (files or a screen that only the PC has). PC: 45 of 45 for the new parts, the window included.
- New: 9 tests for the QQQ holding (sizes, off by default, one order a day, half days, leverage, short cash, too late, a cut on a full account) and 1 for the window.
- The phone app 1.10 is built and signed with the same key as 1.9. It has never run on a phone.

## 8. Deployed and verified
| Step | Evidence |
|---|---|
| Approved | Islam chose "Yes, put it live" on 24 December at 17:37 UTC |
| Merged | Pull request 9, 17:38 UTC, merge commit `0cf3896`. The code on main equals the tested version. |
| Tests on main | GitHub's Tests run on `0cf3896`: passed |
| A hosted run uses it | Run 51638974016, 17:56 UTC, on `0cf3896`, in the new on-time mode. It found no check to do, which is right on a half day. |
| Configuration published for the phone | `state/trades.json`, 17:57 UTC: revision 46, fingerprint `2d458b8c9141` |

**Live settings changed: none in size, risk, limits or leverage.** Merging also turned on two things Islam had decided on 18 December: US Tech 100 trades close at 15:30 New York, and ether and XRP orders reach the phone.

**Still to see:** the first real on-time check (Monday 28 December, 15:00 UTC) and phone app 1.10 on Islam's phone.

## 9. Limits
- No real-money order has been sent by the new code. Real fills, partial fills and orders at a busy half hour are unmeasured.
- The live on-time run has started correctly once, but hasn't yet decided a real check.
- Bar timing was measured on a quiet half day only.
- Deciding early is promising but unproven. It needs a new test with other data, not a second look at the same ticks.
- At $20 most of the plan can't be held: rounding down to the smallest order decides more than any change here.
