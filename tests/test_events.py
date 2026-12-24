"""Fed-day, pre-holiday and month-end alerts (bestbot_core/events.py, 2026-12-14)."""
import pandas as pd

from bestbot_core import events as E

LEVELS = {"US500": 6800.0, "US100": 25500.0, "US2000": 2450.0, "US30": 48000.0}


class Out:
    def __init__(self):
        self.sent = []

    def send(self, title, body, kind, extra=None, push=True):
        self.sent.append((title, body, kind, extra or {}, push))


def closes(us500=0.0, us100=0.0, ief=0.0, last="2026-12-24", first="2026-11-30"):
    """Daily closes with the given month-to-date moves from `first` to `last`."""
    idx = pd.DatetimeIndex([first, last])
    return lambda: {"US500": pd.Series([100.0, 100 * (1 + us500)], idx), "US100": pd.Series([100.0, 100 * (1 + us100)], idx),
                    "IEF": pd.Series([100.0, 100 * (1 + ief)], idx)}


def run(times, usd=1000.0, st=None, month=None):
    st, out = st if st is not None else {}, Out()
    month = month or closes(last="2027-01-25", first="2026-12-31")      # flat: no month-end trade
    for t in times:
        E.event_pass(st, out, pd.Timestamp(t, tz=E.NY), usd, levels=lambda legs: LEVELS, closes=month)
    return st, out


def test_schedule_dec_2026_to_jan_2027():
    got = {t["id"]: t for t in E.trades(pd.Timestamp("2026-12-15"), pd.Timestamp("2027-01-31"))}
    xmas = got["holiday 2026-12-25"]
    assert (xmas["entry"], xmas["exit"]) == (pd.Timestamp("2026-12-23"), pd.Timestamp("2026-12-24"))
    assert (xmas["sell_from"], xmas["sell_by"]) == (12 * 60 + 30, 12 * 60 + 59)      # 13:00 early close
    ny = got["holiday 2027-01-01"]
    assert (ny["entry"], ny["exit"]) == (pd.Timestamp("2026-12-30"), pd.Timestamp("2026-12-31"))
    mlk = got["holiday 2027-01-18"]
    assert (mlk["entry"], mlk["exit"]) == (pd.Timestamp("2027-01-14"), pd.Timestamp("2027-01-15"))
    fed = got["fomc 2027-01-27"]
    assert (fed["entry"], fed["exit"], fed["sell_by"]) == (pd.Timestamp("2027-01-26"), pd.Timestamp("2027-01-27"),
                                                           13 * 60 + 59)
    end = got["monthend 2026-12-31"]                    # 4th-to-last session in, the month's last close out
    assert (end["entry"], end["exit"], end["sell_by"]) == (pd.Timestamp("2026-12-28"), pd.Timestamp("2026-12-31"),
                                                           15 * 60 + 59)
    assert got["monthend 2027-01-29"]["entry"] == pd.Timestamp("2027-01-26")
    assert len(got) == 7                                # + turn of the month 2026-12-31 (iteration 38)


def test_fed_day_entry_then_exit_once_each():
    st, out = run(["2027-01-26 15:05", "2027-01-26 15:35", "2027-01-26 15:47", "2027-01-27 10:05",
                   "2027-01-27 13:05", "2027-01-27 13:35"])
    assert [(o[3]["trade"], o[3]["step"]) for o in out.sent] == [("fomc 2027-01-27", "entry"),
                                                                ("fomc 2027-01-27", "exit")]
    title, body = out.sent[0][:2]
    assert title == "Fed day: BUY US 500 + US Tech 100 before the 16:00 close"
    assert "US 500 0.07 (about $476)" in body and "US Tech 100 0.019 (about $484)" in body   # $500 a leg
    assert "before 14:00 New York (20:00 Paris)" in body and "hedging mode" in body
    assert "about $16.52 at this size" in body                    # 1.72% of $960.50 held
    assert out.sent[1][0] == "Fed day: SELL US 500 + US Tech 100 before 14:00 New York"
    assert st["events_sent"]["fomc 2027-01-27"] == "exit"


def test_missed_entry_sends_no_exit():
    st, out = run(["2027-01-26 16:30", "2027-01-27 13:05"])
    assert out.sent == [] and st["events_sent"]["fomc 2027-01-27"] == "missed"


def test_late_exit_says_now():
    st, out = run(["2027-01-26 15:40", "2027-01-27 15:05"])
    assert out.sent[1][0] == "Fed day: SELL US 500 + US Tech 100 now (this reminder is late)"


def test_christmas_early_close_and_small_account():
    st, out = run(["2026-12-23 15:35", "2026-12-24 12:05", "2026-12-24 12:35"])
    assert [o[3]["step"] for o in out.sent] == ["entry", "exit"]
    title, body = out.sent[0][:2]
    assert title == "Pre-holiday: BUY US 500 + US Tech 100 + US Russell 2000 + US Wall Street 30 (Dow) before the 16:00 close"
    assert "hedging" not in body                                  # the exit is at the 13:00 early close
    assert out.sent[1][0] == "Pre-holiday: SELL US 500 + US Tech 100 + US Russell 2000 + US Wall Street 30 (Dow) before 13:00 New York"
    st, out = run(["2026-12-23 15:35", "2026-12-24 12:35"], usd=40.0)   # every leg below Capital.com's minimum
    assert [(o[0], o[3]["step"], o[4]) for o in out.sent] == [("Pre-holiday: no trade at your size", "too small", False)]
    assert out.sent[0][1].count(" skip ($10 is below the smallest trade") == 4 and "BUY" not in out.sent[0][1]
    assert st["events_sent"]["holiday 2026-12-25"] == "too small"   # no exit reminder for a position never opened


