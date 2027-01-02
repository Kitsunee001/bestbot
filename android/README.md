# BestBot on your phone

The app places BestBot's bitcoin, ether, XRP and US Tech 100 trades on your Capital.com account by itself, and sends you a
notification after each one. It starts when the phone starts and keeps running (a small "BestBot is trading
automatically" notification shows it is on).

## How the phone and the PC share the work
- **The decisions** come from the hosted bot on GitHub, which runs 24/7. After each check it writes the orders it
  would place to `state/trades.json` (`bestbot_core/intents.py`).
- **Your PC** (BestBot.exe, option 2, with `"auto_trade": true`) computes the same decisions itself. It trades first,
  about a minute after each check.
- **The phone** reads `state/trades.json` every 2 to 40 seconds (2 from 5 to 30 seconds after a check, since 1.14) in the minutes when a US Tech 100 order can appear, and every
  5 minutes otherwise. Since 1.14 it finds the newest commit as git does, so GitHub's 60 requests an hour only count when that fails. Before an entry or a bitcoin
  order, it asks Capital.com whether that market was traded since the signal: by your PC, by you, or by a stop-loss or
  take-profit. If it was, the phone does nothing, so nothing is placed twice. If your PC is off, the phone places the
  order: about half a minute after the check since 1.6 (expected, not measured yet), or 6-8 minutes when the on-time
  run failed and the backup run decided.
- **The order code** is the PC's own (`bot/capital_com.py`), with the same limits: $35 per order, $65 in total,
  a $5 daily loss stop, a $0.50 worst case per US Tech 100 trade, a $10 bitcoin worst-day cap, the spread limits and the
  portfolio halt. Ether and XRP (since 1.4) have no stop-loss, like bitcoin, and get the same worst-day cap. The event trades stay alerts only.
- **Too late to follow:** a US Tech 100 entry more than 20 minutes old is skipped. Exits are followed for 12 hours,
  bitcoin, ether and XRP orders for 20 hours.
- **Skipped signals are told (1.4):** when the phone doesn't follow a signal, a "BestBot didn't trade" notification
  says why: too old (with the error that kept it from trading in time, if any), already traded since the signal, or
  refused by a limit. A bitcoin decision is told once, not each time the hosted bot publishes it again.

- **Quiet connections (1.17):** a connection unused for 20 seconds is replaced instead of trusted, and the account is read
  at each half hour of the US session, so login and connection are ready when an order appears.
- **Results (1.14):** the **Results** button shows each fill, its slippage, spread, delay and result, and the signals that
  weren't traded. The page is made on the phone from its own record and is never sent anywhere.
- **Missed and double trades (1.14):** a US Tech 100 signal that came while the app wasn't looking is told when it looks
  again. Every 4 minutes it reads your positions: a trade ended by its stop-loss or take-profit is recorded with its
  price, and a market open twice is told once. It closes only its own second order, never one of yours.

- **Only its own trades:** the app closes, counts and reverses only the positions its own order log names. Yours stay open and
  still count towards the limit on the total. After a new installation that log is empty, so close positions from before
  yourself. When you hold the opposite US Tech 100 trade, it opens nothing unless Capital.com's hedging mode is on.
- **What it does when something breaks (1.6 and later):**
  - An order without an answer blocks new orders until the phone has read from your account whether it was placed,
    for 25 minutes at most. An opening order is never sent again for the same signal (1.18; 1.16 and 1.17 sent a coin's
    again after 25 minutes, older ones after 60 seconds). A position is taken for that order only by its reference, or by
    its time, side, size, stop-loss and take-profit together. An order that never left the phone is sent at the next look.
  - A US Tech 100 trade the phone opened is closed at 15:31 New York even if GitHub is down (15:50 before 2027-01-01).
    Its stop-loss and take-profit rest at Capital.com and need neither GitHub nor the phone.
  - A close order that didn't close the position is tried again.
  - Nothing is opened on a price more than 2 minutes old, or before the portfolio halt was read. Exits don't wait.
  - The age of a signal is measured with GitHub's clock, not the phone's.

## Install
1. Open `BestBot.apk` on the phone. Allow installing apps from that source when Android asks. Google Play Protect
   may warn that the developer is unknown (it was built for you, not for the Play Store): choose to install anyway.
2. In Capital.com (Settings > API integrations), create **a separate API key for the phone** and give it its own
   password. A key made in the **demo** account lets you try everything with practice money first.
3. Open BestBot. Under **Capital.com API details**, enter the API key, your Capital.com login (email) and the key's
   password, then **Save**. They are stored encrypted with a key that never leaves the phone.
4. Choose **Demo account** or **Real money**.
5. Turn on **Automatic trading**. For real money, type `I UNDERSTAND THE RISK`.
6. Allow notifications, tap **Let BestBot run in the background**, and send a test notification.
7. On Xiaomi, Huawei, Honor, Oppo, Vivo, OnePlus and some Samsung phones, also allow **Autostart** for BestBot (in the
   phone's app settings). Otherwise the phone may stop it.

**If the login fails**, the status line shows Capital.com's reason. Nothing is needed on the PC. Check these:
- The password is the API key's own password, set when the key was made, not your account password.
- The login is your Capital.com email.
- The key is complete and switched on (not paused or expired) in Settings > API integrations. The key is the long
  code Capital.com shows once, right after you generate it: not the key's name, and not its password. BestBot shows
  the key as you type it, and its length after Save.
- A brand-new key can take a minute to work. After a refusal, Capital.com doesn't check the same key again for up to
  a minute.
- The key suits the account you chose. Capital.com doesn't say whether a real-account key also works on the demo
  server. If `error.invalid.api.key` shows with Demo chosen, make a key while the platform is switched to your demo
  account.
After a refusal the phone tries again every 5 minutes. Saving new details makes it try again at once.

The app keeps the phone's processor awake while it trades, so it uses more battery: keeping the phone on its charger
is best. No phone can promise to run 100% of the time; when it can't place an order for 30 minutes, it tells you.

## Build it (on the PC)
Tools in `C:\Users\Icarus\android-build`: Java 21 (Temurin), the Android SDK (platform 35, build-tools 35.0.0),
Gradle 8.11.1, and Python 3.14 for Chaquopy. The release signing key and its password are in that folder too
(`bestbot-release.jks`, `signing.properties`), not in this repository. Keep them: app updates must be signed with the
same key.

```powershell
$env:JAVA_HOME = "C:\Users\Icarus\android-build\jdk\jdk-21.0.13.1+2"
$env:ANDROID_HOME = "C:\Users\Icarus\android-build\sdk"
$env:BESTBOT_SIGNING = "C:\Users\Icarus\android-build\signing.properties"
& "C:\Users\Icarus\android-build\gradle\gradle-8.11.1\bin\gradle.bat" -p android assembleRelease --no-daemon
```

The APK is `android/app/build/outputs/apk/release/app-release.apk`. The Python it runs is the repository's own files,
copied in at build time: `bot/capital_com.py`, `phone/follower.py` and `phone/brokers.py`. They are tested by
`tests/test_phone.py` and `tests/test_safeguards.py`.

Unvalidated strategy. This is research, not investment advice.
