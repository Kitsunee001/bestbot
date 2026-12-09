"""BestBot relay: on-time checks around the clock, inside GitHub (2026-12-09; user: "make the repo public and make it
run 24/7"). Run by .github/workflows/relay.yml.

Why not one job that runs forever: GitHub's Actions terms forbid using its runners for activity unrelated to building,
testing or deploying the project, or in a way that burdens its servers; a job holding a runner nonstop is exactly that.
So each relay run takes seconds and holds no runner while it waits:
  1. if a slot (tools/pc_timer.py's UTC slots) is due and no BestBot run (hosted.yml) has started since it, start one;
  2. queue the next relay run behind an environment wait timer (relay-wait-N waits N minutes; a waiting job holds no
     runner and isn't billed; wait timers exist on public repositories only).
Duplicates: a relay run doesn't queue a successor when another relay run is already queued or waiting, and a scheduled
restart (the workflow's cron) does nothing while the chain is alive. A late or repeated BestBot run repeats no alert.

  python3 tools/relay.py              # what the workflow runs (needs GH_TOKEN and GITHUB_REPOSITORY)
  python3 tools/relay.py --dry-run    # print the plan for now without starting anything
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("pc_timer", HERE / "pc_timer.py")
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)

REPO = os.environ.get("GITHUB_REPOSITORY", "Kitsunee001/bestbot")
WAITS = (1, 2, 4, 8, 15, 30, 60, 120, 240, 480)      # minutes; one environment relay-wait-N each
OVERHEAD = 1.5                                       # minutes from queuing the next relay run to it starting, beyond its wait
WINDOW = timedelta(minutes=20)                       # a slot is still started up to 20 minutes late
WAITING = {"queued", "waiting", "requested", "pending"}
ALIVE = WAITING | {"in_progress"}


def due_slot(now: datetime) -> tuple[datetime, str] | None:
    """The latest slot that has started and is at most WINDOW old."""
    c = [(s, t) for d in (now.date() - timedelta(days=1), now.date()) for s, t in T.slots(d) if s <= now <= s + WINDOW]
    return max(c) if c else None


def next_slot(now: datetime) -> datetime:
    return min(s for d in range(3) for s, _ in T.slots(now.date() + timedelta(days=d)) if s > now)


def wait_env(minutes_left: float) -> str:
    """The longest wait that still starts the next relay run before the slot (at least 1 minute)."""
    fit = [w for w in WAITS if w <= minutes_left - OVERHEAD]
    return f"relay-wait-{max(fit) if fit else 1}"


def gh(*args: str, tries: int = 3) -> str:
    for i in range(tries):
        p = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
        if p.returncode == 0:
            return p.stdout
        print(f"  gh {' '.join(args[:3])}: {(p.stderr or p.stdout).strip()[-200:]}", flush=True)
        time.sleep(5 * (i + 1))
    raise RuntimeError(f"gh {' '.join(args[:3])} failed {tries} times")


def runs(workflow: str) -> list[dict]:
    return json.loads(gh("run", "list", "--repo", REPO, "--workflow", workflow, "--limit", "20",
                         "--json", "databaseId,status,createdAt"))


def created(r: dict) -> datetime:
    return datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00"))


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    now = datetime.now(timezone.utc)
    dry = "--dry-run" in argv
    me = os.environ.get("GITHUB_RUN_ID", "")
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    test = os.environ.get("RELAY_TEST", "").lower() == "true"
    others = [] if dry else [r for r in runs("relay.yml") if str(r["databaseId"]) != me]
    if event == "schedule" and any(r["status"] in ALIVE for r in others):
        print("The relay chain is alive; this scheduled restart does nothing.", flush=True)
        return 0
    slot = due_slot(now)
    if slot or test:
        trig = slot[1] if slot else "check"
        started = [] if dry else [created(r) for r in runs("hosted.yml")]
        if slot and any(c >= slot[0] for c in started) and not test:
            print(f"Slot {slot[0]:%a %H:%M} UTC: a BestBot run already started; nothing to do.", flush=True)
        elif dry:
            print(f"Would start a BestBot run ({trig}) for {'a test' if not slot else f'slot {slot[0]:%a %H:%M} UTC'}.")
        else:
            gh("workflow", "run", "hosted.yml", "--repo", REPO, "-f", f"trigger={trig}")
            print(f"Started a BestBot run ({trig}) for {'a test' if not slot else f'slot {slot[0]:%a %H:%M} UTC'}.",
                  flush=True)
    nxt = next_slot(now)
    env = wait_env((nxt - now).total_seconds() / 60)
    if any(r["status"] in WAITING for r in others):
        print(f"Another relay run is already queued or waiting; not adding one (next slot {nxt:%a %H:%M} UTC).",
              flush=True)
        return 0
    if dry:
        print(f"Next slot {nxt:%a %H:%M} UTC: would queue the next relay run in {env}.")
        return 0
    gh("workflow", "run", "relay.yml", "--repo", REPO, "-f", f"wait={env}")
    print(f"Next slot {nxt:%a %H:%M} UTC: queued the next relay run in {env}.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
