# Hosting BestBot for free

*The hosted copy sends the live trade signals to your phone and keeps the paper test's data complete. **It never
places orders:** nobody is there to type YES, and BestBot refuses to trade without a console. To trade real money,
use `BestBot.exe` on your PC (menu 2). This is research, not investment advice.*

**Which option?**
- **Option A, your own PC:** free, no sign-up, no card. It needs your PC on during US hours.
- **Option B, a free cloud server:** runs 24/7, but the providers ask for a card to check your identity.

## Step 0: phone alerts (for every option)
1. In Discord, create a private server: the **+** button → *Create My Own* → *For me and my friends*.
2. Open the channel's settings (the gear icon), then *Integrations* → *Webhooks* → *New Webhook* → *Copy Webhook URL*.
3. **Keep that URL secret:** anyone who has it can post in your channel.
   - On your PC, save it as a user environment variable named `QTR_WEBHOOK_URL`: search Windows for *environment variables* → *Edit environment variables for your account* → *New*.
   - On a server, paste it into `bestbot.env` (step B4).

## Option C: GitHub Actions (no card, set up 2026-12-07)
BestBot runs in the GitHub repository `bestbot`, public since 2026-12-09 (the relay below needs that). The workflow `.github/workflows/hosted.yml` runs it. Each run does one pass of the live signals, then saves the state, the minute bars and the logs back to the repository.

**Public means:** anyone can read the code, `config/bot.json` (including the account size), the alert log and the paper results. The Discord webhook stays a hidden secret, and Capital.com credentials are never in the repository. Nobody else can start or change the workflows.

**When it runs (New York time):**
- every 30 minutes from 10:00 to 15:30 on weekdays, for the US Tech 100 checks;
- once around 15:47, for the close reminder;
- once after the close, to save the day's minute bars and the paper results;
- every day after 00:25 UTC, for bitcoin, ether and XRP;
- every day around 21:30 UTC, for the daily summary.

### Around the clock on GitHub: the relay (set up 2026-12-09)
The workflow `.github/workflows/relay.yml` starts every check on time, with nothing running on your PC. Each relay run takes a few seconds: it starts the BestBot check (`hosted.yml`) when a slot is due, then queues the next relay run behind a wait timer (the environments `relay-wait-1` to `relay-wait-480`, in minutes). A run waiting on a timer holds no GitHub machine and costs nothing. That keeps it within GitHub's Actions rules, which forbid a job that runs nonstop. Wait timers exist only on public repositories, which is why the repository is public.

**Slots (UTC):**
- weekdays: :56 and :26 from 13:56 to 20:26 for the US Tech 100 checks on time (the run waits for the half hour's bar,
  `bestbot_core/on_time.py`), then :05 and :35 from 13:05 to 20:35 as the backup, and for the coins;
- weekdays: 19:45 and 20:45 for the close reminder;
- weekdays: 21:30, after the close (paper results and the daily summary);
- every day: 00:25 for the crypto check;
- weekends: 21:30 for the daily summary.

**How late:** a run starts 37 seconds after its slot (median of 177; 80 at the 95th percentile, 589 at worst). That is why the on-time runs are planned 4 minutes early. When one starts too late, the :05 or :35 run decides, about 6 minutes after the half hour.

**If the chain breaks:** the relay's own schedule restarts it (GitHub runs that one late, within a few hours), and the PC timer below covers slots while the PC is on.

**Start it by hand:** *Actions → BestBot relay → Run workflow*. **Stop it:** *Actions → BestBot relay → … → Disable workflow*.

**GitHub's own schedule** (the cron lines in `hosted.yml`) stays on as one more backup. For this account it starts runs hours late and at odd times. Late runs do no harm: every run starts from the newest saved state, so none repeats an alert.

**Daily summary:** one Discord message a day, from the first run after 21:15 UTC. It says "BestBot is running: no trade today" (or lists the alerts it sent), how many US Tech 100 checks ran, and the crypto targets. To turn it off, set `"daily_summary": false` in `config/bot.json`.

### Backup timer on this PC (optional)
The Windows task **BestBot timer** runs `tools\pc_timer.py` every 5 minutes. From 10 to 35 minutes after each slot, it starts the check only if no run has started since the slot (the relay normally has). It only helps while the PC is on. The task never trades and stores no credential.

**Log:** `%LOCALAPPDATA%\BestBot\pc_timer.log`.

**Reinstall:** `tools\install_pc_timer.ps1`.

**Remove:** in PowerShell, `Unregister-ScheduledTask -TaskName "BestBot timer"`.

### On-time runs with an outside timer (cron-job.org, free)
Not needed while the relay runs. If you ever stop the relay, a free outside timer can start the same workflow at each slot instead. You create the token and the timer yourself. Never paste the token into a chat or a file.

