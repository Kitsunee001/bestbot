"""BestBot's on-time timer on this PC (2026-12-07, user request: "keep it running all the time").

GitHub's own schedule never started a run for this repository. So Windows runs this script every 5 minutes (Task
Scheduler task "BestBot timer", tools/install_pc_timer.ps1), and it starts the hosted check through the GitHub CLI
(gh, signed in as the repository owner) whenever a slot is due. The hosted run has the Discord webhook, so the alerts
reach your phone. Nothing here trades, and no credential is read or stored: gh keeps its own login.

SLOTS (UTC, the workflow's own times):
  - weekdays: :05 and :35 of hours 13-20 (US Tech 100 checks; they cover New York's summer and winter hours),
    19:45 and 20:45 (the close reminder), 21:30 (after the close: paper results too);
  - every day: 00:25 (bitcoin, ether, XRP after the daily close); weekends also 21:30 (the daily summary).
A slot is started once, up to 25 minutes late (the bot accepts a check up to 45 minutes late). State and log live in
%LOCALAPPDATA%\\BestBot\\ (pc_timer.json, pc_timer.log), outside the repository.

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
LATE = timedelta(minutes=25)
GH = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"


def slots(day: date) -> list[tuple[datetime, str]]:
    at = lambda h, m: datetime.combine(day, time(h, m), tzinfo=timezone.utc)
    out = [(at(0, 25), "check")]
    if day.weekday() < 5:
        out += [(at(h, m), "check") for h in range(13, 21) for m in (5, 35)]
        out += [(at(19, 45), "check"), (at(20, 45), "check"), (at(21, 30), "paper")]
    else:
        out.append((at(21, 30), "check"))       # weekends: the daily summary run (bestbot_core/daily_summary.py)
    return sorted(out)


def due(now: datetime, done: set[str]) -> tuple[datetime, str] | None:
    """The latest slot that has started, is at most LATE old and hasn't been started yet."""
    cands = [(s, t) for d in (now.date() - timedelta(days=1), now.date()) for s, t in slots(d)
             if s <= now <= s + LATE and s.isoformat() not in done]
    return max(cands) if cands else None


def log(msg: str) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {msg}\n")


def start_run(trigger: str) -> tuple[bool, str]:
    cmd = [GH, "workflow", "run", WORKFLOW, "--repo", REPO, "-f", f"trigger={trigger}"]
    flags = 0x08000000 if sys.platform == "win32" else 0          # CREATE_NO_WINDOW: no console flashes
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60, creationflags=flags)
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
        print(f"now {now:%Y-%m-%d %H:%M} UTC; due now: {due(now, done)}; next: " +
              ", ".join(f"{s:%a %H:%M} {t}" for s, t in nxt))
        return 0
    slot = due(now, done)
    if slot is None:
        return 0
    ok, msg = start_run(slot[1])
    log(f"slot {slot[0]:%Y-%m-%d %H:%M} UTC ({slot[1]}): {'started' if ok else 'FAILED'} - {msg}")
    if ok:
        done.add(slot[0].isoformat())
    HOME.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"done": sorted(done), "last_run_utc": now.isoformat(timespec="seconds")}, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
