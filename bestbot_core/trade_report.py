"""Every trade of the real account, with who opened it (2026-12-25). Reads files only: it never connects and never trades.

  python -m bestbot_core.trade_report <folder>/account.json [--orders orders.jsonl] [--since D] [--until D] [--out <folder>]

account.json comes from research/iteration_49/01_account_read.py, orders.jsonl from the app's "Share the order log".
The output holds account results, so --out refuses a folder inside this (public) repository.

WHO OPENED IT, in this order; what the files can't settle is called uncertain, never guessed:
  bestbot      the deal is in BestBot's own order log
  after alert  US Tech 100, same direction, within 25 minutes of an alert, larger than BestBot's order: by hand
  uncertain    origin unknown: BestBot's size after an alert but not in a log, or opened within a second of another market (one tool probably sent both)
  manual       no BestBot signal asked for it, so placed by hand or by another program
Trades of the real and the demo server are never in one table, and no backtest or simulated trade is ever read here.
"""
from __future__ import annotations

import argparse
import csv
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from bestbot_core import telemetry as T
from bot import capital_com as CC

ROOT = Path(__file__).resolve().parents[1]
NY = ZoneInfo("America/New_York")
WHO = {"bestbot": "BestBot order, confirmed", "after alert": "by hand, after a BestBot signal",
       "uncertain": "origin unknown", "manual": "no BestBot signal"}
BESTBOT_US_LOT = 0.001                 # what every US Tech 100 alert so far asked for (account_usd 20)
ALERT_MINUTES, ENTRY_MINUTES = 25, 20  # matched to an alert; still inside the strategy's own entry window
SIZES = ((10, "under $10"), (25, "$10 to $25"), (float("inf"), "$25 and over"))


