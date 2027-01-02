"""Faults found by the 2026-12-23 audit, each with the test that shows it (BESTBOT_AUDIT.md has the list). Every
broker call goes to the fake of test_safeguards.py; prices are the saved QQQ sessions."""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from bestbot_core import altcoins, brackets, daily_summary, decisions, intents, live
from bestbot_core import data_quality as DQ
from bot import alerts as A
from bot import capital_com as CC
from bot import p0 as P
from bot import variant_paper as VP
from phone import follower as F
from test_phone import NOW, Account, Reply, follower, intent, restore_halt_path  # noqa: F401 (fixture)


# =============================================================================== the hosted run, put together as live
class SavedFeed(P.ReplayFeed):
    def ready(self, s, date, bar):
        return True


class Out:
    def __init__(self):
        self.sent = []

    def send(self, title, body, kind, extra=None, push=True):
        self.sent.append((kind, title, push))


@pytest.fixture
def hosted(monkeypatch, tmp_path):
    """live.run() exactly as the workflow starts it, up to A.main: the passes it installed, run by the test."""
    keep, orig = dict(vars(A)), dict(live._ORIG)
    order, send = brackets.bracket_order, A.Alerts.send
    monkeypatch.setenv("BESTBOT_SCHEDULED", "1")
    monkeypatch.setattr(live, "RUNS", tmp_path / "runs.jsonl")
    monkeypatch.setattr(live, "STOP", tmp_path / "STOP")
    monkeypatch.setattr(intents, "FILE", tmp_path / "trades.json")
    monkeypatch.setattr(daily_summary, "enabled", lambda: False)
    monkeypatch.setattr(DQ, "coinbase_close", lambda product: lambda day: None)
    monkeypatch.setattr(A, "main", lambda argv: None)
    monkeypatch.setattr(A, "LATE", A.LATE)
    panel, _ = VP.load_panel()
    live.run(["--once"])
    yield {"feed": SavedFeed({"QQQ": panel}, pd.DatetimeIndex(panel.dates)),
           "intents": lambda: intents.load(tmp_path / "trades.json")}
    vars(A).update(keep)
    live._ORIG.clear()
    live._ORIG.update(orig)
    brackets.bracket_order, A.Alerts.send = order, send


def run_day(hosted, day, monkeypatch, until="16:10", st=None):
    """The hosted passes of one saved day, one every half hour plus 6 minutes, like GitHub's."""
    st, out = {} if st is None else st, Out()
    for t in pd.date_range(f"{day} 10:06", f"{day} {until}", freq="30min", tz="America/New_York"):
        monkeypatch.setattr(intents.pd.Timestamp, "now", staticmethod(lambda tz=None, t=t: t.tz_convert(tz)))
        A.us100_pass(st, out, 40.0, hosted["feed"], t, None, 1.0)
    return st, out


def test_ether_and_xrp_targets_reach_the_phone_in_the_real_hosted_run(hosted, monkeypatch):
    target = lambda coin, refresh=True: {"date": "2026-12-22", "share": 1.0, "close": 3000.0, "long": [], "short": [],
                                         "data": "test"}
    monkeypatch.setattr(altcoins, "coin_target", target)
    monkeypatch.setattr(altcoins, "coin_prices", lambda coin, refresh=True: (pd.DataFrame(
        {"close": [2990.0, 3000.0]}, index=pd.to_datetime(["2026-12-21", "2026-12-22"])), "test"))
    monkeypatch.setattr(A, "btc_target", lambda: (_ for _ in ()).throw(ValueError("no bitcoin data")))
    with pytest.raises(ValueError):                                 # bitcoin's bad data never holds up the coins
        A.btc_pass({}, Out(), 9.0, pd.Timestamp("2026-12-23 00:30", tz="UTC"), force=True)
    assert [i["market"] for i in hosted["intents"]()] == ["ETH-USD", "XRP-USD"]


