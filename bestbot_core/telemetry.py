"""Execution telemetry (2026-12-23): one record per order, from the signal to the result, and how long each step took.

It reads what is already written: BestBot's order log (the phone's "Share the order log" file, or the PC's
logs/capital/orders.jsonl) and, if given, Capital.com's transactions. It never connects to anything and never trades.
A value nobody recorded stays empty ("not recorded"); nothing is estimated.

KINDS OF RESULT, never added together (summary() refuses a mix):
  backtest      the engines on historical prices
  simulated     bestbot_core/shadow.py: a live signal, an assumed order, no broker
  paper         paper accounts (bestbot_core/mix_paper.py and the others)
  broker-demo   real orders on Capital.com's demo account
  broker-live   real orders with real money

  python -m bestbot_core.telemetry --orders orders.jsonl [--transactions transactions.json] [--json]
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from bestbot_core.performance import ASSUMED_BP
from bot import capital_com as CC

NY = ZoneInfo("America/New_York")
KINDS = ("backtest", "simulated", "paper", "broker-demo", "broker-live")
# step: (from, to). Each is a field of record(); seconds.
STEPS = {"bar end -> prices received": ("signal_utc", "data_utc"),
         "prices received -> published": ("data_utc", "published_utc"),
         "published -> seen by the phone": ("published_utc", "seen_utc"),
         "seen -> order sent": ("seen_utc", "sent_utc"),
         "order sent -> executed": ("sent_utc", "executed_utc"),
         "TOTAL bar end -> executed": ("signal_utc", "executed_utc")}


def utc(x) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def read_log(path: Path) -> list[dict]:
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:                                  # a line cut off when the app was killed
            continue
    return rows


def kind_of(row: dict) -> str | None:
    """Rows written before 2026-12-23 name only the server."""
    k = row.get("result_type") or (f"broker-{row['server']}" if row.get("server") else None)
    return k if k in KINDS else None


def record(row: dict, txs: list[dict] = (), closes: dict | None = None) -> dict:
    """One accepted opening order as a trade record, with its close if BestBot closed it."""
    deal = row.get("position_id") or row.get("dealId")
    close = (closes or {}).get(deal)
    mine = [t for t in txs if deal and t.get("dealId") == deal]
    money = lambda kinds: (sum(CC.tx_amount(t) for t in mine if t.get("transactionType") in kinds)
                           if any(t.get("transactionType") in kinds for t in mine) else None)
    pnl = money({"TRADE"})
    ack = utc(row.get("sent_utc"))
    size, level = row.get("size"), row.get("level")
    return {"result_type": kind_of(row), "strategy": row.get("strategy"), "market": row.get("epic"),
            "signal_id": row.get("signal_id"), "signal_utc": row.get("signal_due_utc"),
            "data_utc": row.get("signal_data_utc"), "published_utc": row.get("signal_published_utc"),
            "seen_utc": row.get("signal_seen_utc"), "sent_utc": row.get("sent_utc"),
            "executed_utc": row.get("broker_time"),
            "acknowledged_utc": datetime.fromtimestamp(ack.timestamp() + row["latency_ms"] / 1e3, timezone.utc)
            .isoformat(timespec="milliseconds") if ack and row.get("latency_ms") is not None else None,
            "signal_price": row.get("signal_price"), "signal_symbol": row.get("signal_symbol"),
            "submission_price": row.get("requested"), "execution_price": level, "slippage_bp": row.get("slippage_bp"),
            "spread_bp": row.get("spread_bp"), "direction": row.get("direction"), "size": size,
            "notional": round(size * level, 4) if size and level else None, "leverage": row.get("leverage"),
            "stop_loss": row.get("stopLevel"), "take_profit": row.get("profitLevel"), "position_id": deal,
            "exit_utc": (close or {}).get("broker_time"), "exit_price": (close or {}).get("level"),
            "exit_reason": close["reason"] if close else ("at the broker: stop-loss, take-profit or by hand"
                                                          if pnl is not None else None),
            "realized_pnl": pnl, "overnight_financing": money({"SWAP"}),
            "fees": money({"TRADE_COMMISSION", "TRADE_COMMISSION_GSL", "FX_COMMISSION"})}


def records(rows: list[dict], txs: list[dict] = ()) -> list[dict]:
    ok = [r for r in rows if r.get("dealStatus") == "ACCEPTED" and kind_of(r)]
    # The closing row's dealId is the closed deal's: bot/capital_com.py closes whole deals only.
    closes = {r.get("position_id") or r.get("dealId"): r for r in rows if r.get("action") == "ENDED"
              or (r.get("action") == "CLOSE" and r.get("dealStatus") == "ACCEPTED")}     # ENDED: at the broker (app 1.14)
    return [record(r, txs, closes) for r in ok if r.get("action") == "OPEN"]


def steps(rec: dict) -> dict:
    """Seconds of each step that was recorded at both ends."""
    out = {}
    for name, (a, b) in STEPS.items():
        x, y = utc(rec.get(a)), utc(rec.get(b))
        if x and y:
            out[name] = (y - x).total_seconds()
    return out


def summary(recs: list[dict]) -> dict:
    """Median, 95th percentile and worst case of every step, the slippage and the spread, for one kind of result."""
    kinds = {r.get("result_type") for r in recs}
    if len(kinds) > 1 or not kinds <= set(KINDS):
        raise ValueError(f"results of different kinds are never combined: {sorted(map(str, kinds))}")
    cols: dict = {}
    for r in recs:
        for k, v in {**steps(r), "slippage_bp": r.get("slippage_bp"), "spread_bp": r.get("spread_bp")}.items():
            if v is not None:
                cols.setdefault(k, []).append(float(v))
    pnl = [r["realized_pnl"] for r in recs if r.get("realized_pnl") is not None]
    return {"result_type": next(iter(kinds), None), "trades": len(recs), "closed_with_a_result": len(pnl),
            "realized_pnl": sum(pnl) if pnl else None,
            "values": {k: {"n": len(v), "median": float(np.median(v)), "p95": float(np.percentile(v, 95)),
                           "worst": max(v)} for k, v in cols.items()}}


def outcomes(rows: list[dict]) -> dict:
    """What became of every order or decision in the log, counted."""
    n = {"accepted": 0, "rejected": 0, "no answer": 0, "settled later": 0, "not sent": 0}
    for r in rows:
        key = ("settled later" if r.get("action") == "RECONCILE" else "no answer" if r.get("error") else
               "not sent" if r.get("skipped") else "accepted" if r.get("dealStatus") == "ACCEPTED" else
               "rejected" if r.get("dealStatus") else None)
        if key:
            n[key] += 1
    return n


def costs(recs: list[dict]) -> list[dict]:
    """What the fills cost a side (half the spread + slippage) by market, strategy and New York hour, dearest first, against
    the backtest's assumption for that market. Shows where execution, not the signal, loses the money."""
    groups: dict = {}
    for r in recs:
        t = utc(r.get("sent_utc"))
        if t and r.get("spread_bp") is not None and r.get("slippage_bp") is not None:
            groups.setdefault((r["result_type"], r["market"], r.get("strategy"), t.astimezone(NY).hour), []).append(r)
    out = []
    for (kind, market, strategy, hour), g in groups.items():
        c = [r["spread_bp"] / 2 + r["slippage_bp"] for r in g]
        pnl = [r["realized_pnl"] for r in g if r.get("realized_pnl") is not None]
        out.append({"result_type": kind, "market": market, "strategy": strategy, "hour_ny": hour, "fills": len(g),
                    "cost_bp_median": float(np.median(c)), "cost_bp_worst": max(c), "assumed_bp": ASSUMED_BP.get(market),
                    "realized_pnl": sum(pnl) if pnl else None})
    return sorted(out, key=lambda x: -x["cost_bp_median"] / (x["assumed_bp"] or 1e9))


