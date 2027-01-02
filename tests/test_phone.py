"""The phone app's trading loop (phone/follower.py, 2026-12-15): it follows the hosted bot's orders with the PC's own
Executor, never twice. Every broker call goes to the fake broker of test_safeguards.py; GitHub is faked too."""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from bot import brokers
from bot import capital_com as CC
from bot import shared_config
from phone import brokers as shim
from phone import follower as F
from test_safeguards import BTC_RULES, RULES, Broker

NOW = datetime(2026, 12, 16, 15, 36, tzinfo=timezone.utc)          # 10:36 New York


class Account(Broker):
    """The fake broker, plus the activity history and the market rules the follower reads."""
    acts: list = []

    def request(self, method, path, **kw):
        assert (method, path) == ("GET", "/api/v1/history/activity")
        epic = kw["params"]["filter"].split("==")[1]
        return {"activities": [a for a in self.acts if a["epic"] == epic]}

    def market(self, epic):
        m = super().market(epic)
        rules = dict(BTC_RULES if epic == "BTCUSD" else RULES)
        return {**m, "dealingRules": {k: v for k, v in rules.items() if not k.startswith("_")},
                "instrument": {"lotSize": 1}, "snapshot": {**m["snapshot"], "marketStatus": "TRADEABLE"}}


SHARED = shared_config.published(json.loads((ROOT / "config" / "bot.json").read_text()))


class GitHub:
    """api.github.com and raw.githubusercontent.com: the trades file, then 304s while it doesn't change."""

    def __init__(self, intents, halt=False, limited=False):
        self.intents, self.halt, self.limited, self.calls = intents, halt, limited, []

    def get(self, url, headers=None, timeout=None):
        self.asked = url
        url = url.split("?")[0]
        self.calls.append(url)
        if url == F.HALT:
            return Reply(200 if self.halt else 404, '{"since": "2026-12-16", "reason": "test"}')
        if url == F.FEED and self.limited:
            return Reply(403, "rate limited")
        if url == F.FEED and (headers or {}).get("If-None-Match") == "v1":
            return Reply(304, "")
        return Reply(200, json.dumps({"config": SHARED, "intents": self.intents}), {"ETag": "v1"})


class Reply:
    def __init__(self, status, text, headers=None):
        self.status_code, self.text, self.headers = status, text, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def intent(market="us100", target=1, minutes_ago=6, **kw):
    due = NOW - timedelta(minutes=minutes_ago)
    return {"id": f"{market} {due.isoformat()} {target:+.6f}", "market": market, "target": target,
            "usd": 40.0 if market == "us100" else 9.0, "due": due.isoformat(), "utc": (due + timedelta(minutes=5)).isoformat(),
            "config": SHARED["fingerprint"], "reason": "10:30 New York check", "stop_frac": 0.005 if target and market == "us100" else None,
            "profit_frac": 0.015 if target and market == "us100" else None,
            "max_spread_bp": 3.0 if market == "us100" else 50.0, **kw}


@pytest.fixture(autouse=True)
def restore_halt_path(monkeypatch):
    monkeypatch.setattr(CC, "PORTFOLIO_HALT", CC.PORTFOLIO_HALT)        # the follower points it at the phone's folder


def owns(home, *deals):
    """The app's order log says it opened these."""
    (home / "capital").mkdir(parents=True, exist_ok=True)
    with open(home / "orders.jsonl", "a") as f:
        for d in deals:
            f.write(json.dumps({"action": "OPEN", "dealStatus": "ACCEPTED", "position_id": d, "server": "demo",
                                "utc": "2026-12-16T10:00:00+00:00"}) + "\n")


def follower(tmp_path, intents, broker=None, yours=(), **gh):
    broker = broker or Account()
    broker.acts = []
    sent = []
    owns(tmp_path / "home", *(h[1] for h in getattr(broker, "held", []) if h[1] not in yours))
    f = F.Follower(tmp_path / "home", {}, live=False, notify=lambda t, b: sent.append((t, b)), http=GitHub(intents, **gh),
                   api=broker, clock=lambda: NOW)
    return f, broker, sent