def test_fed_list_warning_once_and_rearms():
    st, out = run(["2027-11-30 10:05", "2027-12-01 10:05"])
    warn = [o for o in out.sent if o[2] == "event_warning"]
    assert len(warn) == 1 and "2028-01-26" in warn[0][1]
    st2, out2 = run(["2027-06-01 10:05"])
    assert not [o for o in out2.sent if o[2] == "event_warning"]


def test_wrapper_keeps_us_pass_running_when_events_fail():
    calls = []

    class A:
        @staticmethod
        def us100_pass(st, out, usd, feed, now_ny, ex=None, stop_k=0.0):
            calls.append(usd)

    def broken(*a):
        raise RuntimeError("boom")

    E.wrap_us_pass(A, {"us100_usd": 40.0}, pass_fn=broken)
    A.us100_pass({}, Out(), 40.0, None, pd.Timestamp("2027-01-26 15:35", tz=E.NY))
    assert calls == [40.0]
    A.FEED, done = object(), []                             # the run on time: its order is published first
    A.us100_pass = staticmethod(lambda *a: done.append("us100"))
    E.wrap_us_pass(A, {"us100_usd": 40.0}, pass_fn=lambda *a: done.append("events"))
    A.us100_pass({}, Out(), 40.0, None, pd.Timestamp("2027-01-26 15:35", tz=E.NY))
    assert done == ["us100"]


def test_summary_lists_event_alerts():
    from bestbot_core import daily_summary as S
    rec = [{"kind": "event", "title": "Fed day: BUY US 500 + US Tech 100 before the 16:00 close", "pushed": True}]
    title, body = S.compose({}, rec, pd.Timestamp("2027-01-26 21:20", tz="UTC"), [], True, 12)
    assert title == "BestBot is running: 1 alert today" and "Fed day / pre-holiday: Fed day: BUY" in body


def test_month_end_buys_only_the_lagging_index():
    month = closes(us500=-0.03, us100=-0.01, ief=0.005)          # US 500 trails IEF by 3.5%, US Tech 100 by 1.5%
    st, out = run(["2026-12-28 15:35", "2026-12-29 15:35", "2026-12-31 15:05", "2026-12-31 15:35"], month=month)
    ends = [o for o in out.sent if o[3].get("trade") == "monthend 2026-12-31"]
    assert [o[3]["step"] for o in ends] == ["entry", "exit"]
    title, body = ends[0][:2]
    assert title == "Month-end: BUY US 500 before the 16:00 close"
    assert "US 500 -3.5%, US Tech 100 -1.5%" in body and "1/2 each" in body and "hedging" not in body
    assert "US 500 0.07 (about $476)" in body and "iteration 34, NOT PROVEN" in body
    assert ends[1][0] == "Month-end: SELL US 500 before 16:00 New York"
    assert st["events_legs"]["monthend 2026-12-31"] == ["US500"]


def test_month_end_no_lag_no_alert_and_stale_data_retries():
    st, out = run(["2026-12-28 15:35"], month=closes(us500=0.01, us100=0.0, ief=0.0))
    assert out.sent == [] and st["events_sent"]["monthend 2026-12-31"] == "none"
    stale = closes(us500=-0.05, last="2026-12-23")                # no close for 24 December yet
    st, out = run(["2026-12-28 15:35"], month=stale)
    assert out.sent == [] and "monthend 2026-12-31" not in st["events_sent"]
    st, out = run(["2026-12-28 15:47"], st=st, month=closes(us500=-0.05))
    assert out.sent[0][0] == "Month-end: BUY US 500 before the 16:00 close"
    nan_ief = lambda: {**closes(us500=-0.05)(), "IEF": pd.Series([100.0, float("nan")], pd.DatetimeIndex(["2026-11-30", "2026-12-24"]))}
    st, out = run(["2026-12-28 15:35"], month=nan_ief)              # Yahoo's empty row: retry, never "no trade"
    assert out.sent == [] and "monthend 2026-12-31" not in st["events_sent"]


def test_turn_of_the_month_buys_the_last_session_and_sells_the_third():
    """Iteration 38 (2026-12-18): US 500 from the month's last close to the 3rd session's close, holidays skipped."""
    tom = [t for t in E.trades(pd.Timestamp("2026-12-01"), pd.Timestamp("2027-02-10")) if t["rule"] == "tom"]
    assert [(t["entry"].date().isoformat(), t["exit"].date().isoformat()) for t in tom] == [
        ("2026-11-30", "2026-12-03"), ("2026-12-31", "2027-01-06"), ("2027-01-29", "2027-02-03")]
    title, body, ok = E.entry_message(tom[1], 40.0, {"US500": 7300.0})
    assert not ok and title == "Turn of the month: no trade at your size"          # $40 < one 0.01 step ($73)
    title, body, ok = E.entry_message(tom[1], 200.0, {"US500": 7300.0})
    assert ok and "US 500 0.02" in body and "NOT PROVEN" in body and "6.4%" in body