def test_the_live_bracket_checks_are_in_the_decision_log_and_replay(hosted, monkeypatch):
    run_day(hosted, "2026-12-22", monkeypatch)                      # a real day: short at 12:30
    rows = [json.loads(x) for f in decisions.DIR.glob("*.jsonl") for x in f.read_text().splitlines()]
    checks = [r for r in rows if r["market"] == "us100" and "check_bar" in r]
    assert len(checks) == len(P.CHECKS)
    assert [r["intended"] for r in checks][5:7] == [-1, -1]
    for r in checks:
        assert decisions.replay(r) == r["intended"], r["id"]


def test_a_day_with_an_entry_always_ends_with_a_close_order(hosted, monkeypatch):
    """The model can reach its stop on QQQ while the real position, filled minutes later on another instrument, did
    not. The hosted bot then thought it was flat and never sent the end-of-day close."""
    st, out = {}, Out()
    run_day(hosted, "2026-12-22", monkeypatch, until="13:10", st=st)
    assert st["us_pos"] == -1
    st.update(us_pos=0, us_entry_bar=None, us_entry_sigma=None)     # the model's stop was hit
    hosted["feed"].panel_flat = True
    monkeypatch.setattr(brackets.US100Bracket, "check", lambda self, d, k: (0, 0, {"exit": None, "sigma": 0.01}))
    run_day(hosted, "2026-12-22", monkeypatch, st=st)
    us = [i for i in hosted["intents"]() if i["market"] == "us100"]
    assert [i["target"] for i in us] == [-1.0, 0.0]                 # once, not at every later run


def test_an_entry_says_when_it_must_be_closed(hosted, monkeypatch):
    run_day(hosted, "2026-12-22", monkeypatch, until="13:10")
    e = hosted["intents"]()[-1]
    by = pd.Timestamp(e["close_by"]).tz_convert("America/New_York")
    assert e["target"] == -1 and (by.hour, by.minute) == (15, 31) and "data_utc" in e


# =============================================================================== the phone
def test_the_phone_closes_its_own_trade_when_no_close_order_comes(tmp_path):
    """GitHub down from the entry to the end of the day: the 5:1 position used to stay open overnight."""
    f, broker, sent = follower(tmp_path, [intent(close_by=(NOW + timedelta(hours=5)).isoformat())])
    f.step()
    broker.held = [("US100", "D1", "BUY", 0.001), ("US100", "YOURS", "BUY", 0.002)]
    f.http.get = lambda *a, **k: (_ for _ in ()).throw(ConnectionError("GitHub is down"))
    with pytest.raises(ConnectionError):
        f.step()
    assert broker.closed == []                                      # not due yet
    f2 = F.Follower(tmp_path / "home", {}, live=False, notify=lambda t, b: sent.append((t, b)), http=f.http, api=broker,
                    clock=lambda: NOW + timedelta(hours=5, minutes=1))      # after a restart of the app too
    for _ in range(2):
        with pytest.raises(ConnectionError):
            f2.step()
        broker.held = [h for h in broker.held if h[1] not in broker.closed]
    assert broker.closed == ["D1"]                                  # its own deal, once; yours stays


def ours():
    """What Capital.com shows of the entry of intent(): created now, with its own stop-loss and take-profit distances."""
    return {"createdDateUTC": datetime.now(timezone.utc).isoformat()[:23], "level": 25001.0, "stopLevel": 24876.0,
            "profitLevel": 25376.0}


