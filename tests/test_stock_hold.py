"""The 14-stock holding (bestbot_core/stock_hold.py): off by default, the same money in each once a day, and on the phone it
buys only without leverage and only with free cash. Broker calls go to the simulated Capital.com over HTTP."""
import types
from datetime import timedelta

import pandas as pd
import pytest

import fake_capital
from bestbot_core import health, intents, live, portfolio_risk, stock_hold as H
from phone import follower as F
from test_bestbot_plus import Out, cfg_file
from test_phone import SHARED, GitHub, restore_halt_path  # noqa: F401 (fixture)
from test_slow_us import NOW, Shares


def test_off_unless_the_configuration_sets_a_share(tmp_path, monkeypatch):
    assert live.settings()["stocks"] == 0.0                         # the repository's own configuration
    before = lambda *a, **k: None
    A = types.SimpleNamespace(btc_pass=before)
    H.wrap(A, {"stocks": 0.0})
    assert A.btc_pass is before
    cfg_file(tmp_path, monkeypatch, stocks=0.4)
    assert live.settings()["stocks"] == 0.4 and live.settings("balanced")["stocks"] == 0.0
    cfg_file(tmp_path, monkeypatch, stocks=True)
    with pytest.raises(SystemExit):
        live.settings()


def test_the_same_money_in_each_once_a_day(tmp_path, monkeypatch):
    monkeypatch.setattr(intents, "FILE", tmp_path / "trades.json")
    from bestbot_core import brackets
    monkeypatch.setattr(brackets, "bracket_order", brackets.bracket_order)          # intents.install replaces it
    A = types.SimpleNamespace(trade=lambda *a, **k: None, btc_pass=lambda *a, **k: None)
    s = {"account_usd": 700.0, "stocks": 0.4, "us100_usd": 200.0, "lev_us": 5, "max_spread_bp": dict(live.SPREAD_DEFAULTS)}
    intents.install(A, s)
    now, read = [None], []
    H.wrap(A, s, H.make_pass(s, A, closes=read.append, now=lambda: now[0]))
    st, out = {}, Out()
    for t in ("2026-12-16 15:01", "2026-12-16 15:36", "2026-12-16 15:50", "2026-12-25 15:36"):      # a holiday last
        now[0] = pd.Timestamp(t, tz="America/New_York")
        A.btc_pass(st, out, 9.0, now[0].tz_convert("UTC"))
    got = intents.load()
    assert sorted(i["market"] for i in got) == sorted(H.TICKERS) and len(H.TICKERS) == 14 and len(read) == len(out.sent) == 1
    assert all(i["usd"] == pytest.approx(20) and i["target"] == 1 and i["reserve_usd"] == 40 and i["max_spread_bp"] == 35
               for i in got)


def test_the_portfolio_halt_counts_the_holding():
    c = pd.DataFrame({"A": [100.0, 110.0], "B": [100.0, 70.0]}, pd.to_datetime(["2026-12-15", "2026-12-16"]))
    r = H.returns(c)
    assert r.iloc[-1] == pytest.approx(-0.10)
    s = {"w_btc": 0.45, "lev_btc": 1, "w_us": 0.4, "lev_us": 5, "stocks": 0.4}
    assert portfolio_risk.model_returns(s, {"stocks": ("", "", r)}).iloc[-1] == pytest.approx(-0.04)
    assert health.worst_in_backtest("stocks") == H.WORST_DROP


# =============================================================================== the phone
@pytest.fixture
def broker(monkeypatch):
    for t in H.TICKERS:
        monkeypatch.setitem(fake_capital.PRICES, t, (99.95, 100.05))
        monkeypatch.setitem(fake_capital.SMALLEST, t, 0.01)
    b = Shares(equity=100.0)
    yield b
    b.server.shutdown()


def follow(broker, home, usd, reserve=40.0):
    due = (NOW - timedelta(minutes=6)).isoformat()
    its = [{"id": f"{t} {due}", "market": t, "target": 1.0, "usd": usd, "due": due, "utc": due, "config": SHARED["fingerprint"],
            "reason": "test", "stop_frac": None, "profit_frac": None, "max_spread_bp": 35.0, "reserve_usd": reserve}
           for t in H.TICKERS]
    sent = []
    F.Follower(home, {}, live=False, notify=lambda t, b: sent.append((t, b)), http=GitHub(its), api=broker.client(),
               clock=lambda: NOW).step()
    return sent


def held(b):
    return {p["epic"]: p["position"]["size"] for p in b.positions.values()}


def test_the_phone_buys_all_fourteen_without_a_stop(broker, tmp_path):
    follow(broker, tmp_path, 4.0)                                   # $56 of the $60 that is free
    assert held(broker) == pytest.approx(dict.fromkeys(H.TICKERS, 0.04))
    assert all(p["position"]["stopLevel"] is None for p in broker.positions.values())


def test_the_phone_never_spends_the_reserve(broker, tmp_path):
    follow(broker, tmp_path, 10.0)                                  # $140 wanted
    assert 50 < sum(held(broker).values()) * 100.05 <= 60


def test_leverage_is_refused_with_one_notification(broker, tmp_path):
    broker.shares = 20
    sent = follow(broker, tmp_path, 4.0)
    assert held(broker) == {} and len(sent) == 1 and "leverage for shares isn't 1:1" in sent[0][1]
