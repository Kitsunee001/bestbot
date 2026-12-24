"""US Tech 100 shadow execution (2026-12-23): when would each signal really have been executed, and at what price?

NOTHING HERE CAN TRADE: it has no broker object, reads no credential and imports no order code. It takes the decision
with the live engine itself (bestbot_core/brackets.py US100Bracket with the opening-gap filter), on live or saved QQQ
bars, and writes down when an order would have left under each execution design, and the price at that moment.

  python -m bestbot_core.shadow --live [--out FOLDER]     # today's session, New York time; Ctrl+C is safe
  python -m bestbot_core.shadow --replay                  # the saved sessions (data/raw/forward/qqq_1m)
  python -m bestbot_core.shadow --report FILE.jsonl       # median, p95 and worst case of a live log

RULES IT KEEPS: a check is decided only when its bar is settled (bestbot_core/on_time.py, the rule the hosted run
uses) and passes the data checks of bestbot_core/data_quality.py. A bar that changes afterwards is reported ("revised").

DESIGNS (seconds from the decision to the order leaving). Each is an assumption with its source, never a measurement
of a real order; the prices at those moments are real QQQ prices (last trade, so the spread is not included):
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from bestbot_core import data_quality as DQ
from bestbot_core.brackets import GAP_MIN, TARGET_R, US100Bracket
from bestbot_core.on_time import due_time, read_bar, settled
from bot import p0 as P

ROOT = Path(__file__).resolve().parents[1]
NY = "America/New_York"
SYMBOL = "QQQ"
WATCH_S = 75.0
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/"
# name: seconds after the decision (not after the half hour) until the order leaves, median case
DESIGNS = {
    "device decides, prewarmed": 0.6,        # 2 broker requests at 0.2 s + spacing (research iteration 42, simulated)
    "hosted on time, phone follows": 15.0,   # commit 2 s (real median) + half a 20 s poll + 8 broker requests 2.7 s
}
TODAY_S = 381.0 + 10.0 + 2.7                 # today, after the half hour: published at 381 s (real median of 72 checks,
                                             # 15-22 Dec 2026) + half a 20 s poll + 8 broker requests
__doc__ += "".join(f"  - {k}: {v:g} s after the decision\n" for k, v in DESIGNS.items()) + \
           f"  - today's schedule: {TODAY_S:.0f} s after the half hour\n"


# =============================================================================== prices
class Chart:
    """Yahoo's chart API with the one yfinance call bot.p0.YahooMinuteFeed makes (download), so the live feed class is
    used unchanged. Yahoo answers 429 (too many requests) now and then: one retry after a pause, and counted."""

    def __init__(self, http=None, sleep=time.sleep, tries: int = 2):
        self.http, self.sleep, self.tries, self.refused = http or requests.Session(), sleep, tries, 0
        self.last_price = None               # (exchange time in UTC seconds, price) of the latest answer

    def download(self, symbol, start=None, end=None, period=None, interval="1m", **_):
        q = {"interval": interval, "includePrePost": "false"}
        if period:
            q["range"] = period
        else:
            q["period1"] = int(pd.Timestamp(start, tz=NY).timestamp())
            q["period2"] = int(pd.Timestamp(end, tz=NY).timestamp())
        for i in range(self.tries):
            r = self.http.get(CHART + symbol, params=q, headers={"User-Agent": "research-client"}, timeout=10)
            if r.status_code != 429:
                break
            self.refused += 1
            self.sleep(2.0)
        r.raise_for_status()
        x = r.json()["chart"]["result"][0]
        m = x.get("meta") or {}
        if m.get("regularMarketPrice"):
            self.last_price = (m.get("regularMarketTime"), float(m["regularMarketPrice"]))
        if not x.get("timestamp"):
            return pd.DataFrame()
        b = x["indicators"]["quote"][0]
        return pd.DataFrame({c.capitalize(): b[c] for c in ("open", "high", "low", "close")}, dtype=float,
                            index=pd.to_datetime(x["timestamp"], unit="s", utc=True).tz_convert(NY))


class LiveFeed(P.YahooMinuteFeed):
    """The live feed, with the noise band's history and the previous close from the saved sessions
    (data/raw/forward/qqq_1m) instead of two more downloads: known before the check, so only the day's minutes are
    asked for after it. Recomputing 133 hosted decisions (7-22 Dec 2026) from these files matched every one."""

    def __init__(self, panel, **kw):
        super().__init__(**kw)
        self.panel, self.saved = panel, P.ReplayFeed({SYMBOL: panel}, pd.DatetimeIndex(panel.dates))

    def _row(self, date) -> int:
        """Rows saved before `date`; the last one must be the previous full session."""
        i = int(pd.DatetimeIndex(self.panel.dates).searchsorted(pd.Timestamp(date)))
        prev = P.nyse.previous_session(pd.Timestamp(date))
        while not self.trading_day(prev):                   # early closes aren't in the band's history
            prev = P.nyse.previous_session(prev)
        if i == 0 or pd.Timestamp(self.panel.dates[i - 1]) != prev:
            raise P.FeedError(f"the saved sessions don't reach {prev.date()}: run the paper step first")
        return i

    def _band_history(self, s, date, n):
        i = self._row(date)
        return None if i < n else (self.panel.C[i - n:i][:, P.CHECKS], self.panel.O[i - n:i, 0])

    def _prev_close(self, s, date):
        return float(self.panel.C[self._row(date) - 1, -1])


# =============================================================================== live session
class Shadow:
    def __init__(self, feed, chart=None, log: Path | None = None, now=lambda: pd.Timestamp.now(tz="UTC"),
                 sleep=time.sleep, watch_s: float = WATCH_S):
        self.feed, self.chart, self.log, self.now, self.sleep, self.watch_s = feed, chart, log, now, sleep, watch_s
        self.eng = US100Bracket(feed, SYMBOL, stop_k=1.0, target_r=TARGET_R, gap_min=GAP_MIN)

    def after(self, due) -> float:
        return round((self.now() - due).total_seconds(), 2)

    def check(self, day, k, timed: bool = True) -> dict:
        due = due_time(day, k)
        row = {"result_type": "simulated", "day": str(pd.Timestamp(day).date()), "check": P.check_time(k),
               "due_utc": due.isoformat(), "timed": timed}
        s = settled(self.feed, day, k, self.now, self.sleep) if timed else {"bar": read_bar(self.feed, day, k)}
        if s is None or s["bar"] is None:
            return self.write({**row, "status": "the bar never settled: no decision"})
        row.update({x: v for x, v in s.items() if x != "bar"})
        O, H, L, C = self.feed.today(SYMBOL, day)
        bad = DQ.minute_problems(O, H, L, C, k, self.feed.prev_close(SYMBOL, day))
        if bad:
            return self.write({**row, "status": f"data checks failed: {'; '.join(bad)}"})
        t0 = time.perf_counter()
        res = self.eng.check(day, k)
        row["compute_ms"] = round((time.perf_counter() - t0) * 1e3, 2)
        if res is None:
            return self.write({**row, "status": "no decision (data missing)"})
        old, new, info = res
        old = 0 if info["exit"] else old
        row.update({"status": "ok", "position": new, "entry": new if new and not old else 0,
                    "price": info["price"], "upper": info["upper"], "lower": info["lower"], "sigma": info["sigma"]})
        if timed:
            row["decided_s"] = self.after(due)
            row["fills"] = self.watch(due, row["decided_s"], [row["decided_s"] + x for x in DESIGNS.values()] +
                                      ([TODAY_S] if row["entry"] else []), info["price"], row["entry"] or None)
            again = read_bar(self.feed, day, k)
            row["revised"] = again is not None and again != s["bar"]
            if row["revised"]:                              # how far, and would the rule have seen another side?
                side = lambda c: int(c > info["upper"]) - int(c < info["lower"])
                row["revised_bp"] = round((again[3] / s["bar"][3] - 1) * 1e4, 2)
                row["revision_changes_side"] = side(again[3]) != side(s["bar"][3])
        return self.write(row)

    def watch(self, due, start: float, moments: list[float], ref: float, side) -> dict:
        """The last trade price at each design's moment, and the path up to then. drift_bp: how far the price moved
        from the decision price; for a signal, positive = worse for the trade."""
        path, names = [], [*DESIGNS, "today's schedule"]
        for m in sorted({*moments, 9.0, 30.0, self.watch_s}):          # one read per moment: Yahoo refuses frequent readers
            while self.after(due) < m:
                self.sleep(min(1.0, m - self.after(due) + 0.01))
            try:
                if self.chart is not None:
                    df = self.chart.download(SYMBOL, period="1d")
                    ts, px = self.chart.last_price
                    bar = due - pd.Timedelta(minutes=1)     # the decided minute as it reads now: is it final?
                    done = df is not None and bar in df.index
                    path.append((self.after(due), px, ts, float(df.at[bar, "Close"]) if done else None))
            except Exception:                               # a missing price is a gap in the path, not an error
                pass
        out = {"path": path}
        for name, m in zip(names, moments):
            t, px = next(((t, p) for t, p, *_ in path if m <= t < m + 10), (None, None))
            out[name] = {"at_s": round(m, 1), "read_s": t, "price": px,
                         "drift_bp": None if px is None else round((px / ref - 1) * 1e4 * (side or 1), 2)}
        return out

    def write(self, row: dict) -> dict:
        print({x: v for x, v in row.items() if x != "fills"}, flush=True)
        if self.log is not None:
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log, "a") as f:
                f.write(json.dumps(row, default=float) + "\n")
        return row

    def session(self, day) -> None:
        """Every check of the day. The ones already past are decided at once (position only, no timing)."""
        for k in P.CHECKS:
            due = due_time(day, k)
            if self.after(due) > 30:
                self.attempt(day, k, tries=10)                 # later checks need its position
                continue
            while self.after(due) < -20:
                self.sleep(min(5.0, -20 - self.after(due) + 0.1))
            try:                                            # everything but the last minutes, before it is needed
                self.feed.band_history(SYMBOL, day), self.feed.prev_close(SYMBOL, day)
            except Exception as e:
                print(f"  history not read yet ({type(e).__name__})", flush=True)
            while self.after(due) < 0:
                self.sleep(min(0.25, -self.after(due) + 0.01))
            self.attempt(day, k)

    def attempt(self, day, k, tries: int = 1) -> None:
        """One refused read (Yahoo's 429) must not end the session: tried again if there is time, else written down."""
        for i in range(tries):
            try:
                self.check(day, k, timed=tries == 1)
                return
            except Exception as e:
                why = type(e).__name__
            if i + 1 < tries:
                self.sleep(20.0)
        self.write({"result_type": "simulated", "day": str(pd.Timestamp(day).date()), "check": P.check_time(k),
                    "timed": tries == 1, "status": f"prices not read ({why}): no decision"})


# =============================================================================== saved sessions
def replay(panel, delays_s=(0.0, 4.0, 19.0, 60.0, 120.0, TODAY_S), gap_min=GAP_MIN, exit_bar: int = 360) -> pd.DataFrame:
    """Every live-rule trade of the saved sessions, filled `delay` seconds after the half hour. Inside a minute the
    price is a straight line from its open to its close (there is no tick data), so seconds are an approximation.
    Costs as in the backtest: 1 bp a side, 1 bp more on a stop."""
    feed = P.ReplayFeed({SYMBOL: panel}, pd.DatetimeIndex(panel.dates))
    rows = []
    for day in panel.dates:
        eng = US100Bracket(feed, SYMBOL, stop_k=1.0, target_r=TARGET_R, gap_min=gap_min)
        O, H, L, C = feed.today(SYMBOL, day)
        for k in P.CHECKS:
            res = eng.check(day, k)
            if res is None or k + 1 >= exit_bar:
                continue
            old, side, info = res
            if side == 0 or (old and not info["exit"]):
                continue
            for d in delays_s:
                b, f = k + 1 + int(d // 60), (d % 60) / 60
                entry, dist = O[b] + (C[b] - O[b]) * f, info["sigma"]
                stop, target, px, how = entry * (1 - side * dist), entry * (1 + side * TARGET_R * dist), O[exit_bar], "close"
                for j in range(b if f == 0 else b + 1, exit_bar):
                    if (L[j] <= stop) if side > 0 else (H[j] >= stop):
                        px, how = (min(O[j], stop) if side > 0 else max(O[j], stop)) * (1 - side * 1e-4), "stop"
                        break
                    if (H[j] >= target) if side > 0 else (L[j] <= target):
                        px, how = (max(O[j], target) if side > 0 else min(O[j], target)), "target"
                        break
                rows.append({"result_type": "simulated", "day": str(pd.Timestamp(day).date()), "check": P.check_time(k),
                             "side": side, "delay_s": d, "entry": float(entry), "exit": float(px), "how": how,
                             "drift_bp": side * (entry / O[k + 1] - 1) * 1e4,
                             "net_bp": (side * (px / entry - 1) - 2e-4) * 1e4})
    return pd.DataFrame(rows)


# =============================================================================== report
def report(rows: list[dict]) -> str:
    timed = [r for r in rows if r.get("timed") and r.get("status") == "ok"]
    lines = [f"Shadow log: {len(rows)} checks, {len(timed)} decided on time. SIMULATED: no order was placed.",
             f"{'seconds after the half hour':34s} {'median':>8s} {'p95':>8s} {'worst':>8s}"]

    def line(name, xs):
        xs = [x for x in xs if x is not None]
        if xs:
            lines.append(f"{name:34s} {np.median(xs):8.2f} {np.percentile(xs, 95):8.2f} {max(xs):8.2f}")
    for key in ("bar_first_seen_s", "bar_settled_s", "decided_s"):
        line(key, [r.get(key) for r in timed])
    lines.append("price move from the decision price, bp (absolute):")
    for d in (*DESIGNS, "today's schedule"):
        line(d, [abs(f["drift_bp"]) for r in timed for f in [r.get("fills", {}).get(d) or {}]
                 if f.get("drift_bp") is not None])
    lines.append(f"bars revised after the decision: {sum(bool(r.get('revised')) for r in timed)} of {len(timed)} "
                 f"(largest {max([abs(r.get('revised_bp') or 0.0) for r in timed], default=0.0):.1f} bp, "
                 f"{sum(bool(r.get('revision_changes_side')) for r in timed)} would change the side); "
                 f"entries: {sum(bool(r.get('entry')) for r in rows)}")
    return "\n".join(lines)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="US Tech 100 shadow execution. It never places an order.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--live", action="store_true")
    g.add_argument("--replay", action="store_true")
    g.add_argument("--report", metavar="FILE")
    ap.add_argument("--out", type=Path, default=ROOT / "logs" / "shadow")
    a = ap.parse_args(argv)
    if a.report:
        print(report([json.loads(x) for x in Path(a.report).read_text().splitlines() if x.strip()]))
    elif a.replay:
        from bot import variant_paper as VP
        panel, _ = VP.load_panel()
        df = replay(panel)
        print(df.groupby("delay_s").agg(trades=("net_bp", "size"), net_bp=("net_bp", "mean"),
                                        median_drift_bp=("drift_bp", "median"), worst_drift_bp=("drift_bp", "max")).round(1))
        print(f"{df.day.nunique()} days with a trade: far too few to judge any delay. SIMULATED fills.")
    else:
        day = pd.Timestamp.now(tz=NY).tz_localize(None).normalize()
        if not P.YahooMinuteFeed.trading_day(day):
            raise SystemExit("No full New York session today.")
        from bot import variant_paper as VP
        chart, feed = Chart(), LiveFeed(VP.load_panel()[0])
        feed._yf = chart
        Shadow(feed, chart, a.out / f"shadow_{day.date()}.jsonl").session(day)


if __name__ == "__main__":
    main()