def test_a_trade_whose_answer_was_lost_is_closed_at_the_end_of_the_day_too(tmp_path):
    class Lost(Account):
        def open_position(self, *a, **k):
            super().open_position(*a, **k)
            self.held = [("US100", "D1", "BUY", 0.001, ours())]
            raise TimeoutError("read timed out")
    f, broker, _ = follower(tmp_path, [intent(close_by=(NOW + timedelta(hours=5)).isoformat())], broker=Lost())
    f.step()
    flag = tmp_path / "home" / "capital" / "UNCONFIRMED"
    st = json.loads(flag.read_text())
    flag.write_text(json.dumps({**st, "server_utc": st["utc"], "utc": (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()}))
    f.clock = lambda: NOW + timedelta(hours=5, minutes=1)
    f.step()
    assert broker.closed == ["D1"] and len(broker.opened) == 1 and not (tmp_path / "home" / "open_trade.json").exists()


def test_a_coin_order_without_an_answer_is_never_sent_again_for_that_signal(tmp_path):
    class Lost(Account):
        lost = 0

        def open_position(self, *a, **k):
            if not self.lost:
                self.lost = 1
                raise TimeoutError("read timed out")
            return super().open_position(*a, **k)
    f, broker, _ = follower(tmp_path, [intent("bitcoin", 5 / 9)], broker=Lost())
    with pytest.raises(F.StillOpen):
        f.step()
    flag = tmp_path / "home" / "capital" / "UNCONFIRMED"
    st = json.loads(flag.read_text())
    flag.write_text(json.dumps({**st, "server_utc": st["utc"], "utc": (datetime.now(timezone.utc) - timedelta(minutes=26)).isoformat()}))
    f.step()
    f.step()
    assert broker.opened == [] and len(f.done) == 1                   # 26 minutes prove nothing (2027-01-02)
    f.http.intents = [intent("bitcoin", 5 / 9, minutes_ago=0)]
    f.http.get = lambda *a, _g=f.http.get, **k: _g(*a, **{**k, "headers": {}})      # not a 304
    f.step()
    assert len(broker.opened) == 1                                  # the next signal is a new decision


def test_an_exit_that_did_not_close_is_tried_again(tmp_path):
    class Refuses(Account):
        def close_position(self, deal_id):
            self.closed.append(deal_id)
            return {"dealStatus": "REJECTED", "dealId": deal_id, "level": None}
    held = Refuses(held=[("US100", "D7", "BUY", 0.001)])
    f, broker, sent = follower(tmp_path, [intent(target=0)], broker=held)
    with pytest.raises(F.StillOpen):
        f.step()
    assert f.done == []
    broker.held = []                                                # closed at last (the stop, or you)
    f.step()
    assert len(f.done) == 1 and broker.closed == ["D7"]


@pytest.mark.parametrize("booked", [True, False])
def test_a_lost_answer_is_settled_by_reading_the_account(tmp_path, booked):
    """A timeout used to block every order, exits included, until a file was deleted. On Android nobody can."""
    class Lost(Account):
        def open_position(self, *a, **k):
            super().open_position(*a, **k)
            if booked:
                self.held = [("US100", "D1", "BUY", 0.001, ours())]
            raise TimeoutError("read timed out")
    f, broker, sent = follower(tmp_path, [intent()], broker=Lost())
    f.step()
    flag = tmp_path / "home" / "capital" / "UNCONFIRMED"
    assert flag.exists() and len(broker.opened) == 1
    assert "UNCONFIRMED" in f.ex._check()                           # still blocked: too early to tell
    st = json.loads(flag.read_text())
    flag.write_text(json.dumps({**st, "server_utc": st["utc"], "utc": (datetime.now(timezone.utc) - timedelta(minutes=2 if booked else 26)).isoformat()}))
    assert f.ex._check() is None and not flag.exists()
    assert ("was placed" if booked else "can't be found") in sent[-1][1]
    f.step()
    assert len(broker.opened) == 1                                  # the entry is never sent a second time


def test_an_order_that_cannot_be_identified_blocks_for_25_minutes_and_is_not_taken_for_yours(tmp_path):
    f, broker, sent = follower(tmp_path, [])
    flag = tmp_path / "home" / "capital" / "UNCONFIRMED"
    flag.parent.mkdir(parents=True, exist_ok=True)
    st = {"epic": "US100", "action": "OPEN", "direction": "BUY", "size": 0.001, "deals": [], "stop_pts": 125.0, "tp_pts": 375.0}
    now, settled = datetime.now(timezone.utc), []
    f.ex.on_settled = lambda epic, deal: settled.append(deal)
    at = lambda s, **k: {**ours(), "createdDateUTC": (now + timedelta(seconds=s)).isoformat()[:23], **k}
    for way, size, more in (("SELL", 0.001, at(1)), ("BUY", 0.003, at(1)), ("BUY", 0.001, {}), ("BUY", 0.001, at(300)),
                            ("BUY", 0.001, at(5, stopLevel=None)), ("BUY", 0.001, at(5, stopLevel=24800.0))):      # yours
        broker.held = [("US100", "X", way, size, more)]
        flag.write_text(json.dumps({**st, "server_utc": now.isoformat(), "utc": (now - timedelta(minutes=20)).isoformat()}))
        assert "UNCONFIRMED" in f.ex._check() and settled == []
        flag.write_text(json.dumps({**st, "server_utc": now.isoformat(), "utc": (now - timedelta(minutes=26)).isoformat()}))
        assert f.ex._check() is None and settled == [] and "can't be found" in sent[-1][1]
    broker.held = [("US100", "X", "BUY", 0.001, at(5))]
    f.ex.find_lost()                                                # it shows up late: recorded, once
    f.ex.find_lost()
    assert settled == ["X"] and "after all" in sent[-1][0]
    flag.write_text(json.dumps({"utc": now.isoformat(), "epic": "US100", "action": "OPEN"}))     # a file of an older version
    assert "UNCONFIRMED" in f.ex._check()


def test_two_opposite_trades_of_one_size_are_both_closed_by_an_exit(tmp_path):
    f, broker, _ = follower(tmp_path, [intent(target=0)], broker=Account(held=[("US100", "A", "BUY", 0.001), ("US100", "B", "SELL", 0.001)]))
    f.step()                                                        # 0 together: they stayed open, with an error each look
    assert sorted(broker.closed) == ["A", "B"] and len(f.done) == 1


def test_the_app_killed_in_the_middle_of_an_order_leaves_the_flag(tmp_path):
    class Killed(BaseException):
        pass

    class Dies(Account):
        def open_position(self, *a, **k):
            raise Killed
    f, broker, _ = follower(tmp_path, [intent()], broker=Dies())
    with pytest.raises(Killed):
        f.step()
    assert (tmp_path / "home" / "capital" / "UNCONFIRMED").exists()


def test_a_wrong_phone_clock_does_not_change_a_signals_age(tmp_path):
    from email.utils import format_datetime
    f, broker, sent = follower(tmp_path, [intent(minutes_ago=40)])
    f.clock = lambda: NOW - timedelta(minutes=30)                   # 30 minutes behind: the entry looks 10 minutes old
    get = f.http.get

    def dated(url, headers=None, timeout=None):
        r = get(url, headers, timeout)
        r.headers = {**r.headers, "Date": format_datetime(NOW, usegmt=True)}
        return r
    f.http.get = dated
    f.step()
    assert broker.opened == [] and "too old" in sent[-1][1]


def test_a_signal_from_the_future_is_not_traded(tmp_path):
    f, broker, _ = follower(tmp_path, [intent(minutes_ago=-10)])
    with pytest.raises(RuntimeError, match="future"):
        f.step()
    assert broker.opened == [] and f.done == []


def test_new_risk_waits_until_the_halt_was_read_but_exits_do_not(tmp_path):
    f, broker, _ = follower(tmp_path, [intent()])
    get = f.http.get
    f.http.get = lambda url, headers=None, timeout=None: (Reply(500, "") if url == F.HALT else get(url, headers, timeout))
    with pytest.raises(RuntimeError, match="halt"):
        f.step()
    assert broker.opened == []
    f, broker, _ = follower(tmp_path / "x", [intent(target=0)], broker=Account(held=[("US100", "D1", "BUY", 0.001)]))
    get2 = f.http.get

    def down(url, headers=None, timeout=None):
        if url == F.HALT:
            raise ConnectionError("down")
        return get2(url, headers, timeout)
    f.http.get = down
    f.step()
    assert broker.closed == ["D1"]


def test_the_days_loss_counts_from_the_first_look_not_the_first_order(tmp_path):
    f, broker, _ = follower(tmp_path, [])
    f.step()                                                        # no order yet: only a look
    assert (tmp_path / "home" / "capital" / "day.json").exists()


def test_a_damaged_list_of_handled_orders_does_not_stop_the_app(tmp_path):
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "done.json").write_text('["us100 2026-')
    f, broker, _ = follower(tmp_path, [intent()])
    f.step()
    assert len(broker.opened) == 1