**1. Make a token that can only start this workflow.**
- On github.com, open your profile picture → *Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token*.
- **Name:** `bestbot timer`.
- **Expiration:** 1 year. Set yourself a reminder to renew it.
- **Repository access:** *Only select repositories* → `bestbot`.
- **Permissions:** under *Repository permissions*, set **Actions** to **Read and write**. Leave the rest as it is; *Metadata: read-only* is added automatically.
- Click *Generate token* and copy it. GitHub shows it only once.

**2. Create three jobs on cron-job.org** (sign up free, then *Create cronjob*). Set every job's time zone to **UTC**.

| Job title | When (UTC) | Request body |
|---|---|---|
| BestBot checks | minutes 5, 35 and 47 of hours 13–20, Monday–Friday | `{"ref":"main","inputs":{"trigger":"check"}}` |
| BestBot after the close | 21:30, Monday–Friday | `{"ref":"main","inputs":{"trigger":"paper"}}` |
| BestBot bitcoin | 00:25, every day | `{"ref":"main","inputs":{"trigger":"check"}}` |

For every job:
- **URL:** `https://api.github.com/repos/Kitsunee001/bestbot/actions/workflows/hosted.yml/dispatches`
- **Schedule:** *Custom*, with the times above.
- **Advanced → Request method:** `POST`.
- **Advanced → Headers:**
  - `Accept: application/vnd.github+json`
  - `Authorization: Bearer YOUR_TOKEN` (replace YOUR_TOKEN with your token)
  - `X-GitHub-Api-Version: 2022-11-28`
  - `Content-Type: application/json`
- **Advanced → Request body:** the body from the table.

**3. Test one job** with *Test run*. GitHub answers **204** when it accepts. A new run then appears in the *Actions* tab within seconds, marked *workflow_dispatch*.

**Notes:**
- **Why :47:** those runs cover the close reminder: 15:47 New York is 20:47 UTC in winter and 19:47 in summer. At the other hours they're one more check, and they send nothing that was already sent.
- **Duplicates:** GitHub's own schedule stays on as a backup. Runs go one at a time, and each run's saved alert state stops a later run from repeating an alert.
- **If the token leaks:** it can only start runs of this one repository and read their logs. The hosted copy never places orders. Delete the token in GitHub's settings to stop the timer.

**Phone alerts:** in the repository on github.com, open *Settings → Secrets and variables → Actions → New repository secret*. Name it `QTR_WEBHOOK_URL` and paste your Discord webhook URL as the value.

**See what it did:**
- the *Actions* tab shows every run and its log;
- `logs/alerts/alerts.jsonl` holds the alerts;
- `logs/paper/runs.jsonl` holds the paper results.

**Run it now:** *Actions → BestBot → Run workflow*.

