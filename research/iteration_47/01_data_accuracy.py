"""Iteration 47, part 3: do Yahoo's prices change after the fact, and does it change US Tech 100 decisions?

Iteration 42 found 17 of 120 hosted decisions it couldn't reproduce and blamed Yahoo's revisions. Here every hosted
decision since 7 December 2026 (git history of state/alerts/state.json on main) is recomputed with
  - two rules: iteration 42's (the rule's own exits, no gap filter) and the one that was live (stop, target, gap filter);
  - two copies of the data: the minutes BestBot saved each evening, and Yahoo's answer today.
It also runs the live rule on other sources: the index itself (^NDX) and its future (NQ=F).

  python research/iteration_47/01_data_accuracy.py <folder with Yahoo's answers, see 00_download.py>
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from bestbot_core.brackets import GAP_MIN, US100Bracket  # noqa: E402
from bot import alerts as A  # noqa: E402
from bot import nyse  # noqa: E402
from bot import p0 as P  # noqa: E402

NY, OUT = "America/New_York", Path(__file__).parent / "results" / "data_accuracy.json"
FILTER_FROM = "2026-12-08"                       # the gap filter went live on 7 December at 20:44 UTC+1, during that session


def frame(r: dict) -> pd.DataFrame:
    q = r["indicators"]["quote"][0]
    return pd.DataFrame({x: q[x] for x in ("open", "high", "low", "close")}, dtype=float,
                        index=pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_convert(NY))


def yahoo(folder: Path, sym: str):
    """{day: (390, 4) raw minutes}, the 5-minute frame, daily closes."""
    m = pd.concat([frame(p) for p in json.loads((folder / f"{sym}_1m.json").read_text())])
    m = m[~m.index.duplicated()].between_time("09:30", "15:59")
    days = {}
    for d, g in m.groupby(m.index.normalize().tz_localize(None)):
        a = np.full((P.N, 4), np.nan)
        a[(g.index.hour * 60 + g.index.minute - 570).values] = g.values
        days[d] = a
    f = frame(json.loads((folder / f"{sym}_5m.json").read_text())).between_time("09:30", "15:59")
    c = frame(json.loads((folder / f"{sym}_1d.json").read_text()))["close"]
    c.index = c.index.normalize().tz_localize(None)
    return days, f, c


class Feed:
    """The live feed's answers from stored data. `close`: where the previous close comes from, "daily" (as live) or
    "minutes" (the last minute of the session before)."""

    def __init__(self, days, five, daily, close="daily"):
        self.days, self.daily, self.close = days, daily, close
        self.five, self.day = five, five.index.normalize().tz_localize(None)

    def has(self, s, d):
        return d in self.days and np.isfinite(self.days[d][0, 0])

    def today(self, s, d):
        a = self.days[d].copy()
        for k in range(1, len(a)):
            if np.isnan(a[k, 3]):
                a[k] = a[k - 1, 3]
        return a.T

    def prev_close(self, s, d):
        p = nyse.previous_session(d)
        c = self.daily.get(p, np.nan) if self.close == "daily" else np.nan
        if not np.isfinite(c):
            g = self.five[self.day == p]["close"].dropna()
            c = g.iloc[-1] if len(g) else np.nan
        return float(c)

    def band_history(self, s, d, n=14):
        past = [x for x in sorted(set(self.day[self.day < d])) if P.YahooMinuteFeed.trading_day(x)][-n:]
        cl, op = [], []
        for x in past:
            g = self.five[self.day == x]
            at = g["close"].groupby(g.index.time).last()
            cl.append([at.get((pd.Timestamp(x) + pd.Timedelta(minutes=566 + k)).time(), np.nan) for k in P.CHECKS])
            op.append(g["open"].iloc[0])
        return (np.array(cl), np.array(op)) if len(past) == n else None


def decisions(feed, days, rule: str) -> dict:
    out = {}
    for d in days:
        if not feed.has("QQQ", d):
            continue
        gap = GAP_MIN if str(d.date()) >= FILTER_FROM else None
        eng = A.US100(feed) if rule == "iteration 42" else US100Bracket(feed, stop_k=1.0, target_r=3.0, gap_min=gap)
        for k in P.CHECKS:
            r = eng.check(d, k)
            if r:
                out[str(d.date()), P.check_time(k)] = (eng.pos, r[2])
    return out


def hosted() -> dict:
    """(day, check): the position held after it, in the first saved state that lists the check as done."""
    git = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, check=True).stdout
    out = {}
    for h in reversed(git("log", "origin/main", "--format=%H", "--", "state/alerts/state.json").split()):
        st = json.loads(git("show", f"{h}:state/alerts/state.json"))
        for c in st.get("us_done", []):
            out.setdefault((st["us_day"], c), st.get("us_pos"))
    return out


def compare(a: dict, b: dict) -> dict:
    both = sorted(set(a) & set(b))
    pos = lambda x: x[0] if isinstance(x, tuple) else x
    bad = [k for k in both if pos(a[k]) != pos(b[k])]
    return {"checks": len(both), "different": len(bad), "days": sorted({k[0] for k in bad}),
            "which": [f"{k[0]} {k[1]}: {pos(a[k])} / {pos(b[k])}" for k in bad][:40]}


def main(folder: Path) -> None:
    src = {s: yahoo(folder, s) for s in ("QQQ", "^NDX", "NQ=F")}
    saved = {}
    for f in sorted((ROOT / "data/raw/forward/qqq_1m").glob("*.csv")):
        a = pd.read_csv(f)
        x = np.full((P.N, 4), np.nan)
        x[a["minute"]] = a[["open", "high", "low", "close"]].where(a["filled"] == 0)
        saved[pd.Timestamp(f.stem)] = x
    days = [d for d in sorted(src["QQQ"][0]) if P.YahooMinuteFeed.trading_day(d)]
    res = {"days_with_yahoo_minutes": [str(days[0].date()), str(days[-1].date()), len(days)]}

    # 1. revised, missing and added minutes
    q, both = src["QQQ"][0], [d for d in days if d in saved]
    A_, B_ = np.stack([saved[d] for d in both]), np.stack([q[d] for d in both])
    ok = np.isfinite(A_[..., 3]) & np.isfinite(B_[..., 3])
    bp = np.abs(B_[..., 3] / A_[..., 3] - 1)[ok] * 1e4
    res["revisions"] = {"sessions": len(both), "minutes": int(ok.sum()), "close_changed": int((bp > 1e-3).sum()),
                        "over_1bp": int((bp > 1).sum()), "worst_bp": round(float(bp.max()), 2),
                        "missing_when_saved": int(np.isnan(A_[..., 3]).sum()), "missing_now": int(np.isnan(B_[..., 3]).sum()),
                        "check_bars_changed": int(sum(abs(saved[d][k, 3] / q[d][k, 3] - 1) > 1e-7 for d in both for k in P.CHECKS)),
                        "check_bars": len(both) * len(P.CHECKS)}
    # 2. the hosted decisions, two rules and two copies
    live, now = hosted(), Feed(*src["QQQ"])
    then = Feed({**{d: q[d] for d in days}, **saved}, *src["QQQ"][1:])
    since = [d for d in days if d >= pd.Timestamp("2026-12-07")]
    for name, feed in (("Yahoo today", now), ("saved each evening", then)):
        for rule in ("iteration 42", "live"):
            r = decisions(feed, since, rule)
            res[f"hosted vs {rule} rule, {name}"] = compare(live, r)
            res[f"iteration 42's days, {rule} rule, {name}"] = compare({k: v for k, v in live.items() if k[0] <= "2026-12-18"}, r)
    # 3. other sources, all days with 14 sessions before them
    base = decisions(now, days, "live")
    for s in ("^NDX", "NQ=F"):
        o = decisions(Feed(*src[s]), days, "live")
        res[f"QQQ vs {s}"] = compare(base, o)
        side = lambda i: int(i["price"] > i["upper"]) - int(i["price"] < i["lower"])
        both_ = set(base) & set(o)
        res[f"QQQ vs {s}"]["outside_the_band_differs"] = sum(side(base[k][1]) != side(o[k][1]) for k in both_)
    m = decisions(Feed(*src["QQQ"], close="minutes"), days, "live")
    res["previous close: daily vs last minutes"] = compare(base, m)
    # 4. the previous close
    c, g = src["QQQ"][2], src["QQQ"][1]
    last = g["close"].dropna().groupby(g["close"].dropna().index.normalize().tz_localize(None)).last()
    j = pd.concat([c, last], axis=1, keys=["d", "m"]).loc[last.index]
    res["daily_close"] = {"sessions": len(j), "missing": [str(x.date()) for x in j.index[j["d"].isna()]],
                          "against_last_minute_bp_median_max": [round(float(x), 2) for x in
                                                               ((j.d / j.m - 1).abs() * 1e4).agg(["median", "max"])]}
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