def test_the_phone_stays_under_githubs_hourly_limit():
    """60 requests an hour without a login, and GitHub only exempts unchanged answers for logged-in callers."""
    for hour in range(24):
        t, n = datetime(2026, 12, 16, hour, tzinfo=timezone.utc), 0
        end = t + timedelta(hours=1)
        while t < end:
            t, n = t + timedelta(seconds=F.interval(t)), n + 1
        assert n <= 55, hour
    for m, s in ((0, 6), (30, 6), (1, 15), (31, 15), (6, 40), (37, 40)):        # quick when an order can appear
        assert F.interval(datetime(2026, 12, 16, 15, m, tzinfo=timezone.utc)) == s


def test_every_order_row_names_its_signal(tmp_path):
    f, broker, _ = follower(tmp_path, [intent()])
    f.step()
    row = json.loads((tmp_path / "home" / "orders.jsonl").read_text().splitlines()[-1])
    it = f.intents[0]
    assert row["signal_id"] == it["id"] and row["signal_due_utc"] == it["due"] and row["signal_seen_utc"]
    assert row["signal_published_utc"] == it["utc"] and row["result_type"] == "broker-demo"


# =============================================================================== the executor
def test_an_old_quote_opens_nothing_and_still_closes(tmp_path):
    rules = {"minDealSize": {"value": 0.001}, "minSizeIncrement": {"value": 0.001}, "_bid": 24999.0, "_offer": 25001.0,
             "_lotSize": 1.0, "_quote_age_s": 600.0}
    cfg = {**CC.DEFAULTS, "auto_trade": True, "epics": {"us100": "US100"}}
    ex = CC.Executor(Account(), cfg, state_dir=tmp_path, order_log=tmp_path / "o.jsonl")
    with pytest.raises(CC.CapitalError, match="old"):
        ex.target("t", "US100", 0.001, 25000.0, rules, "r", stop_frac=0.005)
    held = Account(held=[("US100", "D1", "SELL", 0.001)])
    ex = CC.Executor(held, cfg, state_dir=tmp_path, order_log=tmp_path / "o.jsonl")
    ex.target("t", "US100", 0.001, 25000.0, rules, "r", stop_frac=0.005)        # a reversal: only the close goes out
    assert held.closed == ["D1"] and held.opened == []