**Stop it:** *Actions → BestBot relay → … → Disable workflow* (and the same for *BestBot*, which also stops GitHub's late schedule).

**Cost:** nothing. GitHub Actions are free on public repositories. (While the repository was private, each run billed about 1 minute against the Free plan's included usage, about 2,000 minutes a month.)

**Safeguards (added 2026-12-09):**
- **Failure alerts:** when a BestBot check, the relay or the tests fail, Discord gets a message with a link to the run. GitHub itself emails nobody for runs the relay starts. To see what the alert looks like: *Actions → BestBot → Run workflow*, tick *test_failure*.
- **Tests on every code change:** each push of code runs the tests (*Actions → Tests*). 85 run on GitHub; 8 more compare the engines with the licensed Nasdaq minute data, which isn't in the repository, so they run only on your PC.
- **Pinned versions:** `requirements.txt` and `requirements.lock` hold the exact library versions of a working run, so a new release can't break the alerts overnight. If Yahoo changes and the data library needs an update, change the versions in both files, push, and check that *Tests* and the next BestBot run pass.
- **Secret scanning and push protection:** on. GitHub blocks a push that contains a known kind of key or token, and flags any it finds in the repository.
- **Backup crypto prices:** when Yahoo fails or is behind, the missing days for bitcoin, ether and XRP come from Coinbase's public prices (no key). Coinbase's closes match Yahoo's within about 0.2%, and its volume is rescaled to Yahoo's level because one trend rule uses volume. In simulated 7-day Yahoo outages at 24 past moments, the targets matched on 159 of 168 days; the other 9 differed by one of the 9 rules. To compare both sources from GitHub: *Actions → BestBot → Run workflow*, tick *test_backup* (set *trigger* to `check`). US Tech 100's minute prices still come from Yahoo only; if they fail, the failure alert tells you.
- **Strategy health:** the daily summary says how far each live strategy has dropped since 2026-12-07 against its worst backtest drop, and Discord gets a warning the first time one goes past it.
- **Market calendar:** NYSE's official holidays through 2028, then computed from NYSE's rules (checked against every official year).

**Updating the code from your PC:** in the BestBot folder, run `git pull`, make the change, commit, then `git push`.

## Option A: your own PC
**When it's enough:** your PC is on during US trading hours (16:00–22:00 Paris time), and once a day after 01:10 Paris time for bitcoin. After a restart it catches up and tells you the current target.

**To start it automatically when you log on:**
1. Press **Windows + R**, type `shell:startup` and press Enter. A folder opens.
2. Right-click inside it → *New* → *Shortcut* → *Browse*. Pick `BestBot\dist\BestBot\BestBot.exe`, then *Next* → *Finish*.
3. Right-click the new shortcut → *Properties*. In *Target*, add a space and `background` after the closing quote, so it reads `"...\BestBot.exe" background`. Click *OK*. It then runs without a window; `BestBot.exe status` shows its log and `BestBot.exe stop` stops it.
4. To stop it starting, delete the shortcut.

**Keep the PC awake during US hours:** in *Settings → System → Power*, set sleep to *Never* when plugged in.

## Option B: a free cloud server (24/7)
Two providers have an always-free server big enough for BestBot. Both ask for a credit or debit card to confirm your identity. Neither should charge you while you stay within the free resources. If you can't use a card, use option A.

| | Google Cloud (recommended) | Oracle Cloud |
|---|---|---|
| Free server | one e2-micro (shared CPU, 1 GB memory) in `us-west1`, `us-central1` or `us-east1`; the free tier doesn't charge for its external IP | Always Free VMs (AMD micro, or Arm Ampere A1) |
| Card | needed for the billing account | needed to verify you; a small temporary hold may appear |
| Catch | create only this one e2-micro, with a standard disk of 30 GB or less | Oracle may reclaim an Always Free server whose CPU stays under 20% for a week, and BestBot uses very little |

### B1. Create the server
**Google Cloud:**
1. Go to `console.cloud.google.com`, sign in with a Google account and create a project.
2. Set up billing with your card. Compute Engine needs it, even on the free tier.
3. Go to *Compute Engine → VM instances → Create instance*:
   - region `us-central1` (or `us-west1` / `us-east1`) and machine type **e2-micro**;
   - boot disk **Ubuntu 24.04 LTS**, type *Standard persistent disk*, 30 GB or less.

   Then click *Create*.
4. Click **SSH** next to the new server. A terminal opens in your browser, and everything below runs in it.
5. A few days later, check *Billing* to confirm the cost is $0.00.

**Oracle Cloud instead:**
1. Sign up at `cloud.oracle.com`.
2. Go to *Compute → Instances → Create instance*:
   - image **Ubuntu 24.04**;
   - an *Always Free* shape (VM.Standard.E2.1.Micro or Ampere A1);
   - download the SSH private key.
3. Connect from PowerShell on your PC: `ssh -i <path to key> ubuntu@<public IP>`.

### B2. Copy BestBot to the server
The ready-made file is `BestBot\dist\BestBot-server.zip`: the bot without the Windows exe.
- **Google:** in the SSH window, click *Upload file* (the button at the top) and choose the zip.
- **Oracle:** from PowerShell on your PC, run `scp -i <path to key> "<path to>\BestBot-server.zip" ubuntu@<public IP>:~`.

Then, on the server:
```bash
sudo apt-get install -y unzip
unzip BestBot-server.zip -d BestBot
cd BestBot
```

### B3. Install and start it
```bash
bash deploy/install_linux.sh
```
The script:
- installs Python and the libraries;
- adds swap memory on 1 GB servers;
- sets up two services, the live alerts and a daily paper run, and starts them;
- runs the self-test.

BestBot then restarts by itself after a crash or a reboot.

### B4. Turn on phone alerts
```bash
nano bestbot.env
```
Paste your webhook URL after `QTR_WEBHOOK_URL=`, then save with **Ctrl+O**, **Enter**, **Ctrl+X**. Restart the alerts:
```bash
sudo systemctl restart bestbot
```

### B5. Everyday commands (run them inside the BestBot folder)
| What | Command |
|---|---|
| Watch the live log (Ctrl+C to leave) | `journalctl -u bestbot -f` |
| Paper results of every profile | `.venv/bin/python bestbot.py paper` |
| Your profile and position sizes | `.venv/bin/python bestbot.py settings` |
| Change the profile or account size | `nano config/bot.json`, then `sudo systemctl restart bestbot` |
| Stop it / start it | `sudo systemctl stop bestbot` / `sudo systemctl start bestbot` |
| Security updates (monthly) | `sudo apt-get update && sudo apt-get upgrade -y` |

## Keep it safe
- **Never put your Capital.com API key on the server.** The hosted copy doesn't trade, so it doesn't need one.
- **Only you should hold the SSH key and the cloud account.**
- **Use one copy for paper results:** the server or your PC. Each keeps its own saved minute data.

Provider terms change, so check them when you sign up:
- [Google Cloud free tier](https://cloud.google.com/free/docs/compute-getting-started)
- [Oracle Always Free resources](https://docs.oracle.com/iaas/Content/FreeTier/resourceref.htm)
- [Oracle Free Tier FAQ](https://www.oracle.com/lt/cloud/free/faq/)
