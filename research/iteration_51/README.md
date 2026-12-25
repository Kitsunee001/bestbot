# Iteration 51: proof that the phone runs, and one report for the whole chain (December 2026)

No rule, size, allocation or leverage changes.

**Phone app 1.13.** Its order log (app: "Share the order log") now answers these:

| Question | Row | Since |
|---|---|---|
| Which version and commit, account, configuration revision and fingerprint | `START`, at every start and once a day; the version carries the commit it was built from | 1.12; commit 1.13 |
| Did it keep running in the background | `LOOKS`, one an hour: looks, failed looks, longest silence by the wall clock | 1.13 |
| Why it could not log in or reach anything | `PROBLEM`, once when it starts and once when it is over | 1.13 |
| Every signal, and why it was traded, skipped or refused | `SIGNAL` | 1.12 |
| Signals replaced by a newer one while the phone was away | `REPLACED` | 1.13 |
| Orders sent, acknowledged, filled or rejected | `OPEN`, `CLOSE` | earlier |

A check without a signal publishes no order, so the phone has nothing to log for it: the hosted bot's own log (`logs/decisions/`) has that decision.

**`research/iteration_49/02_on_time_day.py <date> [account.json] [orders.jsonl]`** now gives, per check, the seconds after the half hour at which the run was ready, the data was read, the decision was computed and published, the app saw it, and the order was sent, acknowledged and filled, with the median, 95th percentile and worst case of each.

**`bestbot_core.trade_report`** separates confirmed BestBot orders, trades by hand after a signal, trades without a signal, and trades of unknown origin. BestBot's size and timing alone never confirm a trade.
