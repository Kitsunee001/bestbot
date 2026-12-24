"""Iteration 49: what really happened on the Capital.com account. READS ONLY: every request is a GET and no order method
is called. The output holds account results, so it stays out of the public repository (keep <folder> outside it).

  python research/iteration_49/01_account_read.py <folder> [--since 2026-12-01] [--server live|demo]

<folder>/account.json: the balance, the leverage set and allowed per kind of market, open positions, every day's activity (orders,
fills, stops) and transactions (results, overnight fees), and Capital.com's own bid and ask in the minute of each fill and
on US Tech 100 from every alert (logs/alerts) to the end of its session.
"""
import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from bot import capital_com as CC  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--since", type=date.fromisoformat, default=date(2026, 12, 1))
    ap.add_argument("--server", choices=("live", "demo"), default="live")
    a = ap.parse_args()
    if ROOT in a.folder.resolve().parents:
        raise SystemExit("Choose a folder outside the repository: this holds account results.")
    a.folder.mkdir(parents=True, exist_ok=True)
    api, now, notes = CC.CapitalCom(a.server), datetime.now(timezone.utc), []
    acts, txs, day = [], [], a.since
    while day <= now.date():
        x, y = f"{day}T00:00:00", min(f"{day}T23:59:59", f"{now:%Y-%m-%dT%H:%M:%S}")
        try:
            acts += api.request("GET", "/api/v1/history/activity", params={"from": x, "to": y, "detailed": "true"}).get("activities", [])
            txs += api.transactions(x, y)
        except CC.CapitalError as e:
            notes.append(f"{day}: {str(e)[:150]}")
        day += timedelta(days=1)
    quotes = {}
    for t in acts:
        if t.get("type") != "POSITION" or t.get("status") == "REJECTED" or not t.get("dateUTC"):
            continue
        m = datetime.fromisoformat(t["dateUTC"][:19]).replace(second=0)
        key = f"{t['epic']} {m:%Y-%m-%dT%H:%M}"
        if key in quotes:
            continue
        try:
            quotes[key] = api.request("GET", f"/api/v1/prices/{t['epic']}", params={
                "resolution": "MINUTE", "max": 5, "from": f"{m:%Y-%m-%dT%H:%M:%S}",
                "to": f"{m + timedelta(minutes=2):%Y-%m-%dT%H:%M:%S}"}).get("prices", [])
        except CC.CapitalError as e:
            quotes[key] = str(e)[:150]
    sessions = {}
    for line in (ROOT / "logs" / "alerts" / "alerts.jsonl").read_text().splitlines():
        t = json.loads(line)
        if t["kind"] != "us100" or t["utc"][:10] < str(a.since):
            continue
        m = datetime.fromisoformat(t["utc"][:19])
        m = m.replace(minute=m.minute // 30 * 30, second=0)
        try:
            sessions[f"{m:%Y-%m-%dT%H:%M}"] = api.request("GET", "/api/v1/prices/US100", params={
                "resolution": "MINUTE", "max": 1000, "from": f"{m:%Y-%m-%dT%H:%M:%S}", "to": f"{m:%Y-%m-%d}T21:00:00"}).get("prices", [])
        except CC.CapitalError as e:
            notes.append(f"session {m}: {str(e)[:150]}")
    held = [{"market": {k: (p.get("market") or {}).get(k) for k in ("epic", "instrumentType", "bid", "offer")},
             "position": {k: (p.get("position") or {}).get(k) for k in (
                 "dealId", "size", "direction", "level", "leverage", "createdDateUTC", "upl", "currency", "stopLevel", "profitLevel")}}
            for p in api.positions()]
    out = {"server": a.server, "read_utc": now.isoformat(timespec="seconds"), "since": str(a.since),
           "balances": [x.get("balance") for x in api.accounts()], "sessions": sessions,
           "leverages": api.preferences().get("leverages"), "positions": held, "activity": acts, "transactions": txs,
           "minutes": quotes, "problems": notes}
    f = a.folder / "account.json"
    f.write_text(json.dumps(out, indent=1))
    print(f"{f}: {len(acts)} activities, {len(txs)} transactions, {len(held)} open positions, {len(notes)} days not read")


if __name__ == "__main__":
    main()
