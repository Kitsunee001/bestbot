"""The orders the hosted copy would place, published for the phone app (2026-12-15; the user: "they place trades
automatically and send me the notification on my phone").

The hosted copy has no broker connection, so its passes call the executor with ex=None and nothing happens. Here
those calls are also written to state/trades.json, which the hosted workflow commits with the rest of state/. The
phone app (phone/follower.py) reads that file and places the same orders on the user's account with the PC's own
Executor, after checking Capital.com's activity history so that nothing the PC (or the user) already did is done
twice. Signals, sizes and limits are exactly the PC's; only the place that sends the order differs.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "state" / "trades.json"
KEEP = 60                                   # about a week of decisions
NY = "America/New_York"


def load(path: Path | None = None) -> list[dict]:
    try:
        return json.loads((path or FILE).read_text()).get("intents", [])
    except (OSError, ValueError):
        return []


def record(market: str, target: float, usd: float, reason: str, due: pd.Timestamp, stop_frac: float | None = None,
           profit_frac: float | None = None, spread_bp: float | None = None, path: Path | None = None, **more) -> dict:
    """Append one order decision (once: the id is the market, the decision's due time and the target)."""
    path = path or FILE
    due_utc = pd.Timestamp(due).tz_convert("UTC").floor("s")
    row = {"id": f"{market} {due_utc.isoformat()} {float(target):+.6f}", "market": market, "target": float(target),
           "usd": round(float(usd), 2), "due": due_utc.isoformat(),
           "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "reason": reason,
           "stop_frac": stop_frac, "profit_frac": profit_frac, "max_spread_bp": spread_bp, **more}
    rows = load(path)
    if all(r.get("id") != row["id"] for r in rows):
        rows.append(row)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"updated": row["utc"], "intents": rows[-KEEP:]}, indent=1))
        tmp.replace(path)
    return row


def safely(fn, *a) -> None:
    """Publishing never stops the alerts: a failure is printed and the pass goes on."""
    try:
        fn(*a)
    except Exception as e:
        print(f"  phone orders file not updated ({type(e).__name__}: {e})", flush=True)


def install(A, s: dict) -> None:
    """Hosted runs only: record what bot.alerts' trade() and brackets.bracket_order() would send (they still run)."""
    from bestbot_core import brackets
    trade, order = A.trade, brackets.bracket_order
    spread = s["max_spread_bp"]

    def recorded_trade(ex, key, name, target, usd, reason, stop_frac=None):
        if ex is None:
            now = pd.Timestamp.now(tz="UTC")
            # Bitcoin, ether and XRP decide once a day, but every hosted run repeats them (2026-12-19: 20-26 identical
            # intents a day each, every one a login and three reads on the phone). Their due time is the UTC day, so a
            # repeat has the same id and isn't published again; a new target, or the next day, still is.
            due = now.floor("D") if key != "us100" else now
            safely(lambda: record(key, target, usd, reason, due, stop_frac, None, spread.get(key)))
        return trade(ex, key, name, target, usd, reason, stop_frac)

    def entry(new, usd, info, stop_k, target_r):
        frac = stop_k * info["sigma"]
        day = pd.Timestamp.now(tz=NY).date()
        due = pd.Timestamp(f"{day} {info['time']}").tz_localize(NY)
        # the phone closes its own trade at this time if no close order reached it (2026-12-23); after the normal close
        by = pd.Timestamp(f"{day} {'15:50' if s.get('us100_exit_time') == '15:30' else '15:57'}").tz_localize(NY)
        record("us100", new, usd, f"{info['time']} New York check: {A.WORD[new]} with a stop-loss and a "
               f"1:{target_r:g} take-profit", due, frac, target_r * frac, spread.get("us100"),
               close_by=by.tz_convert("UTC").isoformat(), data_utc=info.get("data_utc"), leverage=s.get("lev_us"),
               signal_price=info.get("price"), signal_symbol="QQQ")

    def recorded_order(ex, s2, new, usd, info, stop_k, target_r):
        if ex is None:
            safely(entry, new, usd, info, stop_k, target_r)
        return order(ex, s2, new, usd, info, stop_k, target_r)

    A.trade, brackets.bracket_order = recorded_trade, recorded_order