def test_a_fresh_entry_is_placed_once_with_its_stop_and_take_profit(tmp_path):
    f, broker, sent = follower(tmp_path, [intent()])
    f.step()
    assert broker.opened == [{"epic": "US100", "direction": "BUY", "size": 0.001, "stop": 125.0, "profit": 375.0}]
    assert sent[-1][0] == "BestBot bought 0.001 US100 (demo, not real money)"
    f.step()                                                             # the same order again: nothing
    assert len(broker.opened) == 1 and f.http.calls.count(F.FEED) == 2
    first = f.http.asked
    f.feed()
    assert first != f.http.asked                            # a repeated address is answered from GitHub's old copy


def test_nothing_twice_when_the_pc_or_you_already_traded(tmp_path):
    f, broker, sent = follower(tmp_path, [intent()])
    broker.acts = [{"epic": "US100", "type": "POSITION", "status": "ACCEPTED", "source": "USER"}]
    f.step()
    assert broker.opened == [] and len(sent) == 1 and "already traded" in sent[0][1]
    f2, broker2, _ = follower(tmp_path / "b", [intent()])
    broker2.acts = [{"epic": "US100", "type": "POSITION", "status": "REJECTED", "source": "USER"},   # nothing done
                    {"epic": "BTCUSD", "type": "POSITION", "status": "ACCEPTED"}]                   # another market
    f2.step()
    assert len(broker2.opened) == 1


def test_too_late_entries_are_skipped_but_exits_and_bitcoin_still_follow(tmp_path):
    f, broker, sent = follower(tmp_path, [intent(minutes_ago=25)])
    f.step()
    assert broker.opened == [] and "too old" in sent[-1][1]
    held = Account(held=[("US100", "D7", "BUY", 0.001)])
    f, broker, sent = follower(tmp_path / "x", [intent(target=0, minutes_ago=200)], broker=held)
    f.step()
    assert broker.closed == ["D7"] and sent[-1][0] == "BestBot closed your long 0.001 US100 (demo, not real money)"
    f, broker, _ = follower(tmp_path / "btc", [intent("bitcoin", 5 / 9, minutes_ago=600)])
    f.step()
    assert broker.opened[-1]["epic"] == "BTCUSD" and broker.opened[-1]["size"] == pytest.approx(0.0001)


def test_only_the_newest_order_of_each_market_counts(tmp_path):
    old, new = intent(minutes_ago=200), intent(target=0, minutes_ago=6)
    f, broker, _ = follower(tmp_path, [old, new], broker=Account(held=[("US100", "D1", "BUY", 0.001)]))
    f.step()
    assert broker.opened == [] and broker.closed == ["D1"]


def test_a_wide_spread_blocks_the_entry(tmp_path):
    f, broker, sent = follower(tmp_path, [intent(max_spread_bp=0.1)])
    f.step()
    assert broker.opened == [] and "spread" in sent[-1][1]


def test_the_hosted_halt_blocks_new_risk_on_the_phone(tmp_path):
    f, broker, sent = follower(tmp_path, [intent()], halt=True)
    f.step()
    assert broker.opened == [] and (tmp_path / "home" / "portfolio_halt.json").exists()
    assert len(sent) == 1 and "portfolio halt" in sent[0][1]          # the Executor's reason, sent to the phone


def test_an_error_before_any_order_is_retried(tmp_path):
    f, broker, _ = follower(tmp_path, [intent()])

    def down(*a, **k):
        raise RuntimeError("Capital.com unreachable")

    f.api.request = down
    with pytest.raises(RuntimeError):
        f.step()
    assert broker.opened == [] and f.done == []
    del f.api.request                                                    # back up: the order goes on the next look
    f.step()
    assert len(broker.opened) == 1


