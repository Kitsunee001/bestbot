"""Iteration 49: one day of live US Tech 100 checks, from the hosted bot's own log. Run it on main after the session.

  git pull; python research/iteration_49/02_on_time_day.py 2026-12-28 [account.json of 01_account_read.py] [orders.jsonl shared from the app]

Per check: seconds after the half hour at which the data was read, the decision was computed and the order was published
(the commit that put it on main), and whether the decision recomputed from its own logged inputs is the same. With
account.json: each decision that wanted a trade next to the account's fill on US100 and the broker's bid and ask then.
With the app's log: what the app did with it. A check that ran, a signal, an order and a fill are counted apart.
Median, 95th percentile and worst case, never averages.
"""
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from bestbot_core import decisions as D  # noqa: E402
from bestbot_core import telemetry as T  # noqa: E402

NY, UTC = ZoneInfo("America/New_York"), ZoneInfo("UTC")


def published(day: str) -> dict:
    """order id -> when the commit that holds it was made."""
    shas = subprocess.run(["git", "log", "--reverse", "--format=%H %cI", f"--since={day}T00:00:00Z", "--", "state/trades.json"],
                          cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    out = {}
    for line in filter(None, shas):
        sha, when = line.split()
        text = subprocess.run(["git", "show", f"{sha}:state/trades.json"], cwd=ROOT, capture_output=True, text=True).stdout
        for i in json.loads(text)["intents"]:
            out.setdefault(i["id"], (i, datetime.fromisoformat(when)))
    return out


def main() -> None:
    day = sys.argv[1]
    f = ROOT / "logs" / "decisions" / f"{day}.jsonl"
    rows = [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
    rows = [r for r in rows if r["market"] == "us100"]
    print(f"{day}: {len(rows)} US Tech 100 rows; the log's chain of hashes {'holds' if f.exists() and D.verify(f) else 'is BROKEN or missing'}")
    ours = [(i, t) for i, t in published(day).values() if i["market"] == "us100" and i["due"][:10] == day]
    orders = {i["due"][:16]: (i, t) for i, t in ours if i["target"]}
    orders_out = [(i, t) for i, t in ours if not i["target"]]
    fills = json.loads(Path(sys.argv[2]).read_text()) if len(sys.argv) > 2 else {"activity": [], "minutes": {}}
    log = [r for r in T.read_log(Path(sys.argv[3])) if r["utc"][:10] == day] if len(sys.argv) > 3 else []
    app = {r.get("signal_id"): r for r in log if r.get("action") == "SIGNAL"} if len(sys.argv) > 3 else None
    real = {r["signal_id"]: r for r in T.records(log)}
    seen = Counter()
    delays = {k: [] for k in ("run ready", "data read", "computed", "published", "app saw it", "order sent", "acknowledged", "filled")}
    said = lambda i: ("log not given" if app is None else "NEVER SAW IT" if i not in app else
                      f"seen {app[i]['signal_seen_utc'][11:19]} UTC, {app[i]['outcome']}, then held {app[i]['held_after']}")
    for r in rows:
        if "decision_due_ny" not in r:                      # a note beside a check: the end-of-day close, a trade held back
            print(f"  {r['logged_utc'][11:19]} UTC  {r['status']}: {r['why']}")
            continue
        due = datetime.fromisoformat(r["decision_due_ny"]).replace(tzinfo=NY).astimezone(UTC)
        late = lambda x: None if not x else round((datetime.fromisoformat(x) - due).total_seconds(), 1)
        same = "no decision" if "intended" not in r else "same" if D.replay(r) == r["intended"] else "DIFFERENT"
        order, when = orders.get(due.isoformat()[:16], (None, None))
        o, a = real.get((order or {}).get("id"), {}), (app or {}).get((order or {}).get("id"), {})
        at = lambda x: late(T.utc(x) and T.utc(x).isoformat())
        t = {"run ready": late(r.get("process_start_utc")), "data read": late(r.get("data_utc")), "computed": late(r.get("computed_utc")),
             "published": late(when and when.isoformat()), "app saw it": at(a.get("signal_seen_utc")), "order sent": at(o.get("sent_utc")),
             "acknowledged": at(o.get("acknowledged_utc")), "filled": at(o.get("executed_utc"))}
        for k, v in t.items():
            delays[k] += [v] if v is not None else []
        print(f"  {due:%H:%M} UTC  {r['status']:10}  {r.get('signal', '-'):5}  recomputed: {same}; seconds after the half hour: "
              + ", ".join(f"{k} {v}" for k, v in t.items() if v is not None))
        seen["checks"] += 1
        seen["without a decision"] += "intended" not in r
        if order:
            row = (app or {}).get(order["id"])
            print("        the app: " + said(order["id"]))
            seen["orders published"] += 1
            seen["handled by the app"] += row is not None
            seen["filled"] += "filled" in (row or {}).get("outcome", "")
            near = [a for a in fills["activity"] if a.get("epic") == "US100" and a.get("type") == "POSITION" and
                    timedelta(0) <= datetime.fromisoformat(a["dateUTC"][:19]).replace(tzinfo=UTC) - due < timedelta(minutes=25)]
            print(f"        order {order['target']:+g} at QQQ {order.get('signal_price')} x {order.get('index_per_share')}"
                  f"; fills: {[(a['dateUTC'], a.get('source'), (a.get('details') or {}).get('level')) for a in near] or 'none read'}")
    for i, t in orders_out:
        print(f"  end-of-day close published {t.astimezone(UTC):%H:%M:%S} UTC (the rule: 20:30 in winter); the app: {said(i['id'])}")
    for r in log:
        if r.get("action") in ("START", "LOOKS", "PROBLEM", "REPLACED"):
            print("  app, " + ", ".join(f"{k} {v}" for k, v in r.items() if k not in ("server", "result_type", "leverages")))
    print("Counted apart: " + (", ".join(f"{v} {k}" for k, v in seen.items()) or "no check ran (weekend, holiday or half day)") + ". A full day has 12 checks.")
    for k, v in delays.items():
        if v:
            print(f"{k:10} after the half hour: median {np.median(v):.1f} s, p95 {np.percentile(v, 95):.1f}, worst {max(v):.1f} ({len(v)})")


if __name__ == "__main__":
    main()
