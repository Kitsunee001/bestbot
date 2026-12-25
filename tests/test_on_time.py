"""The on-time check (bestbot_core/on_time.py) and the shadow simulator (bestbot_core/shadow.py): never a decision on a
bar that is still forming, and the same decision as the :05 run. A saved session is served minute by minute."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import on_time as T
from bestbot_core import shadow as S
from bot import p0 as P
from bot import variant_paper as VP

DAY = pd.Timestamp("2026-12-22")
PANEL = VP.load_panel()[0]
K = P.CHECKS[5]                                         # 12:30 New York, a real short signal


class Clock:
    def __init__(self, after_s: float, k=K):
        self.t = T.due_time(DAY, k) + pd.Timedelta(seconds=after_s)

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += pd.Timedelta(seconds=s)


def live_feed(clock, bar_delay_s=0.0, changes_until_s=0.0, k=K, refuse=0):
    """Yahoo's behaviour: the current minute is shown while it forms, a finished one can come late or still change."""
    i = list(PANEL.dates).index(DAY)
    full = np.stack([PANEL.O[i], PANEL.H[i], PANEL.L[i], PANEL.C[i]], axis=1)
    calls = {"n": 0}

    def source(s, date):
        calls["n"] += 1
        if calls["n"] <= refuse:
            raise ConnectionError("429")
        since_open = (clock.t - T.due_time(DAY, -1)).total_seconds()
        a = np.where(np.arange(390)[:, None] <= int(since_open // 60), full, np.nan)
        after = (clock.t - T.due_time(DAY, k)).total_seconds()
        if after < bar_delay_s:
            a[k:] = np.nan
        elif after < changes_until_s:
            a[k, 3] += 0.01 * (changes_until_s - after)
        return a
    f = S.LiveFeed(PANEL, clock=lambda: clock.t.tz_convert(T.NY), source=source)
    f.calls = calls
    return f


@pytest.mark.parametrize("kw,at_least", [({}, 3.0), ({"changes_until_s": 11}, 11.0), ({"bar_delay_s": 20}, 20.0),
                                         ({"refuse": 3}, 3.0)])
def test_a_bar_counts_only_once_it_is_complete_and_unchanged(kw, at_least):
    c = Clock(-90)
    f = live_feed(c, **kw)
    s = T.settled(f, DAY, K, c.now, c.sleep)
    assert at_least <= s["bar_settled_s"] <= at_least + 6
    i = list(PANEL.dates).index(DAY)
    assert s["bar"] == tuple(float(x[i, K]) for x in (PANEL.O, PANEL.H, PANEL.L, PANEL.C))


def test_a_bar_that_never_comes_gives_no_decision():
    c = Clock(-10)
    assert T.settled(live_feed(c, bar_delay_s=1e9), DAY, K, c.now, c.sleep) is None
    assert (c.t - T.due_time(DAY, K)).total_seconds() < T.GIVE_UP_S + 5


def prepare(after_s, state=None, skew=0.0, **kw):
    c = Clock(after_s)
    A = SimpleNamespace(load_state=lambda: state or {}, FEED=None, btc_pass="btc", archive_pass="archive")
    return T.prepare(A, live_feed(c, **kw), c.now, c.sleep, lambda: skew), A, c


def test_the_run_waits_for_its_check_and_leaves_everything_else_to_the_later_run():
    ok, A, c = prepare(-240)
    assert ok and A.FEED is not None and A.btc_pass != "btc"
    assert 3 <= (c.t - T.due_time(DAY, K)).total_seconds() < 10
    for after, kw in ((-1000, {}), (400, {}), (-240, {"skew": 9.0}), (-240, {"bar_delay_s": 1e9}),
                      (-240, {"state": {"us_day": "2026-12-22", "us_done": ["12:30"]}})):
        ok, A, _ = prepare(after, **kw)
        assert not ok and A.FEED is None and A.btc_pass == "btc", (after, kw)
    assert T.near(pd.Timestamp("2026-12-25 15:28", tz="UTC")) is None        # a holiday
    assert T.near(pd.Timestamp("2026-12-24 15:28", tz="UTC")) is None        # an early close: no trades


def test_the_on_time_decision_is_the_one_the_late_run_took():
    """The real short of 22 December (state/trades.json: published 17:36:09 UTC), here decided within 10 seconds."""
    c = Clock(-20)
    feed = live_feed(c)
    sh = S.Shadow(feed, None, now=c.now, sleep=c.sleep)
    for k in P.CHECKS[:5]:
        assert sh.check(DAY, k, timed=False)["entry"] == 0
    r = sh.check(DAY, K)
    assert r["entry"] == -1 and 3 <= r["decided_s"] < 10 and r["result_type"] == "simulated" and not r["revised"]
    assert r["sigma"] == pytest.approx(0.009111437502769961, rel=2e-3)       # the stop distance the hosted bot published


def test_a_whole_shadow_session_and_its_report(tmp_path):
    c = Clock(-300, k=P.CHECKS[2])                                           # started late: two checks already past
    feed = live_feed(c, k=P.CHECKS[2])
    chart = SimpleNamespace(last_price=None)

    def download(*a, **k):
        i, m = list(PANEL.dates).index(DAY), int((c.t - T.due_time(DAY, -1)).total_seconds() // 60)
        chart.last_price = (0, float(PANEL.C[i, min(m, 389)]))
    chart.download = download
    log = tmp_path / "s.jsonl"
    sh = S.Shadow(feed, chart, log, c.now, c.sleep)
    sh.session(DAY)
    import json
    rows = [json.loads(x) for x in log.read_text().splitlines()]
    assert len(rows) == 12 and [r["timed"] for r in rows[:3]] == [False, False, True]
    entry = next(r for r in rows if r.get("entry"))
    assert entry["fills"]["today's schedule"]["price"] and entry["fills"]["today's schedule"]["at_s"] > 390
    text = S.report(rows)
    assert "p95" in text and "no order was placed" in text


def test_refused_reads_do_not_end_the_shadow_session(tmp_path):
    c = Clock(-1000, k=P.CHECKS[2])                                          # two checks past, Yahoo refuses at first
    log = tmp_path / "s.jsonl"
    S.Shadow(live_feed(c, k=P.CHECKS[2], refuse=4), None, log, c.now, c.sleep).session(DAY)
    assert len(log.read_text().splitlines()) == 12 and "not read" not in log.read_text()


def test_the_shadow_simulator_cannot_trade():
    src = (ROOT / "bestbot_core" / "shadow.py").read_text() + (ROOT / "bestbot_core" / "on_time.py").read_text()
    for word in ("open_position", "close_position", "CapitalCom", "Executor", "CAPITAL_"):
        assert word not in src


def test_replay_fills_later_at_the_later_price():
    df = S.replay(PANEL, delays_s=(0.0, 60.0))
    a, b = df[df.delay_s == 0].reset_index(), df[df.delay_s == 60].reset_index()
    i, k = list(PANEL.dates).index(pd.Timestamp(b.day[0])), [P.check_time(x) for x in P.CHECKS].index(b.check[0])
    assert len(a) == len(b) > 3 and b.entry[0] == PANEL.O[i, P.CHECKS[k] + 2]


@pytest.mark.parametrize("off,takes,want", [(0, 4.5, 0), (6, 0.1, 6), (-6, 0.1, -6), (1, 0.1, 0)])
def test_a_slow_answer_is_not_a_wrong_clock(monkeypatch, off, takes, want):
    """off: this machine's clock ahead of GitHub's; takes: seconds until the answer arrives."""
    from email.utils import format_datetime
    from types import SimpleNamespace
    true = [datetime(2026, 12, 23, 17, 26, 0, 300000, tzinfo=timezone.utc)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return true[0] + timedelta(seconds=off)

    def head(url, timeout):
        r = SimpleNamespace(headers={"Date": format_datetime(true[0].replace(microsecond=0), usegmt=True)})
        true[0] += timedelta(seconds=takes)
        return r
    monkeypatch.setattr(T, "datetime", Clock)
    assert abs(T.clock_skew_s(head) - want) <= 1.0


def test_a_whole_real_session_on_time_enters_and_leaves_within_seconds(monkeypatch):
    """22 December 2026 through the on-time slots alone. That day's own runs published the short 369 s after 12:30 and its
    close 16 minutes after 15:30, and the account's two shorts were closed at 15:48:25."""
    from bestbot_core import brackets as B
    from bestbot_core import live
    from bot import alerts as A
    c, sent, st = Clock(0), [], {}
    after = lambda k: (c.t - T.due_time(DAY, k)).total_seconds()
    monkeypatch.setattr(B, "bracket_order", lambda ex, s, new, *a: sent.append(("open", new, after(K))))
    monkeypatch.setattr(A, "trade", lambda ex, key, name, target, *a, **k: sent.append(("close", target, after(359))))
    monkeypatch.setattr(B.D, "append", lambda row: None)
    out = SimpleNamespace(send=lambda *a, **k: None)
    run = B.make_pass({**live.settings(), "us100_exit_time": "15:30"})
    for k in P.CHECKS:
        c.t = T.due_time(DAY, k) - pd.Timedelta(minutes=3)
        bot = SimpleNamespace(load_state=lambda: st, FEED=None)
        assert T.prepare(bot, live_feed(c, k=k), c.now, c.sleep, lambda: 0.0)
        run(st, out, 40.0, bot.FEED, c.t.tz_convert(T.NY), None, 1.0)
    assert [(w, t) for w, t, _ in sent] == [("open", -1), ("close", 0)] and len(st["us_done"]) == 12
    assert all(3 <= s < 10 for *_, s in sent), sent
