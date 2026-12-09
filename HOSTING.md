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
BestBot runs in a **private** GitHub repository named `bestbot`. The workflow `.github/workflows/hosted.yml` runs it on a schedule. Each run does one pass of the live signals, then saves the state, the minute bars and the logs back to the repository.

**When it runs (New York time):**
- every 30 minutes from 10:00 to 15:30 on weekdays, for the US Tech 100 checks;
- once around 15:47, for the close reminder;
- once after the close, to save the day's minute bars and the paper results;
- every day after 00:25 UTC, for bitcoin.

**Delays:** GitHub often starts scheduled runs 3–10 minutes late, sometimes much later. Each alert says which check it belongs to, so you can see how late it is.

**GitHub's own schedule is unreliable for this account:** no scheduled run started during the first day, even after fixing the commit identity and recreating the workflow as a fresh file (`hosted.yml`). Since 2026-12-08 GitHub starts some scheduled runs, but hours late and at odd times (one 00:25 run was created at 04:20 and started at 10:46). So the on-time runs are started from outside: the PC timer below, or cron-job.org. Late scheduled runs do no harm: every run starts from the newest saved state, so none repeats an alert.

### On-time runs from this PC (set up 2026-12-07; works now)
This PC starts the hosted check at each slot. The Windows task **BestBot timer** runs `tools\pc_timer.py` every 5 minutes. When a slot is due, it starts the workflow through the GitHub CLI, which is already signed in on this PC. The hosted run has the Discord webhook, so alerts reach your phone. The task never trades and stores no credential.

**Slots (UTC):**
- weekdays: :05 and :35 from 13:05 to 20:35 for the US Tech 100 checks;
- weekdays: 19:45 and 20:45 for the close reminder;
- weekdays: 21:30, after the close;
- every day: 00:25 for the crypto check.

A missed slot is still started up to 25 minutes late.

**Needs:** the PC on, you logged in, and the lid open. Sleep is set to "never" on this PC.

**Log:** `%LOCALAPPDATA%\BestBot\pc_timer.log`.

**Reinstall:** `tools\install_pc_timer.ps1`.

**Remove:** in PowerShell, `Unregister-ScheduledTask -TaskName "BestBot timer"`.

**When the PC is off:** the cron-job.org timer below keeps runs on time, and it can run alongside this one. The alert state stops a second run from repeating an alert.

### On-time runs with an outside timer (cron-job.org, free)
GitHub's own schedule can start runs late or skip them. A free timer can start the same workflow at each slot instead. You create the token and the timer yourself. Never paste the token into a chat or a file.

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

**Stop it:** *Actions → BestBot → … → Disable workflow*.

**Cost:** each run bills about 1 minute. The outside timer makes about 560 runs a month; GitHub's own schedule, as a backup, up to about 450 more. Both together stay within the 2,000 free minutes a private repository gets on GitHub's Free plan.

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
