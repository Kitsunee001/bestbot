# Iteration 47, engineering: audit, execution speed and data accuracy

24 December 2026. Parts 1, 2, 3 and 7. Code: [pull request 9](https://github.com/Kitsunee001/bestbot/pull/9), branch `claude/latency-and-safety`. **None of it is live until you merge it.** No order was sent and no trading setting changed.

## Result

- **The delay is real and still live:** signals are published 381 s after the half hour (median), 412 s (95th percentile), 437 s (worst). Pull request 9 brought that to 6.4 to 8.6 s in 4 trial checks on GitHub.
- **Faster doesn't clearly earn more.** In a direct test on 376 real-tick trades since 2023, 20 s earned 0.2 bp a trade more than 6 minutes, with a 95% range of -3.2 to +3.4.
- **Iteration 42 was wrong about the data.** Yahoo's later changes altered none of 156 decisions. Iteration 42 had recalculated them with a different exit rule from the live one.
- **The choice of price source matters more.** QQQ (used live) and the Nasdaq-100 index give a different signal on 4.4% of checks. QQQ matches the backtest's prices better (98.1% of checks against 94.8%), so it stays.

## Iteration 42's problems, checked again

| Problem | Live version today | Pull request 9 | Impact |
|---|---|---|---|
| Checks about 6 minutes late | **Still there** | Fixed in the trial, not yet live | 0.2 bp a trade since 2023, too small to mean anything |
| "Edge strongest in 10 to 20 s, gone after 60 s" | Not true for the live rule | Same | On ticks: 2.6 bp at 20 s, 3.0 bp at 60 s, 2.6 bp at 120 s. About 2 bp goes in the first second and can't be recovered |
| Yahoo's data gives other decisions later | **Never a data fault** | Explanation corrected in the code | 0 of 156 checks differ with the live rule. With iteration 42's rule, 22 differ |
| Missing signals | **Still there:** if Yahoo has no closing price for the day before, the gap reads as zero and no US Tech 100 trade can open | Fixed: uses that day's minutes, or waits | Found on 1 of the 14 saved sessions checked (23 December). No trade was missed that day |
| No record of what the bot saw | **Still there** | Fixed: exact inputs saved with each decision, and one command recalculates it | All saved decisions checked so far recalculate exactly |

The three "missed trades" iteration 42 listed came from the opening-gap filter and the stop and target, which its recalculation left out.

## Execution speed

### What each stage takes
Seconds, measured on GitHub. Today's column has 72 checks from 15 to 22 December.

| Stage | Today: median / 95% / worst | Pull request 9 |
|---|---|---|
| Waiting for the run to start | 346 / 380 / 389 | 0. It starts 4 minutes before the half hour |
| GitHub's queue | 7 / 23 / 27 | 0. Done before the half hour |
| Installing Python | 20 / 27 / 29 | 0. Done before the half hour |
| Prices and decision | 4 / 6 / 7 | 5.0 to 5.2, mostly waiting for a finished candle |
| Saving the signal | 2 / 3 / 4 | 1.2 to 3.4 |
| **Published** | **381 / 412 / 437** | **6.4 to 8.6 (4 checks)** |
| Phone sees it | Not measured | 0 to 6, by design |
| Questions to Capital.com, then the order | Not measured | About 2.7, simulated broker |
| Broker's answer and fill | **Never measured** | **Never measured** |

### Ways to go faster, tried on 12 of GitHub's machines

| Idea | Measured | Decision |
|---|---|---|
| Start before the half hour and wait | 381 s becomes 6 to 9 s | **Kept** |
| GitHub's own schedule | Hours late for this account | Rejected |
| Several short runs | Each needs 5 to 17 s in the queue and 11 to 18 s to install, after the half hour | Rejected: slower than one early run |
| Start 8 or 12 minutes early instead of 4 | All 132 starts since 9 December were at most 91 s late, so 4 minutes was enough each time | Not needed |
| Load past prices before the half hour | 0.25 s becomes 0.014 s | **Kept**, already in pull request 9 |
| Read all prices at the same time | 0.23 s against 0.25 s | Rejected: saves 0.03 s |
| Ask Yahoo directly, without its library | 0.030 s against 0.014 s | Rejected: slower |
| Keep a ready-made Python | 1 to 3 s against 12 to 20 s | Not used: with an early start it saves nothing after the half hour. It would only help the 6-minute backup |
| Log in to Capital.com in advance | About 2 s, simulated broker | Not used: ticks show no gain from 2 s |

One of 177 earlier starts, counted over all days and hours, was 589 s late. Then the 6-minute run still decides.

**The clock fault is fixed.** In the trial, 2 of 6 checks were refused because the machine's clock looked wrong. The corrected check accepted 240 of 240 readings on 12 machines, with at most 0.85 s of difference.

### Times now recorded
| Moment | Where |
|---|---|
| Planned check time | Decision log |
| Program start | Decision log, **new**. GitHub's page for that run has its creation time |
| Each price request: start and length | Decision log, **new** |
| Decision finished | Decision log, **new**, to the millisecond |
| Published, seen by the phone | Order log |
| Order sent, broker's answer, fill | Order log |

### Does faster execution earn more?
**Not proven.** The same trades on real ticks, entered at each delay and at today's 381 s. The plan was written before the run. Extra profit a trade in bp, at 1 bp a side, with the 95% range:

| Entry | 2019-22 (437 trades) | 2023-26 (376 trades) |
|---|---|---|
| 5 s | +2.0 (-0.7 to +4.5) | +0.3 (-3.2 to +3.6) |
| 10 s | +2.7 (-0.3 to +5.7) | +0.2 (-2.9 to +3.4) |
| **20 s (the main test)** | +2.3 (-0.6 to +5.3) | **+0.2 (-3.2 to +3.4)** |
| 30 s | +1.9 (-1.2 to +4.7) | -0.2 (-3.5 to +3.1) |
| 60 s | +2.7 (+0.1 to +5.1) | +0.6 (-2.2 to +3.4) |

- With the spread seen in the ticks instead of 1 bp a side, 20 s is 0.1 bp worse since 2023.
- By year, 20 s ranged from 7.0 bp worse (2023) to 5.2 bp better (2022).
- So being on time is worth having because it is closer to what was tested, **not because it is known to add profit.**

## Data accuracy

### Does Yahoo change its prices afterwards?
17 sessions, 6,630 minutes, saved each evening and read again on 24 December:

- 56 closing prices changed (0.8%). Two moved by more than 1 bp, and the worst by 2.06 bp.
- No minute was missing. 3 of 204 check candles changed.
- **No decision changed.**
- Previous close from the daily price or from the last minute: usually 1.2 bp apart, 26 bp at most, and none of 216 decisions changed.

### Does another source give other signals?

| Compared with QQQ | Period | Checks that differ |
|---|---|---|
| Nasdaq-100 index | 18 sessions, full live rule | 15 of 216, on 5 days |
| Nasdaq-100 future | 18 sessions, full live rule | 25 of 216, on 5 days |
| Nasdaq-100 index | 478 sessions, signal only, 6 checks a day | 126 of 2,868 (4.4%), on 76 days |

Over those 478 sessions, the first signal of each day held until 15:30 earned 1.4 bp a day with QQQ and 2.1 bp with the index. The difference is 0.7 bp, with a 95% range of -1.4 to +3.0, so **neither is shown to earn more.**

**Which one matches the backtest?** The backtest uses HistData prices. Over 412 sessions to 13 November 2026, QQQ gave the same signal as HistData on 98.1% of 2,472 checks and the index on 94.8%. Where only one matched, it was QQQ 95 times and the index 15 times (p below 0.00001). So the live source stays QQQ, and about 1 check in 50 still differs from the backtest.

### Recalculating a decision
`replay()` in `bestbot_core/decisions.py` takes one saved row and recalculates the signal from it alone. The automatic tests do this for every check of 15 invented sessions. `research/iteration_47/01_data_accuracy.py` does it for the 156 real hosted checks, from 7 to 23 December.

## Changes made

In pull request 9, new in this iteration:
- the three new times in the decision log;
- the corrected explanation of iteration 42's data claim;
- **the holiday, month-end and Fed-day alerts now say NOT PROVEN** instead of PASS. The research found +3 and -6 bp a trade for the first two in 2001 to 2009, years not used before. The Fed-day trade made +11 bp since 2023, but over only 21 trades (t 0.76). They stay alerts without orders.

The research found nothing that passed, so no strategy changed. **The live US Tech 100 rule isn't a proven edge either:** since 2023 the same rule loses after costs on US 500, Germany 40, Japan 225 and UK 100.

## Exact configuration

| | Live now | After you merge |
|---|---|---|
| Account size used for sizing | $20 | $20 |
| Bitcoin / ether / XRP | 45% / 7.5% / 7.5%, at 1:1 | Same |
| US Tech 100 | 40% at the balanced profile's leverage | Same |
| US Tech 100 stop and target | On, 1:3, gap filter on | Same |
| US Tech 100 exit | 16:00 New York | 15:30 New York |
| Decision time | About 6 minutes late | On time, with the 6-minute run as backup |
| Ether and XRP orders for the phone | Not published | Published |

**The PC app can't trade at the moment.** Capital.com's live server rejected the API key saved on your PC on 24 December, twice (`error.invalid.api.key`). The phone's key wasn't checked.

## Tests and limits

- 302 automatic tests pass and 8 are skipped, because they need price files that are only on your PC.
- **Not proven:** a real or demo order with the new code, the fill time, the real spread and slippage, and the phone app running in the background.
- The on-time path decided 4 real checks. Percentiles need more. The next full US session is Monday 28 December.
- **Waiting for you:** the list of markets, sizes and spreads on your Capital.com account, with its own bid and ask prices. It needs a renewed API key and your approval to log in and read.

Files: `research/iteration_47/` in pull request 9. `PLAN.md` was written before the tick test and the signal-source test were run.
