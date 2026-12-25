# Iteration 50: is the phone really doing it, and who opened what (December 2026)

Nothing here changes a rule, a size, an allocation or the leverage.

- **Phone app 1.12** writes one row per signal to its order log, traded or not: target, what became of it, what the account then holds, the last error before it worked. Until now a signal refused for its spread, or one that needed no order, left nothing in the log.
- Once a day and at every start it also writes the app's version, the configuration's fingerprint and revision, the balance, the leverage and the clock error. "Share the order log" in the app sends all of it. So the log now shows that a phone runs, which version, and with which configuration.
- Closing rows name the position they closed under the same field as opening rows. Only positions BestBot opened count as its own.
- **`python -m bestbot_core.trade_report <account.json> [--orders orders.jsonl] [--since D] [--until D] [--out <folder>]`**: every real trade with who opened it (BestBot's log, by hand after an alert, by hand, uncertain), its times, prices, spread, slippage, overnight charge, result and whether it kept to the rule, by market, strategy, account size and week. `account.json` comes from `research/iteration_49/01_account_read.py`. Keep both files and the output outside this repository.
- **The end-of-day close.** The rule leaves at 15:30 New York; until 24 December the hosted bot published the close at 15:45 to 15:46 (its rule was then 16:00). A test now replays the whole session of 22 December through the on-time runs: the entry and the 15:30 close are each decided within 10 seconds.
- `research/iteration_49/02_on_time_day.py` stopped with an error on any day with an end-of-day close, so it would have failed on the first real trading day. It now counts checks, decisions, orders published, orders the app handled and fills apart, and reads the app's log.
