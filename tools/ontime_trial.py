"""The on-time US Tech 100 check on GitHub's real machines, before any merge (2026-12-23). Used by ontime_trial.yml.

For every check left today: starts 4 minutes early as the relay would, runs the same command as the hosted bot, saves the
state to a throwaway branch, and notes when GitHub's public API first shows it, reading every 6 seconds as the phone does.
Six minutes after the half hour a second copy decides the same check the old way, and both decisions are compared.
It has no webhook, so no alert goes out, it never touches main, and there is no broker code in the hosted bot at all.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests

BRANCH = "claude/ontime-trial-state"
HERE, LATE = Path.cwd(), Path(sys.argv[1])          # two copies of the repository with the same starting state
API = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/contents/state/trial_marker.json"
now = lambda: datetime.now(timezone.utc)


def decide(folder: Path, ontime: bool) -> tuple[list[str], dict | None]:
    """One hosted run in this folder: its output, and the decision it logged."""
    log = folder / "logs" / "decisions" / f"{now().date()}.jsonl"
    before = len(log.read_text().splitlines()) if log.exists() else 0
    r = subprocess.run([sys.executable, "bestbot.py", "alerts", "--once"], cwd=folder, capture_output=True, text=True,
                       timeout=600, env={**os.environ, "BESTBOT_SCHEDULED": "1", "BESTBOT_ONTIME": "1" if ontime else ""})
    rows = [json.loads(x) for x in log.read_text().splitlines()[before:]] if log.exists() else []
    us = [x for x in rows if x["market"] == "us100"]
    return (r.stdout + r.stderr).splitlines()[-12:], us[-1] if us else None


def clock() -> list[float]:
    """This machine's clock minus GitHub's, at the request and at the answer (GitHub's time has whole seconds)."""
    a = now()
    r = requests.head("https://api.github.com", timeout=10)
    server = parsedate_to_datetime(r.headers["Date"])
    return [round((a - server).total_seconds(), 2), round((now() - server).total_seconds(), 2)]


def published(check: str) -> float | None:
    """Pushes the state, then reads it back as the phone does. Unix time when the public API showed it."""
    (HERE / "state" / "trial_marker.json").write_text(json.dumps({"check": check}))
    for cmd in (["git", "add", "-A", "state", "logs", "data/raw/forward"], ["git", "commit", "-qm", f"Trial state {check}"],
                ["git", "push", "-q", "-f", "origin", f"HEAD:refs/heads/{BRANCH}"]):
        subprocess.run(cmd, cwd=HERE, check=True)
    pushed = time.time()
    for _ in range(20):
        r = requests.get(API, params={"ref": BRANCH}, timeout=20,
                         headers={"Accept": "application/vnd.github.raw+json", "Authorization": f"Bearer {os.environ['GH_TOKEN']}"})
        if r.status_code == 200 and r.json().get("check") == check:
            return pushed, time.time()
        time.sleep(6)
    return pushed, None


def main() -> None:
    first = now().replace(second=0, microsecond=0)
    dues = [d for d in (first.replace(hour=15, minute=0) + timedelta(minutes=30 * i) for i in range(12)) if d > now()]
    out = []
    for due in dues:
        check, t0 = f"{due:%Y-%m-%d %H:%M}", due.timestamp()
        time.sleep(max(0.0, t0 - 240 - time.time()))
        row = {"check_utc": check, "started_s": round(time.time() - t0, 1), "clock": [clock() for _ in range(3)]}
        try:
            text, early = decide(HERE, True)
            row.update(decided_and_saved_s=round(time.time() - t0, 1), output=text)
            pushed, seen = published(check)
            row.update(pushed_s=round(pushed - t0, 1), seen_by_a_phone_s=seen and round(seen - t0, 1))
            time.sleep(max(0.0, t0 + 360 - time.time()))
            text, late = decide(LATE, False)
            pick = lambda x: x and {k: x.get(k) for k in ("status", "intended", "values", "data_utc", "freshness_s")}
            row.update(on_time=pick(early), six_minutes_later=pick(late),
                       same_decision=bool(early and late) and early.get("intended") == late.get("intended"))
            if not late:
                row["late_output"] = text
        except Exception as e:                              # the next check still runs
            row["error"] = f"{type(e).__name__}: {e}"
        out.append(row)
        (HERE / "logs" / "ontime_trial.json").write_text(json.dumps(out, indent=1))
        print(json.dumps(row, indent=1), flush=True)


if __name__ == "__main__":
    main()