def test_a_skipped_signal_is_told_once_with_the_reason(tmp_path):
    f, broker, sent = follower(tmp_path, [intent("bitcoin", 0, minutes_ago=30)])
    f.step()                                                             # hold nothing, nothing held: nothing to say
    assert sent == []
    for minutes_ago in (30, 0):                                          # the same buy, published again 30 minutes on
        f.http.intents, f.etag = [intent("bitcoin", 0.1, minutes_ago=minutes_ago)], None   # $0.90: below one step
        f.step()
    assert broker.opened == [] and len(sent) == 1 and "minimum deal size" in sent[0][1]

    def down(*a, **k):
        raise RuntimeError("Capital.com unreachable")

    f, broker, sent = follower(tmp_path / "e", [intent()])
    f.api.request = down
    with pytest.raises(RuntimeError):
        f.step()
    f.clock = lambda: NOW + timedelta(minutes=30)                        # still unanswered when the entry is too old
    f.step()
    assert broker.opened == [] and len(sent) == 1
    assert "too old" in sent[0][1] and "Capital.com unreachable" in sent[0][1]


def test_a_refused_login_says_why_and_waits_five_minutes(tmp_path, monkeypatch):
    class Refuse:                                                        # Capital.com's answer to an unknown key
        def post(self, url, **kw):
            return Reply(401, '{"errorCode":"error.invalid.api.key"}')

    class Timer:                                                         # the follower's own clock, sped up
        t = 0.0

        def monotonic(self):
            return self.t

        def sleep(self, s):
            self.t += s

    timer, lines = Timer(), []
    monkeypatch.setattr(F, "time", timer)
    api = CC.CapitalCom("demo", env={k: "x" for k in CC.CRED_ENV}, session=Refuse())
    f, _, _ = follower(tmp_path, [], broker=api)                       # no order due: the details are tried anyway
    f.status = lambda text: lines.append((timer.t, text))
    f.run(stopped=lambda: len(lines) >= 2)
    assert [t for t, _ in lines] == [0, 300]                             # not every 20 s, though NOW is a busy time
    assert "error.invalid.api.key" in lines[0][1] and "environment variables" not in lines[0][1]


def test_github_rate_limit_falls_back_to_the_raw_copy(tmp_path):
    f, broker, _ = follower(tmp_path, [intent()], limited=True)
    f.step()
    assert F.RAW in f.http.calls and len(broker.opened) == 1


def test_no_orders_file_yet_is_not_an_error(tmp_path):
    f, broker, sent = follower(tmp_path, [])
    f.http.get = lambda url, headers=None, timeout=None: Reply(404, "Not Found")
    f.step()
    assert broker.opened == [] and sent == [] and f.intents == []


def test_busy_minutes_are_looked_at_often():
    assert F.interval(datetime(2026, 12, 16, 15, 5, tzinfo=timezone.utc)) == 40      # Wednesday 10:05 New York
    assert F.interval(datetime(2026, 12, 16, 0, 30, tzinfo=timezone.utc)) == 300     # the coins: once a day, no hurry
    assert F.interval(datetime(2026, 12, 19, 15, 5, tzinfo=timezone.utc)) == 300     # Saturday
    assert F.interval(datetime(2026, 12, 16, 3, 0, tzinfo=timezone.utc)) == 300


def test_the_android_entry_point_uses_the_bridge_and_stops_when_asked(tmp_path, monkeypatch):
    class AppBridge:                                                     # what BotService passes (Bridge.java)
        def __init__(self):
            self.alerts, self.lines, self.asked = [], [], 0

        def alert(self, title, text):
            self.alerts.append((title, text))

        def status(self, text):
            self.lines.append(text)

        def version(self):
            return "1.13 (abc1234)"

        def stopped(self):
            self.asked += 1
            return self.asked > 1                                        # one look, then stop

    monkeypatch.setattr(F.Follower, "step", lambda self: self.notify("BestBot bought 0.001 US100", "filled"))
    b = AppBridge()
    F.start(b, str(tmp_path / "home"), "k", "me@example.com", "pw", False)
    assert b.alerts == [("BestBot bought 0.001 US100", "filled")] and "all fine" in b.lines[-1]


def test_the_phone_shim_matches_the_real_switch():
    assert (shim.LIVE_ENV_VAR, shim.LIVE_ENV_VALUE) == (brokers.LIVE_ENV_VAR, brokers.LIVE_ENV_VALUE)
    with pytest.raises(CC.LiveNotAuthorized):                            # real money still needs the switches
        CC.environment({"mode": "live"}, False, {})