def report(rows: list[dict], txs: list[dict] = ()) -> str:
    lines = ["Orders in the log: " + ", ".join(f"{v} {k}" for k, v in outcomes(rows).items()) + "."]
    recs = records(rows, txs)
    for kind in KINDS:
        mine = [r for r in recs if r["result_type"] == kind]
        if not mine:
            continue
        for market in sorted({r["market"] for r in mine}):
            s = summary([r for r in mine if r["market"] == market])
            pnl = "not recorded" if s["realized_pnl"] is None else f"{s['realized_pnl']:+.2f}"
            lines += [f"\n{kind.upper()} {market}: {s['trades']} trades, {s['closed_with_a_result']} with a result, "
                      f"P/L {pnl}", f"  {'':34s}{'n':>4s}{'median':>10s}{'p95':>10s}{'worst':>10s}"]
            lines += [f"  {k:34s}{v['n']:4d}{v['median']:10.2f}{v['p95']:10.2f}{v['worst']:10.2f}"
                      for k, v in s["values"].items()]
        lines += ["\n  Cost a side, by market, strategy and New York hour (backtest assumes / median / worst bp):"]
        lines += [f"  {x['market']:8s} {str(x['strategy']):12s} {x['hour_ny']:02d}h {x['fills']:4d} fills  "
                  f"{x['assumed_bp'] if x['assumed_bp'] is not None else '-'} / {x['cost_bp_median']:.2f} / "
                  f"{x['cost_bp_worst']:.2f}{'  ABOVE the assumption' if x['cost_bp_median'] > (x['assumed_bp'] or 1e9) else ''}"
                  for x in costs(mine)]
    return "\n".join(lines if recs else lines + ["No accepted opening order: nothing about execution is known yet."])


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Execution telemetry from BestBot's order log. Reads files only.")
    ap.add_argument("--orders", type=Path, required=True)
    ap.add_argument("--transactions", type=Path, help="a JSON list of Capital.com transactions")
    ap.add_argument("--json", action="store_true", help="the records instead of the summary")
    a = ap.parse_args(argv)
    rows, txs = read_log(a.orders), json.loads(a.transactions.read_text()) if a.transactions else []
    print(json.dumps(records(rows, txs), indent=1) if a.json else report(rows, txs))


if __name__ == "__main__":
    main()