def half_hour(t: datetime) -> datetime:
    return t.replace(minute=t.minute // 30 * 30, second=0, microsecond=0)


def deals(account: dict) -> list[dict]:
    """One row per deal opened since the read began: its opening and closing fills, as Capital.com recorded them."""
    seen, by = set(), {}
    for x in sorted(account["activity"], key=lambda x: x["dateUTC"]):
        d = x.get("details") or {}
        key = (x["dateUTC"], x.get("dealId"), x.get("source"), d.get("direction"))
        if x.get("type") != "POSITION" or x.get("status") != "ACCEPTED" or x.get("source") == "SYSTEM" or key in seen:
            continue                                        # SYSTEM: a dividend row, not a fill
        seen.add(key)
        by.setdefault(x["dealId"], []).append({"t": T.utc(x["dateUTC"]), "epic": x["epic"], "source": x["source"], **d})
    return [{"deal": k, "open": f[0], "close": f[-1] if len(f) > 1 else None} for k, f in by.items()
            if f[0].get("openPrice") is None]               # a close whose opening is older than the read


def equity_at(account: dict, when: datetime) -> float | None:
    """The balance then: today's, less every processed transaction since."""
    try:
        now = float(account["balances"][0]["balance"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return round(now - sum(CC.tx_amount(t) for t in account["transactions"]
                           if t.get("status", "PROCESSED") == "PROCESSED" and (CC.tx_time(t) or when) > when), 2)


def rules(d: dict, alert: dict | None) -> tuple[str, str]:
    """Whether a trade after an alert kept to the rule: entry window, size, and a way out that the rule has."""
    if alert is None:
        return "no signal", ""
    o, c, broken = d["open"], d["close"], []
    if (o["t"] - half_hour(alert["t"])) > timedelta(minutes=ENTRY_MINUTES):
        broken.append(f"entered later than {ENTRY_MINUTES} minutes")
    if o["size"] > BESTBOT_US_LOT * 1.0001:
        broken.append(f"{o['size'] / BESTBOT_US_LOT:.0f} times the size")
    if c is None:
        return ("no" if broken else "so far"), "; ".join(broken)
    ny = c["t"].astimezone(NY)
    if ny.date() != o["t"].astimezone(NY).date():
        broken.append("held overnight")
    elif c["source"] == "USER" and not (15, 25) <= (ny.hour, ny.minute) <= (16, 0):
        broken.append("closed by hand before the stop-loss, the take-profit or the end of the day")
    return ("no" if broken else "yes"), "; ".join(broken)


def trades(account: dict, log: list[dict] = (), alerts: list[dict] = ()) -> list[dict]:
    kind = "broker-" + account["server"]
    recs = {r["position_id"]: r for r in T.records(list(log), account["transactions"]) if r["result_type"] == kind}
    signals = [{**a, "t": T.utc(a["utc"])} for a in alerts if a.get("kind") == "us100" and a.get("new")]
    ds, out = deals(account), []
    nights = {(x["dateUTC"], x["dealId"]): float((x.get("details") or {}).get("swap") or 0) for x in account["activity"]
              if x.get("type") == "SWAP"}                   # the fee's own transaction doesn't say which deal it is for
    for d in ds:
        o, c = d["open"], d["close"]
        side = 1 if o["direction"] == "BUY" else -1
        near = [a for a in signals if o["epic"] == "US100" and a["new"] == side
                and timedelta(0) <= o["t"] - a["t"] <= timedelta(minutes=ALERT_MINUTES)]
        alert, rec = (near[-1] if near else None), recs.get(d["deal"])
        twin = any(x["open"]["epic"] != o["epic"] and abs(x["open"]["t"] - o["t"]) < timedelta(seconds=1) for x in ds)
        if rec:
            who, why = "bestbot", "in BestBot's order log"
        elif alert and o["size"] > BESTBOT_US_LOT * 1.0001:
            who, why = "after alert", "larger than BestBot's order"
        elif alert:
            who, why = "uncertain", "BestBot's size after its alert, but no order log to confirm it"
        elif twin:
            who, why = "uncertain", "opened within a second of another market, so one tool probably sent both; no BestBot signal"
        else:
            who, why = "manual", "no BestBot signal at that time"
        bar = (account.get("minutes") or {}).get(f"{o['epic']} {o['t']:%Y-%m-%dT%H:%M}")
        q = bar[0]["openPrice"] if isinstance(bar, list) and bar else None
        first = ((account.get("sessions") or {}).get(f"{half_hour(alert['t']):%Y-%m-%dT%H:%M}") or [None])[0] if alert else None
        want = first["openPrice"]["ask" if side > 0 else "bid"] if first else None
        mine = [t for t in account["transactions"] if t.get("dealId") == d["deal"]]
        money = lambda k: sum(CC.tx_amount(t) for t in mine if t.get("transactionType") == k)
        ok, broken = rules(d, alert)
        r = rec or {}
        out.append({
            "result_type": kind, "deal": d["deal"], "who": who, "why": why, "market": o["epic"],
            "strategy": r.get("strategy") or ("US Tech 100 breakout" if alert else "none"),
            "direction": o["direction"], "size": o["size"], "notional": round(o["size"] * o["level"], 2),
            "account_usd": equity_at(account, o["t"]),
            "signal_utc": r.get("signal_utc") or (half_hour(alert["t"]).isoformat() if alert else None),
            "decision_utc": r.get("published_utc") or (alert["utc"] if alert else None),
            "submitted_utc": r.get("sent_utc"), "filled_utc": o["t"].isoformat(timespec="milliseconds"),
            "signal_price": r.get("signal_price") or (alert or {}).get("price"), "broker_price_at_signal": want,
            "requested_price": r.get("submission_price"), "fill_price": o["level"],
            "waiting_cost_bp": round(side * (o["level"] / want - 1) * 1e4, 2) if want else None,
            "slippage_bp": r.get("slippage_bp"),
            "spread_bp": r["spread_bp"] if r.get("spread_bp") is not None else
            round((q["ask"] - q["bid"]) / o["level"] * 1e4, 2) if q else None,
            "spread_from": "order log" if r.get("spread_bp") is not None else "start of that minute" if q else None,
            "overnight": round(sum(v for (_, k), v in nights.items() if k == d["deal"]), 2), "exit_utc": c["t"].isoformat(timespec="milliseconds") if c else None,
            "exit_price": c["level"] if c else None,
            "exit_by": {"SL": "stop-loss", "TP": "take-profit"}.get(c["source"], "an order") if c else "still open",
            "return_bp": round(side * (c["level"] / o["level"] - 1) * 1e4, 1) if c else None,
            "pnl": round(money("TRADE"), 2) if c else None, "followed_rules": ok, "broken": broken})
    return out


def group(rows: list[dict], key) -> list[tuple]:
    """(group, trades, won, P/L, overnight) of the closed trades."""
    g: dict = {}
    for r in rows:
        if r["pnl"] is not None:
            g.setdefault(key(r), []).append(r)
    return [(k, len(v), sum(x["pnl"] > 0 for x in v), sum(x["pnl"] for x in v), sum(x["overnight"] for x in v))
            for k, v in sorted(g.items(), key=lambda kv: str(kv[0]))]


def bucket(usd: float | None) -> str:
    return "unknown" if usd is None else next(name for top, name in SIZES if usd < top)


def report(rows: list[dict], log: list[dict] = ()) -> str:
    if len({r["result_type"] for r in rows}) > 1:
        raise ValueError("results of different kinds are never combined")
    if not rows:
        return "No trade in this period."
    real = rows[0]["result_type"] == "broker-live"
    out = [f"# {'Real money' if real else 'DEMO MONEY'}: {len(rows)} trades, "
           f"{min(r['filled_utc'] for r in rows)[:10]} to {max(r['filled_utc'] for r in rows)[:10]}", ""]
    if not log:
        out += ["No BestBot order log was given, so no trade can be confirmed as BestBot's.", ""]
    for title, key in (("Who opened it", lambda r: WHO[r["who"]]), ("Market", lambda r: f"{r['market']}, {WHO[r['who']]}"),
                       ("Strategy", lambda r: f"{r['strategy']}, {WHO[r['who']]}"),
                       ("Account at the time", lambda r: f"{bucket(r['account_usd'])}, {WHO[r['who']]}"),
                       ("Week", lambda r: f"from {(d := date.fromisoformat(r['filled_utc'][:10])) - timedelta(days=d.weekday())}, {WHO[r['who']]}")):
        out += [f"| {title} | closed | won | P/L | overnight |", "|---|---:|---:|---:|---:|"]
        out += [f"| {k} | {n} | {w} | {p:+.2f} | {s:+.2f} |" for k, n, w, p, s in group(rows, key)] + [""]
    own = [r for r in rows if r["who"] == "bestbot" and r["pnl"] is not None]
    fine = [r for r in rows if r["followed_rules"] == "yes" and r["pnl"] is not None]
    out += [f"Kept to the strategy's rules in full: {sum(r['who'] == 'bestbot' for r in fine)} confirmed BestBot trades and "
            f"{sum(r['who'] == 'uncertain' for r in fine)} of unknown origin. Only the confirmed ones measure the strategy.", ""]
    if len(own) < 30:
        out += [f"BestBot has {len(own)} confirmed closed trades here. That is too few to say whether a strategy makes money.", ""]
    after = [r["waiting_cost_bp"] for r in rows if r["waiting_cost_bp"] is not None]
    if after:
        out += [f"Price paid against the broker's at the half hour, {len(after)} trades: median {np.median(after):+.1f} bp, "
                f"worst {max(after):+.1f} bp (positive is worse).", ""]
    if log:
        out += ["## BestBot's order log", "", *T.report(list(log)).splitlines(), ""]
        said = [r for r in log if r.get("action") == "SIGNAL"]
        out += [f"Signals the app handled: {len(said)}."] + [
            f"- {str(r.get('handled_utc'))[:19]} {r.get('strategy')}: target {r.get('target')}, holds {r.get('held_after')}: {r.get('outcome')}"
            for r in said if r.get("epic") == "US100" or r.get("target")] + [""]
    out += ["## Trades that followed a BestBot signal", ""]
    for r in rows:
        if r["signal_utc"]:
            out += [f"- {r['filled_utc'][:19]} {r['direction']} {r['size']:g} {r['market']} at {r['fill_price']}: {WHO[r['who']]} "
                    f"({r['why']}); out at {r['exit_price']} by {r['exit_by']}, {r['return_bp']} bp, P/L {r['pnl']}; rules followed: {r['followed_rules']}"
                    + (f" ({r['broken']})" if r["broken"] else "")]
    return "\n".join(out) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Who opened each real trade, and what it made. Reads files only.")
    ap.add_argument("account", type=Path)
    ap.add_argument("--orders", type=Path)
    ap.add_argument("--since", type=date.fromisoformat, default=date.min)
    ap.add_argument("--until", type=date.fromisoformat, default=date.max)
    ap.add_argument("--out", type=Path, help="a folder outside the repository for trades.csv and report.md")
    a = ap.parse_args(argv)
    if a.out and (ROOT == a.out.resolve() or ROOT in a.out.resolve().parents):
        raise SystemExit("Choose a folder outside the repository: this holds account results.")
    alerts = [json.loads(x) for x in (ROOT / "logs" / "alerts" / "alerts.jsonl").read_text(encoding="utf-8").splitlines()]
    log = T.read_log(a.orders) if a.orders else []
    account = json.loads(a.account.read_text())
    rows = [r for r in trades(account, log, alerts) if a.since <= date.fromisoformat(r["filled_utc"][:10]) <= a.until]
    text = report(rows, [r for r in log if T.kind_of(r) == "broker-" + account["server"]])
    if a.out and rows:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.md").write_text(text, encoding="utf-8")
        with open(a.out / "trades.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, rows[0])
            w.writeheader()
            w.writerows(rows)
    print(text)


if __name__ == "__main__":
    main()