def test_ether_and_xrp_orders_are_followed_like_bitcoin(tmp_path):
    class Coins(Account):
        def market(self, epic):
            m = super().market(epic)
            if epic == "ETHUSD":
                m["snapshot"].update(bid=1499.0, offer=1501.0)
                m["dealingRules"] = {"minDealSize": {"value": 0.001}, "minSizeIncrement": {"value": 0.001}}
            return m

    f, broker, _ = follower(tmp_path, [intent("ETH-USD", 1.0, minutes_ago=600)], broker=Coins())
    f.step()
    assert broker.opened[-1]["epic"] == "ETHUSD" and broker.opened[-1]["size"] == pytest.approx(0.006)
    assert broker.opened[-1]["stop"] is None


def test_bitcoin_published_once_a_day_is_followed_once(tmp_path):
    """bestbot_core/intents.py publishes bitcoin once per UTC day and target (due = 00:00 UTC). The phone follows it
    once, never twice however often it looks, follows a later new target once, and an intent more than 20 hours past
    00:00 is too old (the trade-off: a phone offline all day waits for the next day's decision)."""
    day = NOW.replace(hour=0, minute=0)

    def btc(target, due, published_min=25):
        return {**intent("bitcoin", target), "id": f"bitcoin {due.isoformat()} {target:+.6f}", "due": due.isoformat(),
                "utc": (due + timedelta(minutes=published_min)).isoformat()}
    f, broker, _ = follower(tmp_path, [btc(5 / 9, day)])
    for _ in range(5):
        f.etag = None                                                    # as if GitHub sent the file again each look
        f.step()
    assert len(broker.opened) == 1 and broker.opened[0]["epic"] == "BTCUSD"
    f.http.intents, f.etag = [btc(5 / 9, day), btc(0.0, day, 600)], None    # a new target the same day
    f.step()
    f.etag = None
    f.step()
    assert f.done.count(f.http.intents[1]["id"]) == 1 and len(broker.opened) == 1    # handled once, no new opening
    old, broker2, sent2 = follower(tmp_path / "late", [btc(5 / 9, day - timedelta(days=1))])   # 39.6 hours old
    old.step()
    assert broker2.opened == [] and "too old" in sent2[-1][1]


def test_a_phone_that_was_off_for_two_days_reaches_the_current_coin_target(tmp_path):
    """The feed publishes each coin's target again every UTC day, so a phone that missed two days buys on the third,
    also when the target is the same as on the days it missed, and does nothing about the days in between."""
    day = NOW.replace(hour=0, minute=0)

    def btc(target, due):
        return {**intent("bitcoin", target), "id": f"bitcoin {due.isoformat()} {target:+.6f}", "due": due.isoformat(),
                "utc": (due + timedelta(minutes=6)).isoformat()}
    feed = [btc(0.0, day - timedelta(days=3)), btc(5 / 9, day - timedelta(days=2)), btc(5 / 9, day - timedelta(days=1))]
    f, broker, _ = follower(tmp_path, feed[:1])
    f.clock = lambda: day - timedelta(days=3) + timedelta(hours=8)
    f.step()                                                            # the last look before the phone went off
    assert broker.opened == []
    f.http.intents, f.etag, f.clock = [*feed, btc(5 / 9, day)], None, lambda: NOW
    f.step()
    f.etag = None
    f.step()
    assert len(broker.opened) == 1 and broker.opened[0]["epic"] == "BTCUSD"


@pytest.mark.parametrize("share,opened", [(1 / 9, 0), (4 / 9, 0), (5 / 9, 1), (1.0, 1)])
@pytest.mark.parametrize("coin,epic,price,step,spread", [("ETH-USD", "ETHUSD", 1560.0, 0.001, 1.75), ("XRP-USD", "XRPUSD", 0.8107, 1.0, 0.00407),
                                                         ("bitcoin", "BTCUSD", 49181.0, 0.0001, 50.0)])
