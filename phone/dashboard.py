"""BestBot's results page (2027-01-01; the user: "a dashboard showing actual fills, slippage and execution costs").

The phone app draws it from its own order log, and it never leaves the phone. On the PC the same page shows the whole real
account, other trades included (it holds account results, so keep it out of the public repository):
  python -m phone.dashboard <folder>/account.json results.html [--orders orders.jsonl] [--since 2026-12-01]

Only recorded fills are shown. A value nobody recorded says so, and demo and real money are never added together.
Standard library only: it runs inside the Android app.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from statistics import median

KINDS = {"broker-live": "Real money", "broker-demo": "Demo, not real money"}
ASSUMED_BP = {"US100": 1.0, "BTCUSD": 10.0}         # a side, in the backtests (bestbot_core/performance.py)
NONE = '<span class="m">not recorded</span>'


def read(path: Path) -> list[dict]:
    """The order log. A line cut off when the app was killed is left out.
    shortcut: read whole every few minutes; about 3 MB a year. Read only its end if that ever gets slow."""
    rows = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return rows
    for line in lines:
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def kind_of(r: dict) -> str:
    return r.get("result_type") or f"broker-{r.get('server')}"


def when(x) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def opened(rows: list[dict]) -> dict:
    """{deal: its opening row} of every position BestBot opened, an order settled later included."""
    return {r["position_id"]: r for r in rows if r.get("position_id") and (
        (r.get("action") == "OPEN" and r.get("dealStatus") == "ACCEPTED") or (r.get("action") == "RECONCILE" and r.get("placed")))}


def closed(rows: list[dict]) -> dict:
    return {r.get("position_id") or r.get("dealId"): r for r in rows if r.get("action") == "ENDED"
            or (r.get("action") == "CLOSE" and r.get("dealStatus") == "ACCEPTED" and r.get("state") != "partly filled")}


def still_open(rows: list[dict], kind: str) -> dict:
    done = closed(rows)
    return {d: r for d, r in opened(rows).items() if d not in done and kind_of(r) == kind}


def from_log(rows: list[dict]) -> list[dict]:
    """BestBot's trades, with the same names as bestbot_core/trade_report.py."""
    done, out = closed(rows), []
    for deal, r in opened(rows).items():
        c, size, level = done.get(deal), r.get("size"), r.get("level")
        end = (c or {}).get("level")
        filled = when(r.get("broker_time")) or when(r.get("sent_utc")) or when(r.get("utc"))
        due = when(r.get("signal_due_utc"))
        side = 1 if r.get("direction") == "BUY" else -1
        out.append({
            "result_type": kind_of(r), "who": "bestbot", "market": r.get("epic"), "direction": r.get("direction"), "size": size,
            "filled_utc": filled, "late_s": (filled - due).total_seconds() if filled and due and r.get("epic") == "US100" else None,
            "requested_price": r.get("requested"), "fill_price": level, "slippage_bp": r.get("slippage_bp"),
            "spread_bp": r.get("spread_bp"), "exit_price": end,
            "exit_by": "still open" if c is None else c.get("reason") if c["action"] == "ENDED" else "BestBot's close order",
            "pnl": side * (end - level) * size if end is not None and level is not None else None,
            "cost_usd": r["spread_bp"] / 2e4 * size * level + (r.get("slippage_usd") or 0.0)
            if r.get("spread_bp") is not None and level else None})
    return out


def signals(rows: list[dict], kind: str) -> dict:
    """What became of each US Tech 100 entry signal. A signal counts once, whatever was tried first."""
    out = {}
    for r in rows:
        if kind_of(r) != kind:
            continue
        if r.get("action") == "SIGNAL" and r.get("epic") == "US100" and r.get("target"):
            ok = "OPEN" in (r.get("outcome") or "") and "rejected" not in r["outcome"]
            out[r.get("signal_id")] = ("traded" if ok else "not traded", r.get("outcome") or "")
        elif r.get("action") == "REPLACED" and r.get("epic") == "US100":
            out.update({s: ("missed", r.get("outcome") or "") for s in r.get("signals", []) if not s.endswith("+0.000000")})
    return out


