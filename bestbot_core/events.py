"""Fed-day, pre-holiday and month-end trade alerts (2026-12-14; the user: "add anything that would give me more of an edge").

THE RULES. They come from quant-trend-research iteration 33 (research/new33/10_untested.py), 2010-2026, with Capital.com
costs. All alerts say NOT PROVEN since iteration 47: pre-holiday and month-end made +3 and -6 bp a trade in 2001-2009,
years not used before, and Fed day +11 bp since 2023 over 21 trades (t 0.76). Sharpe for 2010-18 / 2019-22 / 2023-26:
  PRE-FOMC (Lucca & Moench 2015): buy US 500 and US Tech 100 (half each) before the 16:00 New York close on the
    session before each scheduled Fed decision. Sell before 14:00 New York on decision day; the statement comes at
    14:00. 0.61 / 1.26 / 0.49. About +0.2% a trade. Worst trade since 2010: -1.7%.
  PRE-HOLIDAY (Ariel 1990): buy US 500, US Tech 100, US Russell 2000 and US Wall Street 30 (a quarter each) before the
    close, two sessions before each NYSE holiday. Sell before the close of the last session before the holiday
    (13:00 on early-close days). 0.17 / 1.11 / 0.78. Worst trade: -3.4% (24 December 2018).
  MONTH-END (iteration 34, X4; pension-fund rebalancing): on the 4th-to-last session of each month, if an index's
    month-to-date return (to the previous close) trails 7-10 year Treasuries (IEF) by more than 2%, buy it before
    the close and sell at the month's last close. US 500 and US Tech 100 are checked separately (half the money
    each). 0.88 / 0.08 / 0.57; about +0.9% a trade, 2-3 times a year per index. Worst trade: -5.2% (February 2020).
  TURN OF THE MONTH (iteration 38, 2026-12-18, the user: "add anything that's profitable"): buy US 500 before the
    close of each month's last session, sell before the close of the next month's 3rd session. On SPY, after costs
    and an overnight fee: Sharpe 0.54 in 1994-2012, 0.40 in 2013-26, about +0.34% a trade, 61% of trades won since
    2010. NOT a PASS: p = 0.067 before, 0.67 after the correction for 10 ideas tried, so it may be luck. Worst trade
    since 2010: -6.4% (January 2018). The month-end trade sells at the same close it buys.
  All are in-sample results that trade only a few times a year, so a year of paper trading can't confirm them.
SIZE: your US Tech 100 money (account x US weight x US leverage, the same dollars as the bracket trades), split
  equally between the indices. A leg below Capital.com's minimum size is skipped, never rounded up. When every leg is
  skipped, the alert says "no trade at your size", is not pushed to the phone, and no exit reminder follows.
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
                     "why": "Stocks have tended to rise on the last session before a market holiday"},
         "monthend": {"name": "Month-end", "legs": ("US500", "US100"), "worst": 0.0518, "it": 34,
                      "why": "Stocks lag bonds this month, and pension funds tend to rebalance into stocks at month-end"},
         "tom": {"name": "Turn of the month", "legs": ("US500",), "worst": 0.0637, "it": 38,
                 "why": "Stocks have tended to rise over the first sessions of a new month"}}
LAG = -0.02                                         # month-end: the index trails IEF by more than 2% month to date
LABEL = {"US500": "US 500", "US100": "US Tech 100", "US2000": "US Russell 2000", "US30": "US Wall Street 30 (Dow)"}
WARN_DAYS = 60
FOOT = ("BestBot sends no orders for this one: you place the trade yourself. "
        "Reminder, not an error: this strategy isn't proven to make money.")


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
    for m in pd.period_range(start - pd.Timedelta(days=31), end + pd.Timedelta(days=31), freq="M"):
        days = nyse.sessions(m.start_time, m.end_time.normalize())
        if len(days) > 4 and start <= days[-1] <= end:
            c = close_minute(days[-1])
            out.append({"id": f"monthend {days[-1].date()}", "rule": "monthend", "entry": days[-4], "exit": days[-1],
                        "sell_from": c - 30, "sell_by": c - 1})
        nxt = nyse.sessions((m + 1).start_time, (m + 1).end_time.normalize())
        if len(days) and len(nxt) >= 3 and start <= nxt[2] <= end:
            c = close_minute(nxt[2])
            out.append({"id": f"tom {days[-1].date()}", "rule": "tom", "entry": days[-1], "exit": nxt[2],
                        "sell_from": c - 30, "sell_by": c - 1})
    return sorted(out, key=lambda t: (t["entry"], t["id"]))


def month_closes() -> dict:
    """Yahoo daily closes: ^GSPC and ^NDX (price) and IEF (adjusted, so its monthly dividend isn't a loss)."""
    from bestbot_core import mix_paper as MP
    from qtr.data import download_yahoo
    out = {leg: MP.fetch(MP.INDICES[leg][0], refresh=True) for leg in ("US500", "US100")}
    out["IEF"] = download_yahoo("IEF", start="2025-06-01", refresh=True, cache_dir=MP.FORWARD)["close"].astype(float)
    return out


def monthend_legs(entry: pd.Timestamp, closes: dict) -> tuple[list[str], dict]:
    """The indices whose month-to-date return, to the last close before `entry`, trails IEF's by more than 2%."""
    first, prev = entry.to_period("M").start_time, nyse.previous_session(entry)

    def mtd(s: pd.Series) -> float:
        s = s.dropna()                                      # Yahoo can return a day without prices (IEF, 2026-12-14)
        base, cur = s[s.index < first], s[s.index < entry]
        if not len(base) or cur.index[-1] < prev:
            raise ValueError(f"no close for {prev.date()} yet")
        return float(cur.iloc[-1] / base.iloc[-1] - 1)
    bond = mtd(closes["IEF"])
    rel = {leg: mtd(closes[leg]) - bond for leg in ("US500", "US100")}
    return [leg for leg, x in rel.items() if x < LAG], rel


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


def sizes(rule: str, usd: float, levels: dict, legs=None) -> tuple[str, float]:
    """(one line per leg in Capital.com's minimum steps, dollars actually held). Never rounds up to the minimum."""
    from bestbot_core.mix_paper import INDICES
    per, parts, held = usd / len(RULES[rule]["legs"]), [], 0.0
    for leg in legs or RULES[rule]["legs"]:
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


def entry_message(t: dict, usd: float, levels: dict, legs=None, note: str = "") -> tuple[str, str, bool]:
    """(title, body, tradable). Not tradable: every leg is below Capital.com's minimum at this size."""
    r = RULES[t["rule"]]
    legs = list(legs or r["legs"])
    c, names = close_minute(t["entry"]), " + ".join(LABEL[x] for x in legs)
    size, held = sizes(t["rule"], usd, levels, legs)
    if not held and all(x in levels for x in legs):
        return (f"{r['name']}: no trade at your size",
                f"Nothing to buy: at your US Tech 100 money (${usd:,.0f}), every leg is below Capital.com's smallest "
                f"trade ({size}). BestBot never rounds up: a bigger position would risk more than tested. For your "
                f"information, the signal: {r['why'][0].lower()}{r['why'][1:]}{note} (iteration {r.get('it', 33)}). "
                f"{FOOT}", False)
    nights = (t["exit"] - t["entry"]).days
    when = "tomorrow" if nights == 1 else f"on {t['exit']:%A %d %B}"
    sell = (f"Sell {when} before {hhmm(t['sell_by'] + 1)} New York ({paris(t['exit'], t['sell_by'] + 1)} Paris)"
            + (", when the Fed's statement comes out" if t["rule"] == "fomc" else ", the close")
            + (" of the month's last session" if t["rule"] == "monthend" else ""))
    worst = (f"No stop-loss, as tested: the worst trade since 2010 lost {r['worst']:.1%}, about "
             f"${held * r['worst']:,.2f} at this size." if held else "No stop-loss, as tested.")
    hedge = (" Before you sell, a US Tech 100 bracket SELL alert would close this buy unless Capital.com's hedging "
             "mode is on (your CFD account, Trade Options)."
             if close_minute(t["exit"]) == 16 * 60 and "US100" in legs else "")
    first = "Close any US Tech 100 bracket trade still open first (it ends at the close anyway). "
    title = f"{r['name']}: BUY {names} before the {hhmm(c)} close"
    split = "split equally" if len(r["legs"]) == len(legs) else f"1/{len(r['legs'])} each"
    body = (f"{r['why']}{note} (iteration {r.get('it', 33)}, NOT PROVEN). Buy before {hhmm(c)} New York today ({paris(t['entry'], c)} Paris). {first}"
            f"{sell}; BestBot will remind you. Size (your US Tech 100 money, ${usd:,.0f}, {split}): {size}. "
            f"{worst} Held {nights} night{'s' if nights > 1 else ''}: about 0.02% of the position a night in "
            f"overnight fees if your index leverage is above 1:1, nothing at 1:1.{hedge} {FOOT}")
    return title, body, True


def exit_message(t: dict, now_minute: int, today: pd.Timestamp, legs=None) -> tuple[str, str]:
    r = RULES[t["rule"]]
    legs = " + ".join(LABEL[x] for x in (legs or r["legs"]))
    late = today > t["exit"] or now_minute > t["sell_by"]
    by = f"{hhmm(t['sell_by'] + 1)} New York ({paris(t['exit'], t['sell_by'] + 1)} Paris)"
    if late:
        return (f"{r['name']}: SELL {legs} now (this reminder is late)",
                f"The planned exit was before {by} on {t['exit'].date()}. Close the positions you bought on "
                f"{t['entry'].date()} for this trade now. {FOOT}")
    why = {"fomc": "the Fed's statement comes at 14:00", "holiday": "the market closes for the holiday",
           "monthend": "the month ends", "tom": "the turn-of-the-month days are over"}[t["rule"]]
    return (f"{r['name']}: SELL {legs} before {hhmm(t['sell_by'] + 1)} New York",
            f"Close the positions you bought on {t['entry'].date()} for this trade before {by}; {why}. {FOOT}")


def event_pass(st: dict, out, now_ny: pd.Timestamp, usd: float, levels=index_levels, closes=month_closes) -> None:
    now = now_ny.tz_localize(None) if now_ny.tzinfo is not None else now_ny
    today, minute = now.normalize(), now.hour * 60 + now.minute
    sent = st.setdefault("events_sent", {})                 # trade id -> "entry", "exit", "missed" or "none"
    held = st.setdefault("events_legs", {})                 # trade id -> the legs bought (month-end only)
    for t in trades(today - pd.Timedelta(days=10), today + pd.Timedelta(days=10)):
        state = sent.get(t["id"])
        if state is None and today == t["entry"]:
            c = close_minute(today)
            if c - 30 <= minute < c:
                legs, note = None, ""
                if t["rule"] == "monthend":
                    try:
                        legs, rel = monthend_legs(today, closes())
                    except Exception as e:                  # data not there yet: the next check retries
                        print(f"  Month-end: signal not available ({type(e).__name__}: {e}); retrying.", flush=True)
                        continue
                    lag = ", ".join(f"{LABEL[k]} {v:+.1%}" for k, v in rel.items())
                    if not legs:
                        sent[t["id"]] = "none"
                        print(f"  Month-end: no trade this month (month to date against IEF: {lag}).", flush=True)
                        continue
                    note, held[t["id"]] = f" (month to date against IEF: {lag})", legs
                title, body, ok = entry_message(t, usd, levels(legs or RULES[t["rule"]]["legs"]), legs, note)
                out.send(title, body, "event", {"trade": t["id"], "step": "entry" if ok else "too small"}, push=ok)
                sent[t["id"]] = "entry" if ok else "too small"      # too small: no position, so no exit reminder
            elif minute >= c:                              # entering after the close isn't the tested trade
                sent[t["id"]] = "missed"
                print(f"  {RULES[t['rule']]['name']}: entry window missed ({t['id']}); no trade.", flush=True)
        elif state is None and today > t["entry"]:
            sent[t["id"]] = "missed"
        elif state == "entry" and (today > t["exit"] or (today == t["exit"] and minute >= t["sell_from"])):
            out.send(*exit_message(t, minute, today, held.get(t["id"])), "event", {"trade": t["id"], "step": "exit"})
            sent[t["id"]] = "exit"
    old = str((today - pd.Timedelta(days=40)).date())
    for d in (sent, held):
        for k in [k for k in d if k.split()[-1] < old]:
            del d[k]
    last = FOMC[-1]
    if (last - today).days <= WARN_DAYS and st.get("events_fed_warned") != str(last.date()):
        out.send("BestBot: the Fed dates run out soon",
                 f"The last Fed decision day BestBot knows is {last.date()}. Add the next dates (federalreserve.gov, "
                 "FOMC calendar) to FOMC in bestbot_core/events.py, or the Fed-day alerts stop.", "event_warning")
        st["events_fed_warned"] = str(last.date())


def wrap_us_pass(A, s: dict, pass_fn=event_pass) -> None:
    """Check the Fed-day, pre-holiday, month-end and turn-of-the-month trades after each US Tech 100 pass (bot.alerts unchanged)."""
    if not enabled():
        return
    us_pass = A.us100_pass

    def us_and_events(st, out, usd, feed, now_ny, ex=None, stop_k=0.0):
        try:                                                # first: its seconds count, and the events' downloads can hang
            us_pass(st, out, usd, feed, now_ny, ex, stop_k)
        finally:
            if getattr(A, "FEED", None) is None:            # the run on time publishes first; the next one does these
                try:
                    pass_fn(st, out, now_ny, s["us100_usd"])
                except Exception as e:                      # never let these alerts stop the US Tech 100 checks
                    print(f"  Fed day / pre-holiday alerts: not checked ({type(e).__name__}: {e})", flush=True)

    A.us100_pass = us_and_events
