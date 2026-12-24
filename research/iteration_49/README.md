# Iteration 49: live measurements (December 2026)

All of these only read the account; none can send an order. Keep their output outside this repository: it holds account results.

- `01_account_read.py <folder>`: balance, leverage set and allowed, positions, every order, fill, fee and result, Capital.com's bid and ask in the minute of each fill, and US Tech 100 from every alert to the end of its session.
- `02_on_time_day.py <date> [account.json]`: one day of US Tech 100 checks from the hosted bot's log: when the data was read, the decision computed and the order published, and whether each decision recomputes from its logged inputs.
- `03_alerts_and_fills.py <account.json>`: each US Tech 100 alert next to the real fills that followed it, and what the rule would have made from the same fill.

Changed in the live bot: the slow QQQ holding (still off) decides at 12:30 New York on half days and counts in the portfolio halt and the health check; coin decisions are logged with the time of their data and of the decision; a close whose answer is lost while an opening order is unanswered no longer leaves a record nothing reads; `performance --orders` reads the phone's own order log. No setting, size or strategy changed.
