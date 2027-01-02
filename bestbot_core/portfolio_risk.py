"""Portfolio risk (2026-12-14, the user's brief "Intelligence engine", part 3).

WHAT IT WATCHES
  - Results: the model portfolio's daily result since 2026-12-07. It's the sleeves of bestbot_core/health.py at your
    weights and leverage: bitcoin, ether/XRP and US Tech 100. Event trades aren't included yet.
  - Correlations: bitcoin, ether, XRP, US Tech 100 and US 500 daily returns over 20, 60 and 90 days. Different names
    can be one bet: the coins usually move together.
  - Exposure at today's targets: the money in each market, the loss if each repeated its worst day (crypto, open
    event trades) or hit its stop (an open US Tech 100 trade), and each market's share of the portfolio's risk.
THE HALT
  It fires when the model portfolio loses more than BESTBOT+ ever did in its 2010-2026 backtest: more than 6.7% in a
  day, 10.9% in 7 days, or 18.9% from its peak. Limits: "portfolio_limits" in config/bot.json.
  While the halt is on:
    - entry alerts are marked "HALT, don't take"; exit alerts are unchanged;
    - with --execute, orders that add risk are refused and exits go through (bot/capital_com.py).
  Discord gets one message with the reason, which is also saved in state/portfolio_halt.json.
  It stays on until you delete that file: on GitHub for the hosted copy, or with 'BestBot halt-reset' on your PC.
  A breach halts once: after a reset, only a new breach halts again (the loss recovers then falls past the limit
  again, or another limit breaks). Inside the backtest's range it never fires, so it can't cost returns there; it's
  for conditions the strategies were never tested in.

  python -m bestbot_core.portfolio_risk      # the full report
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
HALT = ROOT / "state" / "portfolio_halt.json"
LIMITS = {"daily_loss": 0.07, "week_loss": 0.11, "drawdown": 0.19}   # BESTBOT+ 2010-26 worst: -6.7%, -10.9%, -18.9%
NAMES = {"daily_loss": "loss in a day", "week_loss": "loss over 7 days", "drawdown": "drop from the peak"}
PRODUCTS = {"Bitcoin": "BTC-USD", "Ether": "ETH-USD", "XRP": "XRP-USD"}


def limits(cfg_path: Path = ROOT / "config" / "bot.json") -> dict:
    try:
        cfg = json.loads(cfg_path.read_text()).get("portfolio_limits") or {}
    except (OSError, ValueError):
        cfg = {}
    return {k: float(cfg.get(k, v)) for k, v in LIMITS.items()}


def halted(path: Path = HALT) -> dict | None:
    try:
        return json.loads(path.read_text()) if path.exists() else None
    except ValueError:                                   # unreadable: treat as on, never as off
        return {"since": "?", "reason": "state/portfolio_halt.json can't be read"}


# =============================================================================== results and the halt
def model_returns(s: dict, rows: dict | None = None) -> pd.Series:
    """Daily return of the model portfolio since health.START: sleeves at 1:1 times your weights and leverage."""
    from bestbot_core import health
    rows = health.forward_returns(s) if rows is None else rows
    w = {"btc": s["w_btc"] * s["lev_btc"], "alts": sum((s.get("alt_coins") or {}).values()),
         "us100": s.get("w_us", 1 - s["w_btc"]) * s["lev_us"], "slow_us": s.get("slow_us", 0.0),
         "stocks": s.get("stocks", 0.0)}
    parts = [r * w[k] for k, (_n, _b, r) in rows.items() if k in w and len(r)]
    if not parts:
        return pd.Series(dtype=float)
    idx = sorted(set().union(*[p.index for p in parts]))
    return sum(p.reindex(idx).fillna(0.0) for p in parts)


def measures(r: pd.Series) -> dict:
    from bestbot_core.health import drawdown
    if not len(r):
        return {"daily_loss": 0.0, "week_loss": 0.0, "drawdown": 0.0}
    week = r[r.index > r.index[-1] - pd.Timedelta(days=7)]
    return {"daily_loss": float(r.iloc[-1]), "week_loss": float(np.prod(1 + week.to_numpy()) - 1),
            "drawdown": drawdown(r)}


def evaluate(s: dict, st: dict, out, now: datetime | None = None, r: pd.Series | None = None,
             path: Path = HALT) -> str:
    """Check the limits once (with the daily summary); halt on a new breach. Returns the summary line."""
    lim, m = limits(), measures(model_returns(s) if r is None else r)
    active = [k for k in LIMITS if m[k] < -lim[k]]
    new = [k for k in active if k not in st.get("portfolio_breached", [])]
    st["portfolio_breached"] = active
    if new and halted(path) is None:
        reason = "; ".join(f"{NAMES[k]} {m[k]:+.1%} (limit -{lim[k]:.0%})" for k in new)
        when = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"since": when, "reason": reason, "measures": m, "limits": lim}, indent=1))
        out.send("BestBot: PORTFOLIO HALT, no new positions", f"The model portfolio's {reason}: worse than anything in "
                 "BESTBOT+'s 2010-2026 backtest. Don't open new positions; exits and stop-losses are fine. Entry "
                 "alerts now say HALT. To resume, delete state/portfolio_halt.json (on GitHub for the hosted copy) or "
                 "run 'BestBot halt-reset' on your PC.", "portfolio_halt", {"reason": reason, **m})
    h = halted(path)
    line = (f"Portfolio (model, since 7 Dec): day {m['daily_loss']:+.1%}, 7 days {m['week_loss']:+.1%}, from peak "
            f"{m['drawdown']:+.1%} (halt beyond -{lim['daily_loss']:.0%} / -{lim['week_loss']:.0%} / "
            f"-{lim['drawdown']:.0%}).")
    return line + (f" HALT ON since {str(h['since'])[:10]}: {h['reason']}." if h else "")


def adds_risk(kind: str, extra: dict | None) -> bool:
    """Alerts that open or add to a position: US Tech 100 entries, crypto target increases, event entries."""
    e = extra or {}
    if kind == "us100":
        return bool(e.get("new"))
    if kind in ("btc", "alt"):
        return e.get("prev") is None and bool(e.get("share")) or (e.get("share") or 0) > (e.get("prev") or 0) + 1e-9
    return kind == "event" and e.get("step") == "entry"


def guard_alerts(A, path: Path = HALT) -> None:
    """While halted, entry alerts carry the halt in their title and first line; nothing else changes."""
    send = getattr(A.Alerts.send, "__wrapped__", A.Alerts.send)

    def guarded(self, title, body, kind, extra=None, push=True):
        h = halted(path)
        if h and adds_risk(kind, extra):
            title = f"HALT, don't take: {title}"
            body = (f"The portfolio halt is on since {str(h['since'])[:10]} ({h['reason']}): no new positions. "
                    f"Delete state/portfolio_halt.json to resume. {body}")
        return send(self, title, body, kind, extra, push)

    guarded.__wrapped__ = send
    A.Alerts.send = guarded


# =============================================================================== correlations and exposure
def closes(days: int = 140) -> pd.DataFrame:
    """Daily closes on US trading days: the coins from Coinbase (on each US close date), the indices from Yahoo."""
    from bestbot_core import backup_prices as BP
    from bestbot_core import mix_paper as MP
    idx = {"US Tech 100": MP.fetch("^NDX", refresh=False), "US 500": MP.fetch("^GSPC", refresh=False)}
    cal = idx["US 500"].index[-days:]
    end = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    px = {k: v.reindex(cal) for k, v in idx.items()}
    for name, product in PRODUCTS.items():
        c = BP.coinbase_daily(product, cal[0] - pd.Timedelta(days=5), end)["close"]
        px[name] = c.reindex(cal, method="ffill")
    return pd.DataFrame(px)


def correlations(px: pd.DataFrame, windows=(20, 60, 90)) -> dict[int, pd.DataFrame]:
    r = px.pct_change().iloc[1:]
    return {w: r.iloc[-w:].corr() for w in windows if len(r) >= w}


def exposure(s: dict, st: dict) -> list[dict]:
    """Money at today's model targets, with each holding's worst-case loss (crypto: its worst day; an open US Tech
    100 trade: its stop; open event trades: their worst backtest trade)."""
    from bestbot_core import altcoins, events
    rows = [{"market": "Bitcoin", "usd": float(st.get("btc_share") or 0.0) * s["btc_usd"], "worst": 0.39}]
    for coin, usd in (s.get("alt_usd") or {}).items():
        rows.append({"market": altcoins.COINS[coin]["name"], "usd": float(st.get(f"alt_{coin}_share") or 0.0) * usd,
                     "worst": altcoins.COINS[coin]["worst_day"]})
    if s.get("slow_us"):
        from bestbot_core import slow_us
        rows.append({"market": "US Tech 100 slow", "worst": slow_us.WORST_DAY,
                     "usd": float(st.get("qqq_share") or 0.0) * s["slow_us"] * s["account_usd"]})
    if s.get("stocks"):
        from bestbot_core import stock_hold
        rows.append({"market": stock_hold.NAME, "usd": float(st.get("stocks_usd") or 0.0), "worst": stock_hold.WORST_DAY})
    if st.get("us_pos"):
        rows.append({"market": "US Tech 100", "usd": s["us100_usd"],
                     "worst": float(st.get("us_entry_sigma") or 0.01) * float(s.get("us_stop_sigma") or 1.0)})
    for tid, state in (st.get("events_sent") or {}).items():
        if state == "entry":
            rule = tid.split()[0]
            legs = (st.get("events_legs") or {}).get(tid) or events.RULES[rule]["legs"]
            for leg in legs:
                rows.append({"market": events.LABEL[leg], "usd": s["us100_usd"] / len(events.RULES[rule]["legs"]),
                             "worst": events.RULES[rule]["worst"]})
    for r in rows:
        r["worst_usd"] = r["usd"] * r["worst"]
    return [r for r in rows if r["usd"] > 0]


def risk_shares(rows: list[dict], corr: pd.DataFrame, vol: pd.Series) -> dict:
    """Each market's share of the portfolio's daily variance (money x volatility x correlation)."""
    names = [r["market"] for r in rows if r["market"] in corr.index]
    if not names:
        return {}
    x = np.array([sum(r["usd"] for r in rows if r["market"] == n) for n in names]) * vol[names].to_numpy()
    c = corr.loc[names, names].to_numpy()
    total = float(x @ c @ x)
    return {n: float(x[i] * (c[i] @ x) / total) for i, n in enumerate(names)} if total > 0 else {}


def report(s: dict, st: dict) -> str:
    lines = []
    px = closes()
    cs = correlations(px)
    for w, c in cs.items():
        lines.append(f"Correlation of daily returns, last {w} US sessions:\n{c.round(2).to_string()}")
    rows = exposure(s, st)
    vol = px.pct_change().iloc[-60:].std()
    shares = risk_shares(rows, cs.get(60, next(iter(cs.values()))), vol) if cs else {}
    lines.append("Exposure at today's targets (model):")
    for r in rows:
        lines.append(f"  {r['market']:20s} ${r['usd']:,.2f}   worst case about ${r['worst_usd']:,.2f} "
                     f"({r['worst']:.1%})   share of risk {shares.get(r['market'], float('nan')):.0%}")
    lines.append(f"  Total ${sum(r['usd'] for r in rows):,.2f}; worst cases added up: "
                 f"${sum(r['worst_usd'] for r in rows):,.2f} (account ${s['account_usd']:,.2f}).")
    crypto = sum(v for k, v in shares.items() if k in PRODUCTS)
    if shares:
        lines.append(f"  The coins are {crypto:.0%} of the portfolio's risk (they move together: 60-day correlation "
                     f"bitcoin-ether {cs[60].loc['Bitcoin', 'Ether']:.2f}).")
    h = halted()
    lim = limits()
    lines.append(f"Halt limits: -{lim['daily_loss']:.0%} in a day, -{lim['week_loss']:.0%} in 7 days, "
                 f"-{lim['drawdown']:.0%} from the peak. " + (f"HALT ON since {h['since']}: {h['reason']}." if h else
                                                              "No halt."))
    return "\n".join(lines)


def reset(path: Path = HALT) -> str:
    h = halted(path)
    if h is None:
        return "No portfolio halt is on."
    path.unlink()
    return f"Portfolio halt removed (it was on since {h['since']}: {h['reason']}). New entries are allowed again."


def main(argv=None) -> None:
    from bestbot_core.live import settings
    from bot import alerts as A
    print(report(settings(), A.load_state()))
    print("This is research, not investment advice.")


if __name__ == "__main__":
    main()
