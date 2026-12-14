"""Fed-day and pre-holiday trade alerts (2026-12-14; the user: "add anything that would give me more of an edge").

THE RULES. They come from quant-trend-research iteration 33 (research/new33/10_untested.py). Both are PASS as new
edges, 2010-2026, with Capital.com costs. Sharpe for 2010-18 / 2019-22 / 2023-26:
  PRE-FOMC (Lucca & Moench 2015): buy US 500 and US Tech 100 (half each) before the 16:00 New York close on the
    session before each scheduled Fed decision. Sell before 14:00 New York on decision day; the statement comes at
    14:00. 0.61 / 1.26 / 0.49. About +0.2% a trade. Worst trade since 2010: -1.7%.
  PRE-HOLIDAY (Ariel 1990): buy US 500, US Tech 100, US Russell 2000 and US Wall Street 30 (a quarter each) before the
    close, two sessions before each NYSE holiday. Sell before the close of the last session before the holiday
    (13:00 on early-close days). 0.17 / 1.11 / 0.78. Worst trade: -3.4% (24 December 2018).
  Both are in-sample results. Each trades only 8-9 times a year, so a year of paper trading can't confirm them.
SIZE: your US Tech 100 money (account x US weight x US leverage, the same dollars as the bracket trades), split
  equally between the indices. A leg below Capital.com's minimum size is skipped, never rounded up.
NO STOP-LOSS, as tested. Positions are held one night (more over a weekend). Capital.com charges an overnight fee on
  leveraged index positions (about 0.02% of the position a night); there is none at 1:1.
ALERTS ONLY: you place these trades yourself; BestBot sends no orders for them. "event_alerts": false in
  config/bot.json turns them off.
FED DATES: from federalreserve.gov, read 2026-12-14. Add the next dates when the Fed publishes them. A warning goes to
  your phone 60 days before the list runs out.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

from bot import nyse

ROOT = Path(__file__).resolve().parents[1]
NY = "America/New_York"
FOMC = [pd.Timestamp(d) for d in ("2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28",
                                  "2027-09-15", "2027-10-27", "2027-11-17", "2028-01-26")]   # 2028-01-26: tentative
RULES = {"fomc": {"name": "Fed day", "legs": ("US500", "US100"), "worst": 0.0172,
                  "why": "Stocks have tended to rise in the hours before a scheduled Fed decision"},
         "holiday": {"name": "Pre-holiday", "legs": ("US500", "US100", "US2000", "US30"), "worst": 0.0342,
                     "why": "Stocks have tended to rise on the last session before a market holiday"}}
LABEL = {"US500": "US 500", "US100": "US Tech 100", "US2000": "US Russell 2000", "US30": "US Wall Street 30 (Dow)"}
WARN_DAYS = 60
FOOT = "Unvalidated strategy; you place the trade yourself (BestBot sends no orders for it)."


def enabled(cfg_path: Path = ROOT / "config" / "bot.json") -> bool:
    try:
        return bool(json.loads(cfg_path.read_text()).get("event_alerts", True))
    except (OSError, ValueError):
        return True


def close_minute(day: pd.Timestamp) -> int:
    return 13 * 60 if nyse.is_early_close(day) else 16 * 60


def hhmm(minute: int) -> str:
    return f"{minute // 60}:{minute % 60:02d}"


def paris(day: pd.Timestamp, minute: int) -> str:
    return (day + pd.Timedelta(minutes=minute)).tz_localize(NY).tz_convert("Europe/Paris").strftime("%H:%M")


def trades(start: pd.Timestamp, end: pd.Timestamp) -> list[dict]:
    """The alerted trades whose sell day falls in [start, end], in entry order."""
    out = []
    for d in FOMC:
        if start <= d <= end:
            out.append({"id": f"fomc {d.date()}", "rule": "fomc", "entry": nyse.previous_session(d), "exit": d,
                        "sell_from": 13 * 60, "sell_by": 13 * 60 + 59})
    for y in range(start.year, end.year + 2):              # a 1 January holiday's last session is in December
        for h in nyse.computed(y)[0]:                      # standing rules only, as tested (no one-off closures)
            pre = nyse.previous_session(h)
            if start <= pre <= end:
                c = close_minute(pre)
                out.append({"id": f"holiday {h.date()}", "rule": "holiday", "entry": nyse.previous_session(pre),
                            "exit": pre, "sell_from": c - 30, "sell_by": c - 1})
    return sorted(out, key=lambda t: (t["entry"], t["id"]))


def index_levels(legs) -> dict:
    """Latest Yahoo close of each index (sizes only); a leg whose price can't be read is left out."""
    from bestbot_core import mix_paper as MP
    out = {}
    for leg in legs:
        try:
            out[leg] = float(MP.fetch(MP.INDICES[leg][0], refresh=True).iloc[-1])
        except Exception:                                   # no price: the alert says to size that leg yourself
            pass
    return out


def sizes(rule: str, usd: float, levels: dict) -> tuple[str, float]:
    """(one line per leg in Capital.com's minimum steps, dollars actually held). Never rounds up to the minimum."""
    from bestbot_core.mix_paper import INDICES
    legs = RULES[rule]["legs"]
    per, parts, held = usd / len(legs), [], 0.0
    for leg in legs:
        lot, level = INDICES[leg][1], levels.get(leg)
        if level is None:
            parts.append(f"{LABEL[leg]} about ${per:,.0f} (price not available: size it yourself)")
            continue
        step, n = lot * level, math.floor(per / (lot * level) + 1e-9)
        if n == 0:
            parts.append(f"{LABEL[leg]} skip (${per:,.0f} is below the smallest trade, {lot:g} = about ${step:,.0f})")
        else:
            parts.append(f"{LABEL[leg]} {n * lot:.{max(0, round(-math.log10(lot)))}f} (about ${n * step:,.0f})")
            held += n * step
    return "; ".join(parts), held


