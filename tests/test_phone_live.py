"""App 1.14 (2027-01-01): a new order is seen within seconds, an outage doesn't hold up an exit, missed and double trades
are told, and the results page shows recorded fills only."""
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import requests

from bot import capital_com as CC
from phone import dashboard as D
from phone import follower as F
from test_phone import NOW, SHARED, Account, GitHub, Reply, follower, intent, restore_halt_path  # noqa: F401 (fixture)


class Git(GitHub):
    """GitHub that also answers as git does: main's newest commit, then the file of that commit."""
    commit, updated, refs_down, api_down = "a" * 40, "2026-12-16T15:30:00+00:00", False, False

    def get(self, url, headers=None, timeout=None):
        if url == F.REFS:
            self.calls.append("refs")
            if self.refs_down:
                raise requests.ConnectionError("down")
            return Reply(200, f"001e# service=git-upload-pack\n0000{'b' * 40} HEAD\n003f{self.commit} refs/heads/main\n003f{'c' * 40} refs/heads/main-old\n")
        if url == F.BY_COMMIT % self.commit or url == F.RAW:
            self.calls.append("file" if url != F.RAW else "raw")
            return Reply(200, json.dumps({"updated": self.updated, "config": SHARED, "intents": self.intents}))
        if self.api_down and url.startswith(F.FEED):
            raise requests.ConnectionError("down")
        return super().get(url, headers, timeout)


def phone(tmp_path, intents, broker=None):
    f, broker, sent = follower(tmp_path, intents, broker)
    f.http = Git(intents)
    return f, broker, sent


def rows(f, action):
    return [r for r in D.read(f.ex.order_log) if r.get("action") == action]


def test_a_new_commit_is_read_once_and_an_old_copy_never_brings_an_order_back(tmp_path):
    f, broker, _ = phone(tmp_path, [intent()])
    f.step(), f.step()
    assert len(broker.opened) == 1 and f.direct and [c for c in f.http.calls if c in ("refs", "file")] == ["refs", "file", "refs"]
    assert F.FEED not in f.http.calls                                   # nothing of the 60 an hour is used
    f.http.refs_down = f.http.api_down = True                           # only the raw copy is left, and it is older
    f.http.updated, f.http.intents = "2026-12-16T15:00:00+00:00", [intent("bitcoin", 1)]
    assert f.feed()[0]["market"] == "us100" and not f.direct and f.http.calls[-1] == "raw"
    f.http.updated = "2026-12-16T15:40:00+00:00"
    assert f.feed()[0]["market"] == "bitcoin"


def test_the_looks_are_closest_when_the_order_is_expected():
    at = lambda m, s: NOW.replace(minute=m, second=s)
    assert [F.interval(at(30, s), True) for s in (0, 2, 6, 29, 30, 50)] == [5, 3, 2, 2, 6, 6]
    assert F.interval(at(30, 6)) == 6 and F.interval(at(31, 0), True) == 15      # the API allows 60 looks an hour only


def test_an_entry_needs_six_requests(tmp_path):
    f, broker, _ = phone(tmp_path, [])
    f.step()
    asked = []
    for name in ("request", "accounts", "positions", "transactions", "market", "open_position"):
        def spy(*a, _n=name, _f=getattr(broker, name), **k):
            asked.append(_n)
            return _f(*a, **k)
        setattr(broker, name, spy)
    f.http.intents, f.http.commit = [intent()], "d" * 40
    f.step()
    assert len(asked[:asked.index("open_position") + 1]) <= 7, asked      # it was 10; each is a round trip to the broker


def test_an_exit_goes_out_when_other_reads_fail(tmp_path):
    held = Account(held=[("US100", "D7", "BUY", 0.001)])
    f, broker, _ = phone(tmp_path, [intent(target=0)], broker=held)
    broker.accounts = lambda: (_ for _ in ()).throw(CC.CapitalError("HTTP 500"))       # the day's result can't be read
    with pytest.raises(CC.CapitalError, match="500"):
        f.step()
    assert broker.closed == ["D7"]


def test_the_planned_close_needs_neither_a_price_nor_a_readable_record(tmp_path):
    f, broker, _ = phone(tmp_path, [intent(close_by=(NOW + timedelta(hours=5)).isoformat())])
    f.step()
    broker.held = [("US100", "D1", "BUY", 0.001)]
    f.http.refs_down = f.http.api_down = True
    f.clock = lambda: NOW + timedelta(hours=5)
    flag = f.home / "capital" / "UNCONFIRMED"
    flag.write_text('{"cut')                                             # the app was killed while writing it
    f.ex.rules = lambda epic: (_ for _ in ()).throw(CC.CapitalError("HTTP 500"))
    with pytest.raises(F.StillOpen):                                     # the damaged record is still told
        f.step()
    assert broker.closed == ["D1"]
    f.ex.rules = lambda epic: (_ for _ in ()).throw(CC.NotTradeable("closed"))
    broker.held, broker.closed = [("US100", "D1", "BUY", 0.001)], []
    with pytest.raises(CC.NotTradeable):                                 # no order that can only be rejected
        f.ex.close_deal("x", "US100", "D1", "test")
    assert broker.closed == []


