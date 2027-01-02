"""BestBot's whole order path over a real connection to a stand-in server (tests/fake_capital.py), with failures."""
import json
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from bot import capital_com as CC
from bot import live_ready as R
from tests.fake_capital import Fake
from tests.test_live_ready import PLAN
from tests.test_phone import NOW, F, GitHub, intent


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setattr(CC, "PORTFOLIO_HALT", tmp_path / "halt.json")
    f = Fake()
    yield f
    f.server.shutdown()


def session(fake, tmp_path, monkeypatch):
    def later(_):                                                   # instead of waiting a minute
        flag = tmp_path / "state" / "UNCONFIRMED"
        st = json.loads(flag.read_text())
        flag.write_text(json.dumps({**st, "utc": (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()}))
    return R.demo_session(fake.client, CC.load_config(CC.LIVE_CONFIG), PLAN, tmp_path, wait=later)


def test_the_demo_test_passes_every_step_and_leaves_nothing_open(fake, tmp_path, monkeypatch):
    rows = session(fake, tmp_path, monkeypatch)
    assert [x for x in rows if x["ok"] is not True] == [] and len(rows) == 15
    assert fake.positions == {} and all(o["size"] <= 0.001 for o in map(json.loads, (tmp_path / "orders.jsonl").read_text()
                                                                       .splitlines()) if "size" in o)


def test_the_demo_test_says_what_failed(fake, tmp_path, monkeypatch):
    fake.reject, fake.closed_markets = {"BTCUSD"}, {"US100"}
    rows = {x["step"]: x["ok"] for x in session(fake, tmp_path, monkeypatch)}
    assert rows["readiness"] is False and rows["US100 order"] is None and rows["BTCUSD order"] is False


def test_the_demo_test_refuses_the_real_server(fake, tmp_path):
    api = fake.client()
    api.env_name = "live"
    with pytest.raises(SystemExit):
        R.demo_session(lambda: api, CC.load_config(CC.LIVE_CONFIG), PLAN, tmp_path)
    assert fake.calls == []


# =============================================================================== the phone app over the same connection
def phone(fake, tmp_path, orders, clock=NOW):
    sent = []
    f = F.Follower(tmp_path / "home", {}, live=False, notify=lambda t, b: sent.append((t, b)), http=GitHub(orders),
                   api=fake.client(), clock=lambda: clock)
    return f, sent


def looks(f, tmp_path, n=5):
    """n looks as the app takes them, errors included; a minute passes between two of them."""
    errors = []
    for _ in range(n):
        try:
            f.step()
        except Exception as e:                                      # noqa: BLE001 (run() does the same)
            errors.append(type(e).__name__)
        flag = tmp_path / "home" / "capital" / "UNCONFIRMED"
        if flag.exists():
            st = json.loads(flag.read_text())
            flag.write_text(json.dumps({**st, "utc": (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()}))
    return errors


@pytest.mark.parametrize("fault", [("POST", "/positions", "drop"), ("GET", "/confirms/", 500), ("GET", "/confirms/", "lost"),
                                   ("GET", "/positions", "lost"), ("GET", "/markets/", 503), ("GET", "/accounts", "lost"),
                                   ("POST", "/session", "lost"), ("GET", "/history/activity", "lost"),
                                   ("POST", "/positions", 429), ("GET", "/history/activity", 401)])
def test_an_entry_survives_one_failure_anywhere_and_is_placed_once(fake, tmp_path, fault):
    fake.faults = [fault]
    f, sent = phone(fake, tmp_path, [intent()])
    looks(f, tmp_path)
    assert not fake.faults and len(fake.positions) == 1 and sum(c[0] == "POST" for c in fake.orders()) == (2 if fault[2] == 429 else 1)
    assert next(iter(fake.positions.values()))["position"]["stopLevel"]


@pytest.mark.parametrize("fault,entries", [("lost", 0), (500, 0)])
def test_an_entry_that_never_arrived_is_not_sent_late(fake, tmp_path, fault, entries):
    fake.faults = [("POST", "/positions", fault)]
    f, sent = phone(fake, tmp_path, [intent()])
    looks(f, tmp_path)
    assert len(fake.positions) == entries and len(fake.orders()) == 1 and "unknown" in " ".join(t for t, _ in sent)


@pytest.mark.parametrize("fault", [("DELETE", "/positions", "drop"), ("DELETE", "/positions", "lost"), ("DELETE", "/positions", 500),
                                   ("GET", "/confirms/", "lost"), ("GET", "/positions", "lost"), ("GET", "/markets/", 503),
                                   ("DELETE", "/positions", 429), ("POST", "/session", 500)])
def test_an_exit_survives_one_failure_anywhere(fake, tmp_path, fault):
    f, _ = phone(fake, tmp_path, [intent()])
    looks(f, tmp_path, 1)
    assert len(fake.positions) == 1
    fake.faults, fake.token = [fault], None                         # the login expired too
    f, _ = phone(fake, tmp_path, [intent(), intent(target=0, minutes_ago=0)])       # and the app was restarted
    looks(f, tmp_path)
    assert fake.positions == {} and not fake.faults


def test_ether_and_xrp_reach_the_broker_and_an_outage_of_github_does_not_stop_the_close(fake, tmp_path):
    fake.equity = 100.0
    f, _ = phone(fake, tmp_path, [intent("ETH-USD", 1.0, usd=7.5), intent("XRP-USD", 1.0, usd=7.5),
                                  intent(close_by=(NOW + timedelta(hours=5)).isoformat())])
    looks(f, tmp_path, 1)
    assert {p["epic"] for p in fake.positions.values()} == {"ETHUSD", "XRPUSD", "US100"}
    f, _ = phone(fake, tmp_path, [], clock=NOW + timedelta(hours=5, minutes=1))
    f.http.get = lambda *a, **k: (_ for _ in ()).throw(ConnectionError("GitHub is down"))
    looks(f, tmp_path, 1)
    assert {p["epic"] for p in fake.positions.values()} == {"ETHUSD", "XRPUSD"}


def test_half_a_fill_is_called_half_a_fill(fake, tmp_path):
    fake.halve = True
    f, sent = phone(fake, tmp_path, [intent()])
    looks(f, tmp_path, 2)
    assert "PARTLY FILLED" in sent[0][0] and "0.0005 of 0.001" in sent[0][1] and len(fake.positions) == 1


# =============================================================================== what the separate check found (2026-12-23)
def test_a_coin_that_cannot_be_traded_does_not_hold_up_the_us100_exit(fake, tmp_path):
    f, _ = phone(fake, tmp_path, [intent()])
    looks(f, tmp_path, 1)
    fake.closed_markets = {"BTCUSD"}
    f, _ = phone(fake, tmp_path, [intent("bitcoin", 0.5), intent(target=0, minutes_ago=0)])
    assert looks(f, tmp_path, 1) == ["NotTradeable"] and fake.positions == {}      # the coin's error is still told


def test_an_unanswered_order_that_filled_partly_is_settled(fake, tmp_path):
    fake.halve, fake.faults = True, [("POST", "/positions", "drop")]
    f, _ = phone(fake, tmp_path, [intent()])
    looks(f, tmp_path, 3)
    assert not (tmp_path / "home" / "capital" / "UNCONFIRMED").exists() and len(fake.positions) == 1


def test_an_order_still_unknown_does_not_block_closing_another_position(fake, tmp_path):
    f, _ = phone(fake, tmp_path, [intent()])
    looks(f, tmp_path, 1)
    flag = tmp_path / "home" / "capital" / "UNCONFIRMED"
    flag.write_text(json.dumps({"utc": datetime.now(timezone.utc).isoformat(), "epic": "XRPUSD", "action": "OPEN",
                                "direction": "BUY", "size": 2, "deals": []}))
    f, _ = phone(fake, tmp_path, [intent(target=0, minutes_ago=0)])
    f.step()
    assert fake.positions == {} and json.loads(flag.read_text())["epic"] == "XRPUSD"      # its own record is kept


def test_a_second_signal_keeps_the_first_deal_for_the_end_of_day_close(fake, tmp_path):
    by = (NOW + timedelta(hours=5)).isoformat()
    f, _ = phone(fake, tmp_path, [intent(close_by=by)])
    looks(f, tmp_path, 1)
    fake.activity.clear()
    f, _ = phone(fake, tmp_path, [intent(close_by=by), intent(minutes_ago=0, close_by=by)])
    looks(f, tmp_path, 1)
    assert len(json.loads((tmp_path / "home" / "open_trade.json").read_text())["deals"]) == 1
    f, _ = phone(fake, tmp_path, [], clock=NOW + timedelta(hours=5, minutes=1))
    fake.halve_close = True                                         # and the close fills in two parts
    assert looks(f, tmp_path, 1) == ["StillOpen"] and len(fake.positions) == 1
    assert looks(f, tmp_path, 1) == [] and fake.positions == {}


def test_one_lost_price_just_before_sending_does_not_lose_the_entry(fake, tmp_path):
    f, _ = phone(fake, tmp_path, [intent()])
    real, answers = f.ex.quote, [None, None]
    f.ex.quote = lambda epic: answers.pop() if answers else real(epic)
    assert looks(f, tmp_path, 2) == ["CapitalError"] and len(fake.positions) == 1


@pytest.mark.parametrize("late", [0, 0.5])
def test_two_devices_in_the_same_second_leave_one_position(fake, tmp_path, monkeypatch, late):
    fake.late = late                                                # the account shows a fill this many seconds later
    gate, real = threading.Barrier(2), CC.Executor.holdings

    def together(self, epic):                                       # both read the account before either order shows
        got = real(self, epic)
        if not getattr(self, "met", False):
            self.met = True
            gate.wait(5)
        return got
    monkeypatch.setattr(CC.Executor, "holdings", together)
    two = [phone(fake, tmp_path / x, [intent()])[0] for x in ("phone", "pc")]
    ts = [threading.Thread(target=looks, args=(f, tmp_path / x, 1)) for f, x in zip(two, ("phone", "pc"))]
    [t.start() for t in ts], [t.join() for t in ts]
    time.sleep(late)
    [looks(f, tmp_path / x, 2) for f, x in zip(two, ("phone", "pc"))]
    assert list(fake.positions) == ["D1"] and any(c[0] == "DELETE" for c in fake.calls)       # the later one closed itself


# =============================================================================== Yahoo's missing close (22 Dec 2026)
@pytest.mark.parametrize("row", [float("nan"), None])
def test_a_missing_daily_close_is_read_from_that_sessions_minutes(row):
    import numpy as np
    import pandas as pd
    from bot import p0 as P
    days = pd.DatetimeIndex(["2026-12-18", "2026-12-21"] + (["2026-12-22"] if row is not None else []))
    daily = pd.DataFrame({"Close": [677.9, 677.99] + ([row] if row is not None else [])}, index=days)
    minutes = np.full((P.N, 4), 669.17)
    feed = P.YahooMinuteFeed(source=lambda s, d: minutes)
    feed._yf = type("Y", (), {"download": staticmethod(lambda *a, **k: daily)})
    assert feed.prev_close("QQQ", pd.Timestamp("2026-12-23")) == 669.17
    minutes[-60:] = float("nan")                                    # that session isn't complete either: no guess
    feed._cache.clear()
    with pytest.raises(P.FeedError):
        feed.prev_close("QQQ", pd.Timestamp("2026-12-23"))


# =============================================================================== an order without an answer (2027-01-02)
def aged(tmp_path, minutes):
    flag = tmp_path / "home" / "capital" / "UNCONFIRMED"
    st = json.loads(flag.read_text())
    flag.write_text(json.dumps({**st, "utc": (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()}))


def look(f):
    try:
        f.step()
    except Exception:                                               # noqa: BLE001 (run() does the same)
        pass


@pytest.mark.parametrize("market,target", [("us100", 1), ("bitcoin", 1)])
def test_an_unanswered_order_is_sent_once_however_long_it_stays_unknown(fake, tmp_path, market, target):
    """ChatGPT's case: sent again at 26 minutes. Each look is a restarted app."""
    fake.equity, fake.faults = 100.0, [("POST", "/positions", "lost")]
    order = [intent(market, target)]
    look(phone(fake, tmp_path, order)[0])
    for minutes in (2, 24, 26):
        aged(tmp_path, minutes)
        look(phone(fake, tmp_path, order)[0])
    for _ in range(3):
        look(phone(fake, tmp_path, order)[0])
    assert len(fake.orders()) == 1 and not (tmp_path / "home" / "capital" / "UNCONFIRMED").exists()


def test_a_trade_opened_by_hand_after_a_timeout_is_not_taken_for_the_bots(fake, tmp_path):
    fake.faults = [("POST", "/positions", "lost")]
    by = (NOW + timedelta(hours=5)).isoformat()
    look(phone(fake, tmp_path, [intent(close_by=by)])[0])
    fake.open({"epic": "US100", "direction": "BUY", "size": 0.001})     # yours, seconds later: same side, same size
    for minutes in (2, 26):
        aged(tmp_path, minutes)
        look(phone(fake, tmp_path, [], clock=NOW + timedelta(hours=5, minutes=1))[0])      # the close without GitHub
    assert len(fake.positions) == 1 and [c for c in fake.orders() if c[0] == "DELETE"] == []


@pytest.mark.parametrize("status", ["ACCEPTED", "REJECTED"])
def test_an_order_whose_reference_came_back_is_settled_by_it(fake, tmp_path, status):
    if status == "REJECTED":
        fake.reject = {"US100"}
    fake.faults = [("GET", "/confirms/", 500)]
    f, sent = phone(fake, tmp_path, [intent()])
    look(f)
    fake.late = 3600                                                # its positions don't show it: the reference does
    aged(tmp_path, 2)
    look(f)
    assert not (tmp_path / "home" / "capital" / "UNCONFIRMED").exists() and len([c for c in fake.orders() if c[0] == "POST"]) == 1
    assert ("was placed" if status == "ACCEPTED" else "was refused") in " ".join(b for _, b in sent)
    assert bool(f.ex.order_log.read_text().count('"placed": true')) == (status == "ACCEPTED")


def test_an_order_that_shows_up_while_the_next_look_sizes_it_is_not_sent_again(fake, tmp_path):
    fake.equity, fake.faults = 100.0, [("POST", "/positions", "drop")]
    f, _ = phone(fake, tmp_path, [intent("bitcoin", 1)])
    fake.late = 3600
    look(f)
    fake.activity.clear()                                           # the history is behind as well
    aged(tmp_path, 2)
    real = f.ex._check

    def shows(closing=False):                                       # after target() read the positions
        fake.late = 0
        return real(closing)
    f.ex._check = shows
    look(f), look(f)
    assert len([c for c in fake.orders() if c[0] == "POST"]) == 1 and len(f.done) == 1