def entry_message(t: dict, usd: float, levels: dict) -> tuple[str, str]:
    r = RULES[t["rule"]]
    c, legs = close_minute(t["entry"]), " + ".join(LABEL[x] for x in r["legs"])
    size, held = sizes(t["rule"], usd, levels)
    nights = (t["exit"] - t["entry"]).days
    when = "tomorrow" if nights == 1 else f"on {t['exit']:%A %d %B}"
    sell = (f"Sell {when} before {hhmm(t['sell_by'] + 1)} New York ({paris(t['exit'], t['sell_by'] + 1)} Paris)"
            + (", when the Fed's statement comes out" if t["rule"] == "fomc" else ", the close"))
    worst = (f"No stop-loss, as tested: the worst trade since 2010 lost {r['worst']:.1%}, about "
             f"${held * r['worst']:,.2f} at this size." if held else "No stop-loss, as tested.")
    hedge = (" Before you sell, a US Tech 100 bracket SELL alert would close this buy unless Capital.com's hedging "
             "mode is on (your CFD account, Trade Options)." if close_minute(t["exit"]) == 16 * 60 else "")
    first = "Close any US Tech 100 bracket trade still open first (it ends at the close anyway). "
    title = f"{r['name']}: BUY {legs} before the {hhmm(c)} close"
    body = (f"{r['why']} (iteration 33, PASS). Buy before {hhmm(c)} New York today ({paris(t['entry'], c)} Paris). {first}"
            f"{sell}; BestBot will remind you. Size (your US Tech 100 money, ${usd:,.0f}, split equally): {size}. "
            f"{worst} Held {nights} night{'s' if nights > 1 else ''}: about 0.02% of the position a night in "
            f"overnight fees if your index leverage is above 1:1, nothing at 1:1.{hedge} {FOOT}")
    return title, body


def exit_message(t: dict, now_minute: int, today: pd.Timestamp) -> tuple[str, str]:
    r = RULES[t["rule"]]
    legs = " + ".join(LABEL[x] for x in r["legs"])
    late = today > t["exit"] or now_minute > t["sell_by"]
    by = f"{hhmm(t['sell_by'] + 1)} New York ({paris(t['exit'], t['sell_by'] + 1)} Paris)"
    if late:
        return (f"{r['name']}: SELL {legs} now (this reminder is late)",
                f"The planned exit was before {by} on {t['exit'].date()}. Close the positions you bought on "
                f"{t['entry'].date()} for this trade now. {FOOT}")
    why = "the Fed's statement comes at 14:00" if t["rule"] == "fomc" else "the market closes for the holiday"
    return (f"{r['name']}: SELL {legs} before {hhmm(t['sell_by'] + 1)} New York",
            f"Close the positions you bought on {t['entry'].date()} for this trade before {by}; {why}. {FOOT}")


def event_pass(st: dict, out, now_ny: pd.Timestamp, usd: float, levels=index_levels) -> None:
    now = now_ny.tz_localize(None) if now_ny.tzinfo is not None else now_ny
    today, minute = now.normalize(), now.hour * 60 + now.minute
    sent = st.setdefault("events_sent", {})                 # trade id -> "entry", "exit" or "missed"
    for t in trades(today - pd.Timedelta(days=10), today + pd.Timedelta(days=10)):
        state = sent.get(t["id"])
        if state is None and today == t["entry"]:
            c = close_minute(today)
            if c - 30 <= minute < c:
                title, body = entry_message(t, usd, levels(RULES[t["rule"]]["legs"]))
                out.send(title, body, "event", {"trade": t["id"], "step": "entry"})
                sent[t["id"]] = "entry"
            elif minute >= c:                              # entering after the close isn't the tested trade
                sent[t["id"]] = "missed"
                print(f"  {RULES[t['rule']]['name']}: entry window missed ({t['id']}); no trade.", flush=True)
        elif state is None and today > t["entry"]:
            sent[t["id"]] = "missed"
        elif state == "entry" and (today > t["exit"] or (today == t["exit"] and minute >= t["sell_from"])):
            out.send(*exit_message(t, minute, today), "event", {"trade": t["id"], "step": "exit"})
            sent[t["id"]] = "exit"
    old = str((today - pd.Timedelta(days=40)).date())
    for k in [k for k in sent if k.split()[-1] < old]:
        del sent[k]
    last = FOMC[-1]
    if (last - today).days <= WARN_DAYS and st.get("events_fed_warned") != str(last.date()):
        out.send("BestBot: the Fed dates run out soon",
                 f"The last Fed decision day BestBot knows is {last.date()}. Add the next dates (federalreserve.gov, "
                 "FOMC calendar) to FOMC in bestbot_core/events.py, or the Fed-day alerts stop.", "event_warning")
        st["events_fed_warned"] = str(last.date())


def wrap_us_pass(A, s: dict, pass_fn=event_pass) -> None:
    """Check the Fed-day and pre-holiday trades before each US Tech 100 pass (bot.alerts stays unchanged)."""
    if not enabled():
        return
    us_pass = A.us100_pass

    def us_and_events(st, out, usd, feed, now_ny, ex=None, stop_k=0.0):
        try:
            pass_fn(st, out, now_ny, s["us100_usd"])
        except Exception as e:                              # never let these alerts stop the US Tech 100 checks
            print(f"  Fed day / pre-holiday alerts: not checked ({type(e).__name__}: {e})", flush=True)
        us_pass(st, out, usd, feed, now_ny, ex, stop_k)

    A.us100_pass = us_and_events