def test_every_coin_can_trade_on_the_real_small_account(tmp_path, coin, epic, price, step, spread, share, opened):
    """25 Dec 2026: $5.46, crypto at 5:1, prices, spreads and smallest orders as on the account (XRP's spread is 50.2 bp here:
    the old 50 bp limit refused it). The hosted size goes through the phone and its limits."""
    from bestbot_core import altcoins, live

    class Small(Account):
        def accounts(self):
            return [{"preferred": True, "currency": "USD", "balance": {"balance": 5.46, "profitLoss": 0.0, "available": 5.46}}]

        def preferences(self):
            return {"leverages": {"CRYPTOCURRENCIES": {"current": 5}, "INDICES": {"current": 50}}}

        def market(self, e):
            m = super().market(e)
            return {**m, "dealingRules": {"minDealSize": {"value": step}, "minSizeIncrement": {"value": step}},
                    "snapshot": {**m["snapshot"], "bid": price - spread / 2, "offer": price + spread / 2}}
    usd = altcoins.order_money({"bitcoin": 9.0}.get(coin, 1.5), share, step * price)
    f, broker, _ = follower(tmp_path, [intent(coin, share, usd=usd, max_spread_bp=live.SPREAD_DEFAULTS[coin])], Small())
    f.step()
    assert [(o["epic"], o["size"]) for o in broker.opened] == [(epic, step)] * opened


def rows(f, action):
    return [r for r in map(json.loads, (f.home / "orders.jsonl").read_text().splitlines()) if r.get("action") == action]


def test_every_signal_leaves_one_row_with_what_became_of_it(tmp_path):
    for i, (its, acts, want, held) in enumerate((
            ([intent()], [], "OPEN 0.001 filled", 0.001),
            ([intent(max_spread_bp=0.1)], [], "above the 0.1 bp limit", 0),
            ([intent(minutes_ago=25)], [], "too old to follow", 0),
            ([intent(target=0)], [], "already matches", 0),
            ([intent()], [{"epic": "US100", "type": "POSITION", "status": "ACCEPTED"}], "already traded", 0))):
        f, broker, _ = follower(tmp_path / str(i), its)
        broker.acts = acts
        f.step()
        if broker.opened:
            broker.held = [("US100", "D1", "BUY", 0.001)]
        f.step()                                                         # looked at again: no second row
        (r,) = rows(f, "SIGNAL")
        assert want in r["outcome"] and r["signal_id"] == its[0]["id"] and r["epic"] == "US100", r
        assert r["target"] == its[0]["target"] and r["signal_seen_utc"] and "held_after" in r
        assert not r.get("skipped") and not r.get("dealStatus")          # never counted as an order


def test_a_signal_that_failed_first_says_so_and_a_missing_figure_never_repeats_an_order(tmp_path):
    f, broker, _ = follower(tmp_path, [intent()])
    real, f.halt_known = f.mirror_halt, False
    f.mirror_halt = lambda: None
    with pytest.raises(Exception, match="halt"):
        f.step()
    assert not rows(f, "SIGNAL") and not broker.opened                   # not handled yet
    f.mirror_halt = real
    f.step()
    assert "halt couldn't be read" in rows(f, "SIGNAL")[0]["last_error"] and len(broker.opened) == 1
    g, broker, _ = follower(tmp_path / "b", [intent()])
    g.record = g.record_signal

    def blind(it):                                                       # the account stops answering after the order
        broker.positions = lambda: (_ for _ in ()).throw(TimeoutError())
        g.record(it)
    g.record_signal = blind
    g.step()
    assert rows(g, "SIGNAL")[0]["held_after"] is None and len(broker.opened) == 1 and len(g.done) == 1


def test_the_log_shows_which_app_and_configuration_run(tmp_path):
    f, _, _ = follower(tmp_path, [intent()])
    f.version, feed = "1.12", f.feed
    f.feed = lambda: (_ for _ in ()).throw(TimeoutError())
    with pytest.raises(TimeoutError):
        f.step()
    f.feed = feed
    f.step()
    f.step()
    (r,) = rows(f, "START")                                              # once a day, also when the first look failed
    assert (r["app"], r["config"], r["revision"], r["config_problem"]) == ("1.12", SHARED["fingerprint"], SHARED["revision"], None)
    assert "balance" in r and "leverages" in r and "signal_id" not in r