def num(x, f: str, unit: str = "") -> str:
    return NONE if x is None else f"{x:{f}}{unit}".replace("-", "−")


def worst(xs: list, f: str, unit: str) -> str:
    """Median and worst: with a handful of trades a 95th percentile would only repeat the worst."""
    return f"{num(median(xs), f, unit)}<small>worst {num(max(xs), f, unit)}, {len(xs)} trade{'s' * (len(xs) != 1)}</small>" if xs else NONE


def tile(name: str, value: str) -> str:
    return f'<div class="t"><div class="m">{name}</div><div class="v">{value}</div></div>'


def section(kind: str, trades: list[dict], sig: dict | None, doubles: int, title: str = "") -> str:
    done = [t for t in trades if t["pnl"] is not None]
    bp = [t["spread_bp"] / 2 + t["slippage_bp"] for t in trades if t.get("spread_bp") is not None and t.get("slippage_bp") is not None]
    costs = [t["cost_usd"] for t in trades if t.get("cost_usd") is not None]
    late = [t["late_s"] for t in trades if t.get("late_s") is not None]
    total = sum(t["pnl"] for t in done)
    tiles = [tile("Result before overnight fees" if sig is not None else "Result", f"{'+' if total > 0 else ''}{num(total, '.2f')} $<small>{len(done)} closed, "
                  f"{sum(t['pnl'] > 0 for t in done)} won</small>" if done else "<small>no closed trade yet</small>"),
             tile("Entry after the half hour", worst(late, ".0f", " s")),
             tile("Entry cost: half the spread + slippage", worst(bp, ".1f", " bp")),
             tile("Entry costs in dollars", num(sum(costs), ".3f", " $") if costs else NONE)]
    if sig is not None:
        n = lambda k: sum(v[0] == k for v in sig.values())
        tiles += [tile("US Tech 100 signals", f"{n('traded')} traded<small>{n('not traded')} not traded, {n('missed')} missed</small>"),
                  tile("Market open twice", f"{doubles} time{'s' * (doubles != 1)}")]
    out = [f"<h2>{title or KINDS.get(kind, escape(kind))}</h2>", '<div class="g">', *tiles, "</div>"]
    if sig is not None and len(done) < 30:
        out.append(f'<p class="m">{len(done)} closed trades are too few to say whether BestBot makes money.</p>')
    for t in sorted(trades, key=lambda t: str(t["filled_utc"]), reverse=True):
        at, price = when(t["filled_utc"]), lambda x: num(x, ",.5g" if (x or 0) < 1000 else ",.1f")
        slip = t.get("slippage_bp")
        norm = ASSUMED_BP.get(t["market"])
        out.append(
            f'<div class="c"><div class="r"><b>{"Bought" if t["direction"] == "BUY" else "Sold short"} {t["size"] or 0:g} {escape(str(t["market"]))}</b>'
            f'<b>{"" if t["pnl"] is None else ("+" if t["pnl"] > 0 else "") + num(t["pnl"], ".2f", " $")}</b></div>'
            f'<div class="m">{at.astimezone().strftime("%d %b %Y %H:%M:%S") if at else "time not recorded"}'
            f'{"" if t.get("late_s") is None else f", {t["late_s"]:.0f} s after the half hour"}'
            f'{"" if not t.get("label") else ". " + escape(t["label"])}</div>'
            f'<div>In at {price(t["fill_price"])}, asked for {price(t.get("requested_price"))}. Slippage {num(slip, "+.1f", " bp")}, '
            f'spread {num(t.get("spread_bp"), ".1f", " bp")}{f" (tests count {norm:g} bp a side)" if norm else ""}.</div>'
            f'<div>{"Still open." if t["exit_by"] == "still open" else f"Out at {price(t["exit_price"])}: {escape(str(t["exit_by"]))}."}</div></div>')
    lost = [(s, v) for s, v in (sig or {}).items() if v[0] != "traded"]
    if lost:
        out.append("<h3>Signals without a trade</h3>")
        out += [f'<div class="c"><b>{escape(str(s).split(" ")[1][:16].replace("T", " ") if " " in str(s) else str(s))} UTC: {v[0]}</b>'
                f"<div>{escape(v[1])}</div></div>" for s, v in reversed(lost)]
    return "\n".join(out)