def test_a_missed_entry_is_told_once(tmp_path):
    f, broker, sent = phone(tmp_path, [intent(target=0, minutes_ago=600)])
    f.step()
    f.http.intents += [intent(minutes_ago=300), intent(target=0, minutes_ago=5)]
    f.http.commit = "d" * 40
    f.step(), f.step()
    told = [t for t in sent if "missed" in t[0]]
    assert len(told) == 1 and told[0][0] == "BestBot missed 1 US Tech 100 signal" and "16 Dec 10:36" in told[0][1]
    assert D.signals(D.read(f.ex.order_log), "broker-demo") == {intent(minutes_ago=300)["id"]: ("missed", "a newer signal came before the app looked")}


def test_a_market_open_twice_is_told_once_and_a_growing_coin_is_not_double(tmp_path):
    f, broker, sent = phone(tmp_path, [intent(), intent("bitcoin", 1)])
    f.step()
    ids = {r["epic"]: r["position_id"] for r in rows(f, "OPEN")}
    look = lambda: (setattr(f, "watched", None), f.watch())
    broker.held = [("US100", ids["US100"], "BUY", 0.001), ("BTCUSD", ids["BTCUSD"], "BUY", 0.0001)]
    look()
    assert not rows(f, "DOUBLE") and not rows(f, "ENDED")
    broker.held += [("US100", "YOURS", "BUY", 0.002)]
    look(), look()
    assert [r["deals"] for r in rows(f, "DOUBLE")] == [sorted([ids["US100"], "YOURS"])]
    assert sent[-1][0] == "BestBot: US100 is open 2 times" and "BestBot opened 1 of these 2" in sent[-1][1]


def test_a_stop_loss_at_the_broker_is_recorded_with_its_price_and_shown(tmp_path):
    f, broker, _ = phone(tmp_path, [intent()])
    f.step()
    (o,) = rows(f, "OPEN")
    fill = {"dealId": o["position_id"], "epic": "US100", "type": "POSITION", "status": "ACCEPTED", "source": "SL",
            "dateUTC": "2026-12-16T16:10:00.000", "details": {"openPrice": o["level"], "level": o["level"] - 125, "direction": "SELL"}}
    f.api.request = lambda method, path, params=None: {"activities": [fill] if params.get("dealId") == o["position_id"] else []}
    broker.held, f.watched = [], None
    f.watch()
    (e,) = rows(f, "ENDED")
    assert e["reason"] == "stop-loss" and e["level"] == o["level"] - 125
    f.watched = None
    f.watch()
    assert len(rows(f, "ENDED")) == 1
    (t,) = D.from_log(D.read(f.ex.order_log))
    assert t["pnl"] == pytest.approx(-0.125) and t["exit_by"] == "stop-loss"
    f.draw()
    html = (f.home / "results.html").read_text(encoding="utf-8")
    assert "Demo, not real money" in html and "Real money" not in html and "−0.12" in html and "stop-loss" in html
    from bestbot_core import telemetry as T
    assert T.records(T.read_log(f.ex.order_log))[0]["exit_price"] == e["level"]


def test_an_unanswered_order_found_on_the_account_is_bestbots():
    rows = [{"result_type": "broker-live", "action": "RECONCILE", "placed": True, "position_id": "A", "epic": "US100",
             "direction": "SELL", "size": 0.001, "utc": "2026-12-16T15:31:00+00:00"},
            {"result_type": "broker-live", "action": "RECONCILE", "placed": False, "epic": "US100"}]
    assert list(D.still_open(rows, "broker-live")) == ["A"] and D.still_open(rows, "broker-demo") == {}
    assert "not recorded" in D.page(rows) and "Nothing recorded yet" in D.page([])


def test_the_page_never_mixes_demo_and_real_and_escapes_text():
    o = {"action": "OPEN", "dealStatus": "ACCEPTED", "position_id": "A", "epic": "US100", "direction": "BUY", "size": 0.001,
         "level": 25000.0, "requested": 24999.0, "slippage_bp": 0.4, "spread_bp": 0.7, "signal_due_utc": "2026-12-16T15:30:00+00:00",
         "broker_time": "2026-12-16T15:30:12"}
    c = {"action": "ENDED", "position_id": "A", "level": 25100.0, "reason": "<b>take-profit"}
    both = [{**o, "result_type": "broker-live"}, {**c, "result_type": "broker-live"}, {**o, "position_id": "B", "result_type": "broker-demo"}]
    html = D.page(both)
    live, demo = html.split("<h2>")[1:]
    assert "+0.10 $" in live and "12 s" in live and "&lt;b&gt;take-profit" in live and "no closed trade yet" in demo