@pytest.mark.parametrize("snap,age", [
    ({"updateTimeUTC": "2026-12-23T14:55:00.500"}, 299.5), ({"updateTime": "2026-12-23T17:59:58.000"}, 2.0),
    ({"updateTime": "2026-12-23T17:50:00.000"}, 600.0), ({"delayTime": 15}, 900.0), ({}, None)])
def test_quote_age(snap, age):
    """Capital.com's docs don't give updateTime's time zone, so whole hours are ignored for it."""
    server = datetime(2026, 12, 23, 15, 0, tzinfo=timezone.utc)
    assert CC.quote_age(snap, server) == (None if age is None else pytest.approx(age))


def test_the_on_time_run_publishes_the_order_seconds_after_the_half_hour(hosted, monkeypatch):
    """From the wait to state/trades.json, with the passes live.run installed: 22 December's real 12:30 short, which
    the hosted bot published 369 seconds after the half hour."""
    from argparse import Namespace

    from bestbot_core import on_time
    from test_on_time import DAY, K, Clock, live_feed
    c = Clock(-200)
    monkeypatch.setattr(pd.Timestamp, "now", staticmethod(lambda tz=None: c.t.tz_convert(tz)))
    st = {"us_day": "2026-12-22", "us_done": [P.check_time(k) for k in P.CHECKS[:5]], "us_pos": 0,
          "us_close_sent": False, "us_info_sent": True}
    monkeypatch.setattr(A, "load_state", lambda: st)
    monkeypatch.setattr(A, "save_state", lambda s: None)
    assert on_time.prepare(A, live_feed(c), c.now, c.sleep, lambda: 0.0)
    A.loop(Namespace(once=True, btc_usd=9.0, us100_usd=40.0, stop_k=1.0), st, Out(), A.FEED, None)
    (i,) = hosted["intents"]()
    due, sent, data = (pd.Timestamp(i[x]) for x in ("due", "utc", "data_utc"))
    assert i["target"] == -1 and due == on_time.due_time(DAY, K) and i["leverage"] == 5
    assert 3 <= (data - due).total_seconds() < 10 and st["us_done"][-1] == "12:30"
    A.loop(Namespace(once=True, btc_usd=9.0, us100_usd=40.0, stop_k=1.0), st, Out(), A.FEED, None)   # the :35 run
    assert len(hosted["intents"]()) == 1


