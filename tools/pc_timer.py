"""BestBot's backup timer on this PC (2026-12-07; user requests "keep it running all the time", then "only GitHub").

The relay workflow on GitHub (.github/workflows/relay.yml, tools/relay.py) starts BestBot's runs on time by itself, so
the PC can be off. This script is only a backup for when the relay is late or its chain breaks. Windows runs it every
5 minutes (Task Scheduler task "BestBot timer", tools/install_pc_timer.ps1). At each slot it gives GitHub BACKUP_AFTER
(10 minutes). If no run of the workflow has started since the slot by then, it starts one through the GitHub CLI (gh,
signed in as the repository owner). The hosted run has the Discord webhook, so the alerts reach your phone. Nothing
here trades, and no credential is read or stored: gh keeps its own login.

SLOTS (UTC, the workflow's own times):
  - weekdays: :56 and :26 from 13:56 to 20:26 (US Tech 100 checks on time: the run waits for the half hour);
  - weekdays: :05 and :35 of hours 13-20 (the same checks again if those runs didn't do them, and the coins; they cover New York's summer and winter hours),
    19:45 and 20:45 (the close reminder), 21:30 (after the close: paper results too);
  - every day: 00:25 (bitcoin, ether, XRP after the daily close); weekends also 21:30 (the daily summary).
A slot is looked at from 10 to 35 minutes after its time (the bot accepts a check up to 45 minutes late). If gh can't
tell whether GitHub started it, the timer starts it anyway: the alert state committed by each run stops a second run
from repeating an alert. State and log live in %LOCALAPPDATA%\\BestBot\\ (pc_timer.json, pc_timer.log), outside the
repository.

  pythonw tools/pc_timer.py            # what the task runs
  python tools/pc_timer.py --dry-run   # show the next slots without starting anything
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BestBot"
STATE, LOG = HOME / "pc_timer.json", HOME / "pc_timer.log"
REPO, WORKFLOW = "Kitsunee001/bestbot", "hosted.yml"
BACKUP_AFTER = timedelta(minutes=10)     # GitHub's own schedule gets this long to start a slot's run
LATE = timedelta(minutes=35)             # after this the slot is left alone
GH = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0     # CREATE_NO_WINDOW: no console flashes


def slots(day: date) -> list[tuple[datetime, str]]:
    at = lambda h, m: datetime.combine(day, time(h, m), tzinfo=timezone.utc)
    out = [(at(0, 25), "check")]
    if day.weekday() < 5:
        out += [(at(h, m), "check") for h in range(13, 21) for m in (5, 35)]
        # 4 minutes before each half hour: the run sets up, then waits for the bar (bestbot_core/on_time.py, 2026-12-23).
        # The :05 / :35 runs stay as the backup.
        out += [(at(h, m) - timedelta(minutes=4), "ontime") for h in range(14, 21) for m in (0, 30)]
        out += [(at(19, 45), "check"), (at(20, 45), "check"), (at(21, 30), "paper")]
    else:
        out.append((at(21, 30), "check"))       # weekends: the daily summary run (bestbot_core/daily_summary.py)
    return sorted(out)


def due(now: datetime, done: set[str]) -> tuple[datetime, str] | None:
    """The latest slot that is BACKUP_AFTER to LATE old and hasn't been handled yet."""
    cands = [(s, t) for d in (now.date() - timedelta(days=1), now.date()) for s, t in slots(d)
             if s + BACKUP_AFTER <= now <= s + LATE and s.isoformat() not in done]
    return max(cands) if cands else None


def log(msg: str) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {msg}\n")


def runs_since(since: datetime) -> list[str] | None:
    """Events of the workflow's runs created at or after `since`; None when gh can't tell."""
    cmd = [GH, "run", "list", "--repo", REPO, "--workflow", WORKFLOW, "--limit", "10", "--json", "createdAt,event"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW)
        runs = json.loads(p.stdout) if p.returncode == 0 else None
    except Exception:
        return None
    if not isinstance(runs, list):
        return None
    return [r.get("event", "?") for r in runs
            if datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00")) >= since]


def start_run(trigger: str) -> tuple[bool, str]:
    cmd = [GH, "workflow", "run", WORKFLOW, "--repo", REPO, "-f", f"trigger={trigger}"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW)
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    out = (p.stdout + p.stderr).strip().splitlines()
    return p.returncode == 0, out[-1] if out else f"exit {p.returncode}"


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    now = datetime.now(timezone.utc)
    try:
        st = json.loads(STATE.read_text())
    except (OSError, ValueError):
        st = {"done": []}
    keep_after = (now - timedelta(days=2)).isoformat()
    done = {s for s in st.get("done", []) if s >= keep_after}
    if "--dry-run" in argv:
        nxt = [(s, t) for d in (now.date(), now.date() + timedelta(days=1)) for s, t in slots(d) if s > now][:5]
        print(f"now {now:%Y-%m-%d %H:%M} UTC; backup due now: {due(now, done)}; next slots: " +
              ", ".join(f"{s:%a %H:%M} {t}" for s, t in nxt))
        return 0
    slot = due(now, done)
    if slot is None:
        return 0
    seen = runs_since(slot[0])
    if seen:
        ok, what = True, f"GitHub already started it ({', '.join(sorted(set(seen)))}); nothing to do"
    else:
        ok, msg = start_run(slot[1])
        why = "GitHub hadn't started it" if seen == [] else "couldn't check GitHub"
        what = f"{why}; backup {'started' if ok else 'FAILED'} - {msg}"
    log(f"slot {slot[0]:%Y-%m-%d %H:%M} UTC ({slot[1]}): {what}")
    if ok:
        done.add(slot[0].isoformat())
    HOME.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"done": sorted(done), "last_run_utc": now.isoformat(timespec="seconds")}, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
