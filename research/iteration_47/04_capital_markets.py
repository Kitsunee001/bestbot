"""Iteration 47: what this Capital.com account offers, and the broker's own bid and ask prices. READS ONLY: every
request is a GET, no order method is called, and of the account only its leverage per kind of market is read (iteration 48:
QQQ is worth holding only at 1:1); balance, name and positions are never asked for.

  python research/iteration_47/04_capital_markets.py <folder> [--server live|demo]      (credentials: the usual environment variables,
                                                                                    or --ask for a window)

<folder>/markets.json      every market the account lists: spread now, smallest size, margin, overnight fee, hours
<folder>/qqq.json          QQQ's terms, and the leverage set on the account per kind of market
<folder>/US100_1m.csv      US100 minutes, bid and ask, New York sessions, as far back as the server answers (at most 60)
<folder>/coins_1m.csv      BTCUSD, ETHUSD, XRPUSD around their daily order (00:15-01:15 UTC), last 30 days
<folder>/oil_15m.csv       OIL_CRUDE, 15-minute bid and ask, as far back as the server answers (at most about 3 years)
"""
import argparse
import csv
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from bot import capital_com as CC  # noqa: E402
from bot import p0 as P  # noqa: E402


def compact(m: dict) -> dict:
    i, r, s = m.get("instrument") or {}, m.get("dealingRules") or {}, m.get("snapshot") or {}
    v = lambda k: (r.get(k) or {}).get("value")
    bid, ask = s.get("bid"), s.get("offer")
    return {"epic": i.get("epic"), "name": i.get("name"), "type": i.get("type"), "currency": i.get("currency"),
            "status": s.get("marketStatus"), "bid": bid, "ask": ask,
            "spread_bp": round((ask / bid - 1) * 1e4, 2) if bid and ask else None,
            "lot": i.get("lotSize"), "min_size": v("minDealSize"), "step": v("minSizeIncrement"),
            "min_value": round(v("minDealSize") * ask * (i.get("lotSize") or 1), 4) if v("minDealSize") and ask else None,
            "margin_pct": i.get("marginFactor"), "overnight": i.get("overnightFee"), "hours": i.get("openingHours"),
            "country": i.get("country"), "guaranteed_stop": i.get("guaranteedStopAllowed"), "updated": s.get("updateTime")}


def minutes(api, epic: str, a: datetime, b: datetime, resolution: str = "MINUTE") -> list:
    f = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S")
    x = api.request("GET", f"/api/v1/prices/{epic}", params={"resolution": resolution, "max": 1000, "from": f(a), "to": f(b)})
    return [[epic, p["snapshotTimeUTC"], *(p[k][side] for k in ("openPrice", "highPrice", "lowPrice", "closePrice")
                                         for side in ("bid", "ask")), p.get("lastTradedVolume")] for p in x.get("prices", [])]


def save(f: Path, rows: list) -> None:
    with open(f, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["epic", "utc", "open_bid", "open_ask", "high_bid", "high_ask", "low_bid", "low_ask", "close_bid", "close_ask", "volume"])
        w.writerows(rows)
    print(f"{f.name}: {len(rows)} minutes", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--server", choices=("live", "demo"), default="live")
    ap.add_argument("--ask", action="store_true", help="a window asks for the API details and keeps them in memory only")
    a = ap.parse_args()
    a.folder.mkdir(parents=True, exist_ok=True)
    env = os.environ
    if a.ask:
        from bot.live_ready import form
        env = form(f"BestBot: read prices and leverage only ({a.server} account), no orders", "Read")
        if env is None:
            raise SystemExit("Nothing was read.")
    api = CC.CapitalCom(a.server, env=env)
    found = [m["epic"] for m in api.request("GET", "/api/v1/markets", params={"searchTerm": "QQQ"}).get("markets", [])]
    terms = [compact(m) for m in api.request("GET", "/api/v1/markets", params={"epics": ",".join(found[:50])}
                                             ).get("marketDetails", [])] if found else []
    lev = {k: (v or {}).get("current") for k, v in (api.preferences().get("leverages") or {}).items()}
    (a.folder / "qqq.json").write_text(json.dumps({"server": a.server, "markets": terms, "leverage": lev}, indent=1))
    print(f"qqq.json: {len(terms)} markets match QQQ; leverage for shares {lev.get('SHARES')}:1", flush=True)
    listed = [m["epic"] for m in api.request("GET", "/api/v1/markets").get("markets", [])]
    out = []
    for k in range(0, len(listed), 50):
        out += [compact(m) for m in api.request("GET", "/api/v1/markets", params={"epics": ",".join(listed[k:k + 50])}
                                                ).get("marketDetails", [])]
    now = datetime.now(timezone.utc)
    (a.folder / "markets.json").write_text(json.dumps({"server": a.server, "read_utc": now.isoformat(timespec="seconds"),
                                                       "listed": len(listed), "markets": out}))
    print(f"markets.json: {len(out)} of {len(listed)} listed markets", flush=True)

    rows, day = [], pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
    for _ in range(60):
        day = P.nyse.previous_session(day)
        t = (day.tz_localize("America/New_York") + pd.Timedelta(minutes=570)).tz_convert("UTC").to_pydatetime()
        try:
            got = minutes(api, "US100", t, t + timedelta(minutes=390))
        except CC.CapitalError as e:                        # older than the server keeps
            print(f"US100 {day.date()}: {str(e)[:120]}")
            break
        if not got:
            break
        rows += got
    save(a.folder / "US100_1m.csv", sorted(rows, key=lambda r: r[1]))
    rows = []
    for epic in ("BTCUSD", "ETHUSD", "XRPUSD"):
        for n in range(30):
            t = now.replace(hour=0, minute=15, second=0, microsecond=0) - timedelta(days=n)
            try:
                rows += minutes(api, epic, t, t + timedelta(hours=1))
            except CC.CapitalError as e:
                print(f"{epic} {t.date()}: {str(e)[:120]}")
                break
    save(a.folder / "coins_1m.csv", rows)
    rows, end = [], now
    for _ in range(110):                                    # 10 days are at most 960 bars; the server gives 1,000
        try:
            got = minutes(api, "OIL_CRUDE", end - timedelta(days=10), end, "MINUTE_15")
        except CC.CapitalError as e:                        # older than the server keeps
            print(f"OIL_CRUDE before {end.date()}: {str(e)[:120]}")
            break
        if not got:
            break
        rows, end = rows + got, end - timedelta(days=10)
    save(a.folder / "oil_15m.csv", sorted({r[1]: r for r in rows}.values(), key=lambda r: r[1]))


if __name__ == "__main__":
    main()
