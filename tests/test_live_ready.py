"""The readiness check never sends an order, the separate real-money settings are off, and the order test asks first."""
import json
import re

import pytest

import bestbot
from bot import capital_com as CC
from bot import live_ready as R
from bot.brokers import LIVE_ENV_VALUE, LIVE_ENV_VAR
from tests.test_safeguards import Broker

PLAN = {"account_usd": 25.0, "lev_btc": 1, "lev_us": 5, "us100_usd": 50.0, "btc_usd": 11.25,
        "max_spread_bp": {"us100": 3.0, "bitcoin": 50.0}}


class Api(Broker):
    """The fake broker with the reads the check needs; `changes` replaces parts of a market's answer."""
    server_time = None

    def __init__(self, leverage=1, currency="USD", snapshot=None, rules=None, **k):
        super().__init__(equity=k.pop("equity", 25.0), **k)
        self.leverage, self.currency, self.snap, self.changed = leverage, currency, snapshot or {}, rules or {}

    def login(self):
        pass

    def accounts(self):
        return [{"preferred": True, "currency": self.currency, "status": "ENABLED",
                 "balance": {"balance": self.eq, "profitLoss": 0.0, "available": self.eq}}]

    def preferences(self):
        return {"leverages": {"CRYPTOCURRENCIES": {"current": self.leverage}, "INDICES": {"current": 20}}}

    def market(self, epic):
        m = super().market(epic)
        step = 0.0001 if epic == "BTCUSD" else 0.001
        m["snapshot"].update({"marketStatus": "TRADEABLE", "updateTimeUTC": None, "decimalPlacesFactor": 1, **self.snap})
        return {**m, "instrument": {"name": epic, "currency": "USD", "lotSize": 1, "marginFactorUnit": "PERCENTAGE",
                                    "marginFactor": 100 if epic == "BTCUSD" else 5},
                "dealingRules": {"minDealSize": {"value": step}, "minSizeIncrement": {"value": step},
                                 "minStopOrProfitDistance": {"unit": "PERCENTAGE", "value": 0.01}, **self.changed}}

    def request(self, method, path, **k):
        assert method == "GET"
        return {"activities": []}

    def open_position(self, epic, direction, size, **k):
        c = super().open_position(epic, direction, size, **k)
        self.held = [(epic, c["dealId"], direction, size)]
        return c


@pytest.fixture
def cfg(monkeypatch, tmp_path):
    monkeypatch.setattr(CC, "PORTFOLIO_HALT", tmp_path / "halt.json")
    return CC.load_config(CC.LIVE_CONFIG)


def stops(api, cfg, state):
    return [t for level, t in R.check(api, cfg, PLAN, state) if level == "STOP"]


def test_a_good_account_is_ready_and_nothing_is_sent(cfg, tmp_path):
    api = Api()
    assert stops(api, cfg, tmp_path) == [] and api.opened == [] and api.closed == []


@pytest.mark.parametrize("api,why", [
    (Api(snapshot={"marketStatus": "CLOSED"}), "can't be traded"),
    (Api(snapshot={"bid": 24950.0, "offer": 25050.0}), "spread"),
    (Api(rules={"minDealSize": {"value": 0.01}}), "below it"),
    (Api(snapshot={"delayTime": 15}), "price age"),
    (Api(equity=0.5), "margin")])
def test_each_problem_stops_it(cfg, tmp_path, api, why):
    assert any(why in t for t in stops(api, cfg, tmp_path))


def test_blocks_settings_and_currency_are_told(cfg, tmp_path):
    (tmp_path / "UNCONFIRMED").write_text("{}")
    assert any("known outcome" in t for t in stops(Api(), cfg, tmp_path))
    notes = " ".join(t for level, t in R.check(Api(leverage=2, currency="EUR"), cfg, PLAN, tmp_path) if level == "NOTE")
    assert "2:1" in notes and "conversion fee" in notes


def test_a_refused_login_is_the_only_line(cfg, tmp_path):
    api = Api()
    api.login = lambda: (_ for _ in ()).throw(CC.LoginRefused("error.invalid.api.key"))
    assert [x[0] for x in R.check(api, cfg, PLAN, tmp_path)] == ["STOP"]


def test_the_real_money_settings_are_off_and_ask_before_every_order(cfg):
    assert (cfg["enabled"], cfg["mode"], cfg["auto_trade"], cfg["auto_exit"]) == (False, "live", False, False)
    env = {LIVE_ENV_VAR: LIVE_ENV_VALUE}
    with pytest.raises(CC.LiveNotAuthorized, match="off"):
        CC.environment(cfg, True, env)
    on = {**cfg, "enabled": True}
    assert CC.environment(on, True, env) == "live"
    for flag, e in ((False, env), (True, {})):
        with pytest.raises(CC.LiveNotAuthorized):
            CC.environment(on, flag, e)


