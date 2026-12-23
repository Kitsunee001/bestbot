"""The hosted US Tech 100 check on time (2026-12-23): decided seconds after the half hour instead of 6 minutes.

WHERE THE DELAY WAS (72 checks, 15-22 December 2026, GitHub's own timestamps, medians): the run is only created 346 s
after the half hour, because its slot is at :05 / :35; then 7 s in GitHub's queue, 20 s to set up Python, 4 s to
compute, 2 s to save. So the run now also starts at :56 / :26, sets up, loads everything that is known before the
check, and waits for the bar here. Nothing about the signal changes, and nothing is decided early:
  - the decision uses the same bar as before, and only once it is settled: read twice in a row with the same values, at
    least SETTLE_S after its minute ended (Yahoo shows a minute while it is still forming);
  - a missing bar, one that never settles, or a runner clock that is wrong by more than 3 seconds means no decision
    here: the :05 / :35 run is still there and takes the check as before. The saved list of checks done stops the
    second run from repeating the first.
Started by tools/relay.py with trigger=ontime (.github/workflows/hosted.yml sets BESTBOT_ONTIME=1).
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from bot import p0 as P

NY = "America/New_York"
SYMBOL = "QQQ"
SETTLE_S, GIVE_UP_S, READ_EVERY_S = 3.0, 45.0, 2.0
EARLY, LATE = pd.Timedelta(minutes=8), pd.Timedelta(minutes=3)
MAX_SKEW_S = 3.0


def utc_now() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")


def due_time(day, k: int) -> pd.Timestamp:
    return (pd.Timestamp(day).tz_localize(NY) + pd.Timedelta(minutes=570 + k + 1)).tz_convert("UTC")


def near(now: pd.Timestamp) -> tuple | None:
    """(day, check bar) of the US Tech 100 check that is due within EARLY, or was at most LATE ago."""
    day = now.tz_convert(NY).tz_localize(None).normalize()
    if not P.YahooMinuteFeed.trading_day(day):
        return None
    return next(((day, k) for k in P.CHECKS if -LATE <= due_time(day, k) - now <= EARLY), None)


def read_bar(feed, day, k) -> tuple | None:
    """Bar k as the source has it now (not the feed's 20-second copy), or None while it is missing. The feed fills a
    missing minute with the last close, which here would be a bar that hasn't arrived: that counts as missing."""
    feed._cache.pop((SYMBOL, str(pd.Timestamp(day).date())), None)
    a, last = feed._minute(SYMBOL, day)
    filled = k > 0 and (a[k] == a[k - 1, 3]).all()
    return tuple(map(float, a[k])) if last >= k and np.isfinite(a[k]).all() and not filled else None


def settled(feed, day, k, now=utc_now, sleep=time.sleep) -> dict | None:
    """Wait for bar k to be complete and unchanged between two reads; None if that takes longer than GIVE_UP_S."""
    due, first, prev, reads = due_time(day, k), None, None, 0
    after = lambda: (now() - due).total_seconds()
    while after() < 0:
        sleep(min(5.0, -after() + 0.01))
    while after() < GIVE_UP_S:
        try:
            v, reads = read_bar(feed, day, k), reads + 1
        except Exception as e:                              # a refused or lost answer: read again
            v = None
            print(f"  minute bars not read ({type(e).__name__})", flush=True)
        t = after()
        if v is not None:
            first = t if first is None else first
            if v == prev and t >= SETTLE_S:
                return {"bar_first_seen_s": round(first, 2), "bar_settled_s": round(t, 2), "reads": reads, "bar": v}
        prev = v
        sleep(READ_EVERY_S)
    return None


def clock_skew_s(get=None) -> float | None:
    """How far this machine's clock is surely off GitHub's, in seconds, or None if it can't be read. The answer's time was
    set between the request and its arrival, and has whole seconds, so only what falls outside that window counts. The
    first version took a slow answer for a wrong clock: +4.3 s on GitHub's own machines, twice. The second asked for an
    address GitHub answers from a copy up to 35 s old, and refused two checks of six (trial of 2026-12-23)."""
    import requests
    from bot.capital_com import http_date
    a = datetime.now(timezone.utc)
    try:
        server = http_date((get or requests.get)("https://api.github.com/rate_limit", timeout=5))     # never a cached copy
    except requests.RequestException:
        return None
    b = datetime.now(timezone.utc)
    if server is None:
        return None
    ahead, behind = (a - server).total_seconds() - 1, (b - server).total_seconds()
    return ahead if ahead > 0 else behind if behind < 0 else 0.0


def prepare(A, feed=None, now=utc_now, sleep=time.sleep, skew=clock_skew_s) -> bool:
    """Wait for the check and leave its feed, bar included, to bot.alerts. False: nothing to decide in this run."""
    hit = near(now())
    if hit is None:
        print("On time: no US Tech 100 check is near; nothing to do.", flush=True)
        return False
    day, k = hit
    t, st = P.check_time(k), A.load_state()
    if st.get("us_day") == str(day.date()) and t in st.get("us_done", []):
        print(f"On time: the {t} check is already done.", flush=True)
        return False
    off = skew()
    if off is not None and abs(off) > MAX_SKEW_S:
        print(f"On time: this machine's clock is off by {off:+.1f} s; the {t} check is left to the later run.", flush=True)
        return False
    feed = feed or P.YahooMinuteFeed()
    try:
        feed.band_history(SYMBOL, day), feed.prev_close(SYMBOL, day)      # known before the check: loaded now
        feed.prev_close("^NDX", day)                                      # for the phone's price check (intents.py)
    except Exception as e:                                                # read again after the bar
        print(f"  history not loaded early ({type(e).__name__})", flush=True)
    s = settled(feed, day, k, now, sleep)
    if s is None:
        print(f"On time: the {t} bar didn't settle in {GIVE_UP_S:g} s; the later run takes this check.", flush=True)
        return False
    print(f"On time: the {t} bar settled {s['bar_settled_s']:.1f} s after the half hour ({s['reads']} reads).", flush=True)
    A.FEED = feed
    A.btc_pass = A.archive_pass = lambda *a, **k: None      # the later run does the coins and the archive: publish first
    return True
