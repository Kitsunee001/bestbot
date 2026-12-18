"""Daily "BestBot is running" message (2026-12-09; after two quiet days the user said yes to a daily summary).

Discord gets a message only when there is something to do, so quiet days looked like a broken bot. The hosted copy
(BESTBOT_SCHEDULED=1) now also sends one short summary per UTC day, at its first pass at or after 21:15 UTC (after the
US close in summer and in winter): how many US Tech 100 checks ran today, which trade alerts went out, and the crypto
targets. It changes no signal and places no order. Turn it off with "daily_summary": false in config/bot.json.
It also carries the strategy-health line (bestbot_core/health.py) and, when a strategy first falls past its worst
backtest drop, sends a separate warning.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SEND_AFTER = (21, 15)                       # UTC (hour, minute)
US_KINDS = ("us100", "us100_exit", "us100_close", "us100_daily_stop", "us100_catchup")
NY = "America/New_York"


def enabled(cfg_path: Path = ROOT / "config" / "bot.json") -> bool:
    try:
        return bool(json.loads(cfg_path.read_text()).get("daily_summary", True))
    except (OSError, ValueError):
        return True


def records_of(log: Path, day: str) -> list[dict]:
    """The alert log's records dated `day` (UTC, YYYY-MM-DD)."""
    if not log.exists():
        return []
    out = []
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if str(r.get("utc", ""))[:10] == day:
            out.append(r)
    return out


def coin_list(s: dict) -> list[tuple[str, str]]:
    """(state key, name) for bitcoin and each alt coin in config/bot.json."""
    from bestbot_core import altcoins
    return [("btc", "Bitcoin")] + [(f"alt_{c}", altcoins.COINS[c]["name"]) for c in s.get("alt_coins", {})]


def compose(st: dict, records: list[dict], now_utc: pd.Timestamp, coins: list[tuple[str, str]], trading_day: bool,
            n_checks: int, extra: list[str] | tuple = ()) -> tuple[str, str]:
    ny_day = str(now_utc.tz_convert(NY).date())
    us = [r for r in records if r.get("kind") in US_KINDS and r.get("pushed", True)]
    lines = []
    if not trading_day:
        lines.append("US Tech 100: no session today (weekend or market holiday).")
    else:
        done = len(st.get("us_done", [])) if st.get("us_day") == ny_day else 0
        if us:
            lines.append(f"US Tech 100: {done} of {n_checks} checks done. Alerts sent today: "
                         + "; ".join(r.get("title", "?") for r in us) + ".")
        else:
            lines.append(f"US Tech 100: {done} of {n_checks} checks done, no trade signal.")
    parts, changes = [], 0
    for key, name in coins:
        share = st.get(f"{key}_share")
        mine = [r for r in records if (key == "btc" and r.get("kind") == "btc")
                or (r.get("kind") == "alt" and f"alt_{r.get('coin')}" == key)]
        moved = [r for r in mine if r.get("prev") is not None and r.get("share") != r.get("prev")]
        txt = f"{name} {share:.0%}" if isinstance(share, (int, float)) else f"{name} not checked yet"
        if moved:
            txt += f" (was {float(moved[-1]['prev']):.0%}; alert sent)"
            changes += 1
        parts.append(txt)
    lines.append("Crypto targets: " + ", ".join(parts) + ("." if changes else " (no change today)."))
    ev = [r for r in records if r.get("kind") == "event" and r.get("pushed", True)]
    if ev:
        lines.append("Fed day / pre-holiday: " + "; ".join(r.get("title", "?") for r in ev) + ".")
    lines += list(extra)
    lines.append("Nothing to do unless an alert above says so.")
    n = len(us) + changes + len(ev)
    title = "BestBot is running: " + ("no trade today" if n == 0 else f"{n} alert{'s' if n > 1 else ''} today")
    return title, "\n".join(lines)


def health_rows(s: dict) -> list[dict]:
    from bestbot_core import health
    return health.check(s)


def install(A, s: dict, now=lambda: pd.Timestamp.now(tz="UTC"), out=None, checker=health_rows) -> None:
    """Wrap bot.alerts.save_state: after a pass is saved, send the day's summary once (from SEND_AFTER UTC on)."""
    save = A.save_state
    coins = coin_list(s)

    def save_then_summary(st: dict) -> None:
        save(st)
        try:
            t = now()
            day = str(t.date())
            if (t.hour, t.minute) < SEND_AFTER or st.get("summary_day") == day:
                return
            ny_day = t.tz_convert(NY).tz_localize(None).normalize()
            from bestbot_core import health
            extra, warn = [], []
            try:
                rows = checker(s)
                extra, warn = [health.summary_line(rows)], health.new_breaches(rows, st)
            except Exception as e:                  # missing data: the summary still goes out
                extra = [f"Strategy health: not checked ({type(e).__name__})."]
            try:                                    # the portfolio halt check (2026-12-14)
                from bestbot_core import portfolio_risk
                extra.append(portfolio_risk.evaluate(s, st, out or A.Alerts(), t))
            except Exception as e:
                extra.append(f"Portfolio check: not done ({type(e).__name__}).")
            try:                                    # the 15:30 exit paper test (2026-12-14)
                from bestbot_core import flat1530_paper
                extra.append(flat1530_paper.summary_line())
            except Exception as e:
                extra.append(f"Paper test 15:30: not computed ({type(e).__name__}).")
            try:                                    # gold and silver trend paper test (2026-12-18)
                from bestbot_core import metals_paper
                extra.append(metals_paper.summary_line())
            except Exception as e:
                extra.append(f"Paper test gold/silver: not computed ({type(e).__name__}).")
            title, body = compose(st, records_of(A.LOG, day), t, coins, A.P.YahooMinuteFeed.trading_day(ny_day),
                                  len(A.P.CHECKS), extra)
            sender = out or A.Alerts()
            sender.send(title, body, "daily_summary")
            for r in warn:
                sender.send(*health.warning(r), "health_warning")
            st["summary_day"] = day
            save(st)
        except KeyboardInterrupt:
            raise
        except Exception as e:                      # never let the summary stop the alerts
            print(f"  daily summary: not sent ({type(e).__name__}: {e})", flush=True)

    A.save_state = save_then_summary