class Late(Account):
    """The order is booked, its answer is lost, and the account shows it only once `shown` is set."""
    shown = False

    def open_position(self, epic, direction, size, **k):
        super().open_position(epic, direction, size, **k)
        self.booked = (epic, "D1", direction, size, {"createdDateUTC": datetime.now(timezone.utc).isoformat()[:23]})
        raise TimeoutError("read timed out")


def later(f, seconds):
    flag = f.home / "capital" / "UNCONFIRMED"
    st = json.loads(flag.read_text())
    flag.write_text(json.dumps({"server_utc": st["utc"], **st, "utc": (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()}))
    return flag


def test_an_opening_order_without_an_answer_is_not_sent_again_while_it_may_still_show(tmp_path):
    f, broker, sent = phone(tmp_path, [intent("bitcoin", 1)], broker=Late())
    for age in (70, 600, 1400):                                          # it was sent again after 60 s (2027-01-01)
        with pytest.raises(F.StillOpen):
            f.step()
        flag = later(f, age)
    assert len(broker.opened) == 1
    broker.held = [broker.booked]                                        # the account shows it at last
    f.step()
    assert len(broker.opened) == 1 and not flag.exists() and "was placed" in " ".join(b for _, b in sent)
    assert D.still_open(D.read(f.ex.order_log), "broker-demo")["D1"]["epic"] == "BTCUSD"      # and it is BestBot's


def test_an_opening_order_that_never_arrived_stops_blocking_after_25_minutes(tmp_path):
    f, broker, sent = phone(tmp_path, [intent("bitcoin", 1)], broker=Late())
    with pytest.raises(F.StillOpen):
        f.step()
    flag = later(f, CC.GIVE_UP_S + 1)
    assert not f.ex.unsettled() and not flag.exists() and "can't be found" in sent[-1][1]


def test_an_order_that_never_left_the_phone_is_simply_sent_on_the_next_look(tmp_path):
    """No network: nothing is unknown, so nothing is blocked for 25 minutes."""
    api = CC.CapitalCom("demo", env={})
    api._tokens, api._last = {"CST": "a"}, time.time()
    api.base = "http://127.0.0.1:1"                                      # nobody listens there
    with pytest.raises(CC.OrderRefused) as e:
        api.open_position("US100", "BUY", 0.001)
    assert e.value.again
    api.http.request = lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("Connection aborted"))
    with pytest.raises(requests.ConnectionError):                        # cut while waiting for the answer: unknown
        api.open_position("US100", "BUY", 0.001)


def test_the_build_files_quotes_are_closed():
    """1 January 2027: a lost quote in the version name passed every test and only failed the app's build."""
    text = (Path(__file__).resolve().parents[1] / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    assert [n for n, line in enumerate(text.splitlines(), 1) if line.count('"') % 2] == []


def test_a_connection_the_network_forgot_is_never_used(monkeypatch):
    """29 December 2026, on the phone: the first request to Capital.com after 35 quiet minutes hung for 20 seconds."""
    class Forgets(BaseHTTPRequestHandler):
        protocol_version, seen = "HTTP/1.1", []

        def log_message(self, *a):
            pass

        def do_GET(self):
            last, self.last = getattr(self, "last", None), time.time()
            self.seen.append(last is None)                              # a new connection?
            if last and time.time() - last > 0.3:
                time.sleep(1.5)                                         # no answer and no goodbye
                self.close_connection = True
                return
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Forgets)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    monkeypatch.setattr(CC.FreshSession, "QUIET_S", 0.2)
    try:
        plain, fresh = requests.Session(), CC.FreshSession()
        plain.get(url, timeout=1), fresh.get(url, timeout=1)
        time.sleep(0.4)
        with pytest.raises(requests.ReadTimeout):
            plain.get(url, timeout=1)
        Forgets.seen.clear()
        assert fresh.get(url, timeout=1).ok and fresh.get(url, timeout=1).ok
        assert Forgets.seen == [True, False]                            # one new connection, then used again
    finally:
        server.shutdown()
        server.server_close()
    assert isinstance(CC.CapitalCom("demo", env={}).http, CC.FreshSession)


def test_the_account_is_read_just_before_a_us_tech_100_order_can_appear(tmp_path):
    f, broker, _ = phone(tmp_path, [])
    f.step()                                                            # NOW: after the half hour, read a moment ago
    asked, real = [], broker.positions
    broker.positions = lambda: asked.append(f.now()) or real()
    for m, s in ((29, 50), (30, 1), (30, 7), (45, 1)):
        f.clock = lambda m=m, s=s: NOW.replace(minute=m, second=s)
        f.skew = timedelta(0)
        f.watch()
    assert [(t.minute, t.second) for t in asked] == [(30, 1)]


def test_a_new_trade_the_account_does_not_show_yet_has_not_ended(tmp_path):
    f, broker, _ = phone(tmp_path, [intent()])
    broker.request = lambda *a, **k: {"activities": []}
    f.step()                                                             # bought, and the list of positions is a moment behind
    assert broker.opened and broker.held == [] and rows(f, "ENDED") == []