# =============================================================================== what really happened to an order
class Answers:
    """Capital.com at the HTTP level: a login, then the given answers to orders and their confirmations."""
    def __init__(self, order=(200, {"dealReference": "o_1"}), confirm=None, login=200):
        self.order, self.confirm, self.login, self.sent = order, confirm, login, 0

    def reply(self, status, body):
        r = type("R", (), {})()
        r.status_code, r.text, r.content, r.headers = status, json.dumps(body), b"x", {"CST": "a", "X-SECURITY-TOKEN": "b"}
        r.json = lambda: body
        return r

    def post(self, *a, **k):
        return self.reply(self.login, {})

    def request(self, method, url, **k):
        if "/confirms/" in url:
            return self.reply(200, self.confirm)
        if method == "GET":
            return self.reply(200, {"positions": [], "accounts": [{"preferred": True, "balance": {"balance": 100}}],
                                    "snapshot": {"bid": 42990.0, "offer": 43010.0}})
        self.sent += 1
        return self.reply(*self.order)


def real_client(tmp_path, monkeypatch, env="demo", **answers):
    monkeypatch.setattr(CC.CapitalCom, "MIN_GAP", 0)
    monkeypatch.setattr(CC, "PORTFOLIO_HALT", tmp_path / "none.json")
    http, alerts = Answers(**answers), []
    api = CC.CapitalCom(env, env=dict.fromkeys(CC.CRED_ENV, "x"), session=http)
    ex = CC.Executor(api, {**CC.DEFAULTS, "auto_trade": True, "epics": {"bitcoin": "BTCUSD", "us100": "US100"}},
                     state_dir=tmp_path / "s", order_log=tmp_path / "o.jsonl", alert=lambda t, b: alerts.append((t, b)))
    rules = {"minDealSize": {"value": 0.0001}, "minSizeIncrement": {"value": 0.0001}, "_bid": 42990.0, "_offer": 43010.0}
    go = lambda: ex.target("Bitcoin trend", "BTCUSD", 0.0005, 43000.0, rules, "test")
    row = lambda: json.loads((tmp_path / "o.jsonl").read_text().splitlines()[-1])
    return go, http, alerts, row, tmp_path / "s" / "UNCONFIRMED"