def test_a_position_opened_by_hand_is_never_closed_by_the_app(tmp_path):
    """2027-01-02. Until then an exit, a zero coin target and a reversal closed every position on the market."""
    for i, (signal, mine, closed, opened) in enumerate((
            (intent(target=0), ["BOT"], ["BOT"], 0), (intent(target=0), [], [], 0),
            (intent("bitcoin", 0), ["BOT"], ["BOT"], 0), (intent("bitcoin", 0), [], [], 0),
            (intent(target=-1), ["BOT"], ["BOT"], 1))):
        epic = F.EPICS[signal["market"]]
        broker = Account(held=[(epic, d, "BUY", 0.001) for d in ["HAND", *mine]])
        broker.preferences = lambda: {"hedgingMode": True}
        f, broker, _ = follower(tmp_path / str(i), [signal], broker=broker, yours=["HAND"])
        broker.acts = [{"epic": epic, "type": "POSITION", "status": "ACCEPTED"}] if signal["market"] == "bitcoin" else []
        f.step()                                    # you traded bitcoin since the signal: BestBot's own exit goes out all the same
        assert broker.closed == closed and "HAND" in [h[1] for h in broker.held] and len(broker.opened) == opened, signal
        assert len(f.done) == 1                     # and no error that comes back at each look


@pytest.mark.parametrize("hedging,opened", [(True, 1), (False, 0), (None, 0)])
def test_it_never_opens_against_your_trade_when_that_would_close_yours(tmp_path, hedging, opened):
    broker = Account(held=[("US100", "HAND", "BUY", 0.001)])
    broker.preferences = lambda: {"hedgingMode": hedging}
    f, broker, sent = follower(tmp_path, [intent(target=-1)], broker=broker, yours=["HAND"])
    f.step()
    assert len(broker.opened) == opened and broker.closed == [] and (opened or "close yours" in sent[-1][1])


def test_your_trade_counts_towards_the_limit_on_the_total(tmp_path):
    f, broker, _ = follower(tmp_path, [intent()], broker=Account(held=[("US100", "HAND", "BUY", 0.0026)]), yours=["HAND"])
    f.step()                                        # $65 of US100 is yours already: nothing is left for BestBot's $25
    assert broker.opened == [] and broker.closed == []


def test_signals_replaced_while_the_phone_was_away_are_named(tmp_path):
    first, missed, last = intent(minutes_ago=100), intent(target=-1, minutes_ago=60), intent(target=0, minutes_ago=6)
    f, broker, _ = follower(tmp_path, [first])
    f.step()
    assert not rows(f, "REPLACED")                                       # a new installation: nothing was missed
    f.http.intents, f.etag = [first, missed, last], None
    f.step()
    f.step()
    (r,) = rows(f, "REPLACED")
    assert r["signals"] == [missed["id"]] and [x["signal_id"] for x in rows(f, "SIGNAL")] == [first["id"], last["id"]]


def test_the_log_proves_the_app_kept_looking_or_shows_its_silence_and_problems(tmp_path, monkeypatch):
    f, _, _ = follower(tmp_path, [])
    f.version, plan = "1.13 (abc1234)", iter([0, 300, 600, 2400, 3300, 3700])     # silent for 30 minutes, then another hour
    base, steps = NOW.replace(minute=0), iter([None, "down", "down", None, None, None])
    clock = {"t": base}
    f.clock = lambda: clock["t"]
    n = {"left": 6}

    def step():
        if next(steps):
            raise TimeoutError("no network")

    def stopped():                                                       # asked before each look: the next one's time
        if n["left"]:
            n["left"] -= 1
            clock["t"] = base + timedelta(seconds=next(plan))
            return False
        return True
    f.step = step
    monkeypatch.setattr(F, "interval", lambda now, direct: 0)
    f.run(stopped)
    (r,) = rows(f, "LOOKS")
    assert (r["looks"], r["failed"], r["longest_gap_s"], r["app"]) == (5, 2, 1800, "1.13 (abc1234)")
    assert [x["problem"] for x in rows(f, "PROBLEM")] == ["TimeoutError: no network", "over"]      # once each, not per look
