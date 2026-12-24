# Live execution: check, test, switch on, switch off

Everything here is off by default. Nothing below runs by itself, and your current settings (`config\capital.json`, the phone app) don't change.

## 1. Check, without any order
```
BestBot.exe capital --ready                    the account of your usual settings
BestBot.exe capital --ready --live-config      the separate real-money settings
```
It reads and prints OK, NOTE or STOP for each of these:
- the login, the account's status, currency, balance and free money;
- the leverage set on the account, next to the leverage BestBot plans with;
- US100 and BTCUSD: the market code, whether it trades now, the spread, the price's age, the smallest size, the margin, the closest stop allowed, and the worst case of the smallest order;
- open positions with their stop-losses, the account's history, and anything that blocks orders;
- the server's answer time: median, 95th percentile and worst of 10 reads.

It works on the real account with every switch below still off, because it only reads. Run it while US Tech 100 trades. A closed market is a STOP. The phone app has its own API key, so its login is proven only by its own screen ("Last look ...: all fine").

## 2. The separate real-money settings
`config\live_execution.json` is used only with `--live-config`. All of these are needed before it can send an order:
1. `"enabled": true` in that file (it is `false`);
2. the Windows user variable `QTR_ENABLE_LIVE_TRADING` set to `I_ACCEPT_REAL_MONEY_RISK`;
3. the phrase `I UNDERSTAND THE RISK`, typed each time;
4. a `config\bot.json` equal to the shared one on GitHub (`BestBot.exe config`);
5. your `YES` for every order, exits included (`auto_trade` and `auto_exit` are `false`).

Its limits fit a $25 account: $35 per order, $50 in total, $0.50 worst case at a stop-loss, $5 if bitcoin repeated its worst day, and $1 for a day's loss, after which nothing new opens.

## 3. The first small order test
**On the demo account first:** double-click `demo-test.bat` (or `python bestbot.py demo-test`). It asks for the details of an API key made for the demo account, keeps them in memory only, and tests the whole path: login, an order that must be refused, the smallest US100 and bitcoin positions, stop-loss and take-profit read back, no double order, a restart, a lost answer, and closing. The report goes to `logs\demo_test`.

**Then one real order**, when you decide:
```
BestBot.exe capital --test-order us100                    your usual settings
BestBot.exe capital --test-order us100 --live-config      real money, after the four switches
```
**The shortest way:** double-click `live-test.bat`. It asks for the API details of the real account and saves none of them, needs none of the switches above, and uses bitcoin when US Tech 100 is closed. You type the phrase and one `YES`.

Each of these runs the check, stops on any STOP, shows the order and its worst case, and waits for `YES`. It then opens the smallest position (0.001 US100) with a stop-loss and a take-profit, reads it back, waits 5 seconds, closes it, and confirms that nothing is left open.

It measures what no backtest can: the time from sending to Capital.com's confirmation, both fill prices against the price read just before, the stop-loss and take-profit really resting at the broker, and the result between the two fills. One order proves that the path works. It says nothing about the strategy, and about 20 orders are needed before a median time or slippage means something.

## 4. Trading with it
```
BestBot.exe execute --live-config
```
Every order waits for your `YES` for 60 seconds. Don't run it while the phone app trades the same account: they would follow the same signals.

## 5. Stop
- An empty file `state\capital\KILL` blocks every order at once, exits included. Close positions in the Capital.com app.
- Ctrl+C stops the program. Stop-losses and take-profits stay at Capital.com.
- On the phone, turn automatic trading off in the app.
- Put `"enabled": false` back.

## What an order's words mean
| Word | What is proven |
|---|---|
| refused | Capital.com didn't take the order. Nothing was traded. |
| rejected | It took the order and turned it down. Nothing was traded. |
| accepted | It accepted the order but gave no fill price. Check your positions. |
| partly filled | A smaller size than asked was filled. |
| filled | A fill price was confirmed. Only then does BestBot say "bought" or "closed". |
| unknown | No answer. Every order is blocked until your account shows what happened. |

Each message says "real money" or "demo, not real money".