@pytest.mark.parametrize("env,confirm,state,title", [
    ("demo", {"dealStatus": "ACCEPTED", "level": 43010.0, "size": 0.0005}, "filled",
     "BestBot bought 0.0005 BTCUSD (demo, not real money)"),
    ("live", {"dealStatus": "ACCEPTED", "level": 43010.0}, "filled", "BestBot bought 0.0005 BTCUSD (real money)"),
    ("live", {"dealStatus": "ACCEPTED", "level": 43010.0, "size": 0.0002}, "partly filled",
     "BestBot order PARTLY FILLED: OPEN BUY 0.0005 BTCUSD (real money)"),
    ("live", {"dealStatus": "ACCEPTED"}, "accepted", "BestBot order ACCEPTED: OPEN BUY 0.0005 BTCUSD (real money)"),
    ("live", {"dealStatus": "REJECTED", "rejectReason": "RISK_CHECK"}, "rejected",
     "BestBot order REJECTED: OPEN BUY 0.0005 BTCUSD (real money)")])
def test_bought_is_only_said_of_a_confirmed_fill_and_demo_is_always_named(tmp_path, monkeypatch, env, confirm, state, title):
    go, http, alerts, row, flag = real_client(tmp_path, monkeypatch, env, confirm=confirm)
    go()
    assert row()["state"] == state and alerts[-1][0] == title and not flag.exists() and http.sent == 1
    assert state != "rejected" or "RISK_CHECK" in alerts[-1][1]


def test_an_order_capital_com_refuses_blocks_nothing(tmp_path, monkeypatch):
    """It used to count as an unknown outcome and blocked every order, exits included."""
    go, http, alerts, row, flag = real_client(tmp_path, monkeypatch, order=(400, {"errorCode": "error.invalid.size"}))
    assert go() == [] and row()["state"] == "refused" and not flag.exists()
    assert "REFUSED" in alerts[-1][0] and "error.invalid.size" in alerts[-1][1]


@pytest.mark.parametrize("status", [500, 502, 408])
def test_a_server_error_stays_unknown(tmp_path, monkeypatch, status):
    go, http, alerts, row, flag = real_client(tmp_path, monkeypatch, order=(status, {}))
    assert go() == [] and row()["state"] == "unknown" and flag.exists() and "unknown" in alerts[-1][0]


def test_too_many_requests_is_sent_again_on_the_next_look(tmp_path, monkeypatch):
    go, http, alerts, row, flag = real_client(tmp_path, monkeypatch, order=(429, {}))
    with pytest.raises(CC.OrderRefused):
        go()
    assert not flag.exists() and alerts == []
    http.order, http.confirm = (200, {"dealReference": "o_1"}), {"dealStatus": "ACCEPTED", "level": 43010.0}
    go()
    assert row()["state"] == "filled"


def test_a_lost_close_beside_an_unanswered_order_leaves_that_orders_record(tmp_path):
    """It left a second file that nothing read, and told you to delete it (found 24 December 2026)."""
    class Lost(Account):
        def close_position(self, deal_id):
            raise TimeoutError("read timed out")
    f, broker, sent = follower(tmp_path, [], broker=Lost(held=[("US100", "D7", "BUY", 0.001)]))
    folder = tmp_path / "home" / "capital"
    folder.mkdir(parents=True, exist_ok=True)
    record = json.dumps({"utc": datetime.now(timezone.utc).isoformat(), "epic": "BTCUSD", "action": "OPEN", "direction": "BUY",
                         "size": 0.0001, "deal_id": None, "deals": []})
    (folder / "UNCONFIRMED").write_text(record)
    assert not f.ex.close_deal("t", "US100", "D7", "end of day")
    assert (folder / "UNCONFIRMED").read_text() == record and not (folder / "UNCONFIRMED_CLOSE").exists()
    assert sent[-1][0] == "BestBot: close not confirmed"
