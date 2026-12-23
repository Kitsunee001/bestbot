"""Temporary probe (2026-12-23): how old are GitHub's answers to a phone that isn't logged in? Reads only, except that
on GitHub's machine it pushes a marker to a throwaway branch and times when each kind of request shows it."""
import json, os, subprocess, sys, time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests

A = "https://api.github.com"
REPO = "Kitsunee001/bestbot"
H = {"Accept": "application/vnd.github.raw+json", "User-Agent": "BestBot-phone"}
KEEP = ("Cache-Control", "Age", "X-Cache", "ETag", "X-RateLimit-Remaining", "Last-Modified")


def ask(name, method, url, **h):
    r = requests.request(method, url, headers={**H, **h}, timeout=20)
    b = datetime.now(timezone.utc)
    lag = (b - parsedate_to_datetime(r.headers["Date"])).total_seconds() if "Date" in r.headers else None
    print(f"{b:%H:%M:%S} {name:14} {r.status_code} now-Date {lag} s", {k: r.headers[k] for k in KEEP if k in r.headers}, flush=True)
    return r


file, ref = ("state/trades.json", "main")
if os.environ.get("GITHUB_ACTIONS"):
    file, ref = "state/trial_marker.json", "claude/ontime-trial-state"
url = f"{A}/repos/{REPO}/contents/{file}?ref={ref}"
ask("feed first", "GET", url)                                        # so that a cached copy exists before the push
if os.environ.get("GITHUB_ACTIONS"):
    mark = str(time.time())
    open("state/trial_marker.json", "w").write(json.dumps({"check": mark}))
    for c in (["git", "add", "state"], ["git", "commit", "-qm", "Probe"], ["git", "push", "-q", "-f", "origin", f"HEAD:refs/heads/{ref}"]):
        subprocess.run(c, check=True)
    print("pushed", datetime.now(timezone.utc))
for i in range(int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 9):
    ask("root HEAD", "HEAD", A)
    ask("rate_limit", "GET", A + "/rate_limit")
    r = ask("feed", "GET", url)
    s = ask("feed + time", "GET", f"{url}&t={time.time_ns()}")
    if os.environ.get("GITHUB_ACTIONS"):
        print("   shows the push:", mark in r.text, "| with a time in the address:", mark in s.text, flush=True)
    time.sleep(8)