def test_the_live_settings_are_read_only_when_asked_for(monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(CC, "CONFIG", CC.CONFIG)
    monkeypatch.setattr(CC, "main", lambda args: seen.append((CC.load_config()["mode"], args)))
    bestbot.run("capital", ["--ready"])
    bestbot.run("capital", ["--ready", "--live-config"])
    assert seen[0] == (json.loads((CC.ROOT / "config" / "capital.json").read_text())["mode"], ["--ready"])
    assert seen[1] == ("live", ["--ready"])
    assert bestbot.run("alerts", ["--live-config"]) != 0 or "capital" in capsys.readouterr().out


def recorder(tmp_path, api, cfg, yes):
    asked = []
    return R.Recorder(api, {**cfg, "auto_trade": False, "auto_exit": False, "rebalance_min_usd": 0.0},
                      ask=lambda p, t: asked.append(p) or yes, state_dir=tmp_path / "s",
                      order_log=tmp_path / "o.jsonl"), asked


@pytest.mark.parametrize("key,size", [("us100", 0.001), ("bitcoin", 0.0001)])
def test_the_order_test_opens_the_smallest_position_checks_it_and_closes_it(cfg, tmp_path, key, size):
    api = Api(tp_back="echo")
    ex, asked = recorder(tmp_path, api, cfg, True)
    res = R.test_order(ex, key, wait_s=0)
    assert len(asked) == 1 and [o["size"] for o in api.opened] == [size] and api.closed == ["D1"]
    assert res["left_open"] == 0 and "Reconciled" in R.tell(res)[-1]
    if key == "us100":
        assert api.opened[0]["stop"] == 100.0 and any("ok (level" in t for t in R.tell(res))


def test_the_order_test_sends_nothing_without_yes_or_with_a_position_open(cfg, tmp_path):
    api = Api()
    ex, _ = recorder(tmp_path, api, cfg, False)
    assert R.tell(R.test_order(ex, "us100", wait_s=0)) == ["No position was opened. The lines above say why."]
    held = Api(held=[("US100", "YOURS", "BUY", 0.001)])
    ex, _ = recorder(tmp_path, held, cfg, True)
    with pytest.raises(SystemExit, match="already"):
        R.test_order(ex, "us100", wait_s=0)
    assert api.opened == held.opened == held.closed == []


def test_a_test_order_that_cannot_be_closed_says_so(cfg, tmp_path):
    api = Api()
    api.close_position = lambda deal: {"dealStatus": "REJECTED", "level": None}
    ex, _ = recorder(tmp_path, api, cfg, True)
    assert R.tell(R.test_order(ex, "us100", wait_s=0))[-1].startswith("STILL OPEN")


def test_the_check_reads_the_real_account_with_orders_off_but_the_order_test_does_not(cfg, monkeypatch, capsys):
    made = []

    class Fake(Api):
        def __init__(self, env):
            super().__init__()
            self.env_name = env
            made.append(self)
    monkeypatch.setattr(CC, "CapitalCom", Fake)
    R.main(cfg, False)
    assert made[0].env_name == "live" and made[0].opened == [] and "orders are off" in capsys.readouterr().out
    with pytest.raises(CC.LiveNotAuthorized):
        R.main(cfg, True, "us100")
    assert len(made) == 1


@pytest.mark.parametrize("closed,yes,phrase,sizes", [((), True, "I UNDERSTAND THE RISK", [0.001]),
                                                     (("US100",), True, "I UNDERSTAND THE RISK", [0.0001]),
                                                     ((), False, "I UNDERSTAND THE RISK", []), ((), True, "ok", [])])
def test_the_live_test_sends_one_small_order_only_after_the_phrase_and_yes(monkeypatch, cfg, tmp_path, closed, yes, phrase, sizes):
    api, logins, env = Api(tp_back="echo"), [], {}
    api.env_name = "live"
    read = api.market
    api.market = lambda e: (lambda m: {**m, "snapshot": {**m["snapshot"], "marketStatus": "CLOSED"}} if e in closed else m)(read(e))

    def login():
        logins.append(1)
        if len(logins) == 1:
            raise CC.LoginRefused("refused")                        # a mistyped key is asked for again
    api.login = login
    monkeypatch.setattr(R.time, "sleep", lambda s: None)
    done = R.live_main(make=lambda name, env: {"live": api}[name], hidden=lambda p: "x", typed=lambda p: phrase if "RISK" in p
                       else "me", env=env, state=tmp_path / "s", order_log=tmp_path / "o.jsonl", ask=lambda p, t: yes)
    assert [o["size"] for o in api.opened] == sizes and len(api.closed) == len(sizes) and done == bool(sizes)


def test_the_form_takes_only_three_real_answers(monkeypatch):
    """The window of the order tests, driven as a person would (it needs a screen: skipped where there is none)."""
    tk = pytest.importorskip("tkinter")
    seen = []

    def person(root):
        entries = [w for w in root.winfo_children() if isinstance(w, tk.Entry)]
        button = next(w for w in root.winfo_children() if type(w) is tk.Button)
        entries[0].insert(0, "\x16"), entries[1].insert(0, "a@b.c"), entries[2].insert(0, "pw")
        button.invoke()                                             # the invisible Ctrl+V character isn't a key
        seen.append(root.winfo_exists())
        entries[0].delete(0, "end"), entries[0].insert(0, " key ")
        button.invoke()

    monkeypatch.setattr(tk.Tk, "mainloop", person)
    try:
        got = R.form("t", "Start")
    except tk.TclError:
        pytest.skip("no screen")
    assert seen == [1] and got == {"CAPITAL_API_KEY": "key", "CAPITAL_IDENTIFIER": "a@b.c", "CAPITAL_API_PASSWORD": "pw"}
