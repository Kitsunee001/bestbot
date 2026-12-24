"""Iteration 49: every US Tech 100 alert next to what the real account did, on Capital.com's own bid and ask. No orders.

  python research/iteration_49/03_alerts_and_fills.py <folder>/account.json      (from 01_account_read.py; not for the public repository)

Per alert: the broker's price at the half hour, the first fill afterwards (seconds late, what waiting cost), and the
result of the rule at the alert's stop, take-profit and 15:30 exit from that same fill, against what the trade made.
BestBot's own orders are the ones at the size the alert gives (0.001 contract at $20); larger ones were placed by hand.
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
T = datetime.fromisoformat


def rule_exit(bars: list, side: int, entry: float, sigma: float, start: datetime, end: datetime) -> tuple[float, str]:
    """The first of stop, take-profit and the end of the session after `start`, on the side of the quote that closes."""
    px = "bid" if side > 0 else "ask"
    stop, goal = entry * (1 - side * sigma), entry * (1 + side * 3 * sigma)
    last = entry
    for b in bars:
        t = T(b["snapshotTimeUTC"])
        if t <= start.replace(second=0):
            continue
        if t >= end:
            return b["openPrice"][px], "15:30"
        lo, hi, op = b["lowPrice"][px], b["highPrice"][px], b["openPrice"][px]
        worst, best = (lo, hi) if side > 0 else (hi, lo)
        if side * (worst - stop) <= 0:
            return (min(op, stop) if side > 0 else max(op, stop)), "stop"
        if side * (best - goal) >= 0:
            return goal, "take-profit"
        last = b["closePrice"][px]
    return last, "last price read"


def main() -> None:
    a = json.loads(Path(sys.argv[1]).read_text())
    alerts = [json.loads(x) for x in (ROOT / "logs" / "alerts" / "alerts.jsonl").read_text().splitlines()]
    acts = [x for x in a["activity"] if x["epic"] == "US100" and x["type"] == "POSITION" and x["status"] == "ACCEPTED"]
    deals: dict = {}
    for x in sorted(acts, key=lambda x: x["dateUTC"]):
        d = x["details"]
        if x["source"] != "SYSTEM":                         # a dividend row is not a fill
            deals.setdefault(x["dealId"], []).append((T(x["dateUTC"]), 1 if d["direction"] == "BUY" else -1, d["size"], d["level"], x["source"]))
    for al in alerts:
        if al["kind"] != "us100" or al["utc"][:10] < a["since"]:
            continue
        sent = T(al["utc"][:19])
        due = sent.replace(minute=sent.minute // 30 * 30, second=0)
        bars, side = a["sessions"].get(f"{due:%Y-%m-%dT%H:%M}") or [], al["new"]
        first = next((b for b in bars if T(b["snapshotTimeUTC"]) == due), None)
        want = first["openPrice"]["ask" if side > 0 else "bid"] if first else None
        end = due.replace(hour=20, minute=30)               # 15:30 New York in winter
        print(f"{due:%d %b %H:%M} UTC {'long' if side > 0 else 'short'}: published {(sent - due).total_seconds():.0f} s after the half hour; Capital.com's price at the half hour {want}")
        if want:
            x, why = rule_exit(bars, side, want, al["sigma"], due - timedelta(minutes=1), end)
            print(f"   the rule on time: out at {x:.1f} ({why}), {side * (x / want - 1):+.2%}")
        near = [(k, f) for k, f in deals.items() if timedelta(0) <= f[0][0] - sent <= timedelta(minutes=25) and f[0][1] == side]
        for _k, f in near:
            t, _, size, level, _src = f[0]
            who = "BestBot" if size <= 0.001 else "by hand"
            line = f"   {who}: {size} contract {(t - due).total_seconds():.0f} s after the half hour at {level}"
            line += f", waiting cost {side * (level / want - 1) * 1e4:+.1f} bp" if want else ""
            if len(f) > 1:
                line += f"; closed {f[1][0]:%d %b %H:%M} by {f[1][4]} at {f[1][3]}, {side * (f[1][3] / level - 1):+.2%}, {side * (f[1][3] - level) * size:+.2f} USD"
            x, why = rule_exit(bars, side, level, al["sigma"], t, end)
            print(line + f"; the rule from this fill {side * (x / level - 1):+.2%} ({why})")
        if not near:
            print("   no real trade followed it")


if __name__ == "__main__":
    main()