CSS = """:root{--b:#f6f6f4;--s:#fff;--i:#191919;--m:#666;--l:#ddd}@media(prefers-color-scheme:dark){:root{--b:#0f1115;--s:#191919;--i:#efefef;--m:#9c9c9c;--l:#333}}
body{margin:0;padding:40px 16px;background:var(--b);color:var(--i);font:15px/1.45 system-ui,sans-serif;max-width:760px;margin:auto;overflow-wrap:anywhere}
h1{font-size:22px;margin:0}h2{font-size:18px;margin:24px 0 8px}h3{font-size:15px;margin:20px 0 8px}.m,small{color:var(--m);font-size:13px}
small{display:block;font-weight:400}.g{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px}
.t,.c{background:var(--s);border:1px solid var(--l);border-radius:10px;padding:10px 12px}.c{margin-top:8px}.v{font-size:20px;font-weight:600}
.r{display:flex;justify-content:space-between;gap:12px}"""


def wrap(body: list[str], note: str) -> str:
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>BestBot results</title><style>{CSS}</style></head><body><h1>BestBot results</h1>"
            f'<p class="m">{note}</p>' + "\n".join(body) + "</body></html>")


def page(rows: list[dict]) -> str:
    """The phone's page: only what this app did."""
    trades = from_log(rows)
    body = [section(k, [t for t in trades if t["result_type"] == k], signals(rows, k),
                    sum(r.get("action") == "DOUBLE" and kind_of(r) == k for r in rows))
            for k in KINDS if any(kind_of(r) == k for r in rows)]
    return wrap(body or ["<p>Nothing recorded yet.</p>"], "Trades placed by this app, from its own record. Trades you place "
                f"by hand aren't here. Updated {datetime.now().strftime('%d %b %H:%M')}.")


def main(argv=None) -> None:
    import argparse
    from bestbot_core import trade_report as R
    ap = argparse.ArgumentParser(description="The results page of the real account. Reads files only.")
    ap.add_argument("account", type=Path)
    ap.add_argument("out", type=Path, help="outside the repository: it holds account results")
    ap.add_argument("--orders", type=Path)
    ap.add_argument("--since", default="")
    a = ap.parse_args(argv)
    if R.ROOT in a.out.resolve().parents:
        raise SystemExit("Choose a folder outside the repository: this holds account results.")
    account, log = json.loads(a.account.read_text()), read(a.orders) if a.orders else []
    alerts = read(R.ROOT / "logs" / "alerts" / "alerts.jsonl")
    kind, groups = "broker-" + account["server"], {}
    for t in R.trades(account, log, alerts):
        if t["filled_utc"][:10] >= a.since:
            due = when(t["signal_utc"])
            groups.setdefault(t["who"], []).append({**t, "late_s": (when(t["filled_utc"]) - due).total_seconds() if due else None,
                                                    "label": t["why"]})
    body = [section(kind, groups[w], None, 0, f"{KINDS[kind]}: {R.WHO[w]}") for w in R.WHO if w in groups]
    a.out.write_text(wrap(body, "Every trade of the account, by who opened it. Only trades in BestBot's own order log are "
                          f"confirmed as BestBot's. Account read {account['read_utc'][:16].replace('T', ' ')} UTC."), encoding="utf-8")


if __name__ == "__main__":
    main()
