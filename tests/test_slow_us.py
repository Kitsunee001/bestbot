"""The slow QQQ holding (bestbot_core/slow_us.py, iteration 48): off by default, sized as researched, and on the phone it
buys only without leverage and only with free cash. Broker calls go to the simulated Capital.com over HTTP."""
import json
import types
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

import fake_capital
from bestbot_core import decisions, intents, live, slow_us as U
from bot import capital_com as CC
from bot import nyse
from fake_capital import Fake
from phone import follower as F
from test_bestbot_plus import Out, cfg_file
from test_phone import SHARED, GitHub, restore_halt_path  # noqa: F401 (fixture)

DAY = pd.Timestamp("2026-12-16")
AT = pd.Timestamp("2026-12-16 15:36", tz="America/New_York")


def prices(n=40, vol=0.0126, last=690.0):
    c = np.cumprod(1 + np.where(np.arange(n) % 2, vol, -vol))
    return pd.Series(c / c[-1] * last, pd.DatetimeIndex([d for d in pd.bdate_range(end="2026-12-15", periods=n + 5)
                                                         if nyse.is_session(d)][-n:]))


def test_the_size_is_ten_percent_over_the_volatility():
    c = prices()
    want = 0.10 / (c.pct_change().rolling(20).std().iloc[-1] * 252 ** 0.5)
    assert U.size(c) == pytest.approx(want) and 0.4 < want < 0.6
    assert U.size(prices(vol=0.001)) == 1.0 and U.size(c.iloc[:20]) == 0.0


def test_off_unless_the_configuration_sets_a_share(tmp_path, monkeypatch):
    assert live.settings()["slow_us"] == 0.0                        # the repository's own configuration
    before = lambda *a, **k: None
    A = types.SimpleNamespace(btc_pass=before)
    U.wrap(A, {"slow_us": 0.0})
    assert A.btc_pass is before
    cfg_file(tmp_path, monkeypatch, slow_us=0.4)
    assert live.settings()["slow_us"] == 0.4 and live.settings("balanced")["slow_us"] == 0.0
    cfg_file(tmp_path, monkeypatch, slow_us=1.5)
    with pytest.raises(SystemExit):
        live.settings()


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    """The hosted pass with its published orders in a file; now is a list with the time."""
    rows, now = [], [AT]
    monkeypatch.setattr(intents, "FILE", tmp_path / "trades.json")
    monkeypatch.setattr(decisions, "append", rows.append)
    from bestbot_core import brackets
    monkeypatch.setattr(brackets, "bracket_order", brackets.bracket_order)          # intents.install replaces it
    A = types.SimpleNamespace(trade=lambda *a, **k: None, btc_pass=lambda *a, **k: None)
    s = {"account_usd": 100.0, "slow_us": 0.4, "us100_usd": 200.0, "lev_us": 5, "max_spread_bp": dict(live.SPREAD_DEFAULTS)}
    intents.install(A, s)
    c = prices()
    U.wrap(A, s, U.make_pass(s, A, closes=lambda day: c[c.index < day], now=lambda: now[0]))
    return A, now, rows, c


def test_one_order_a_day_with_the_reserve_and_its_inputs(hosted):
    A, now, rows, c = hosted
    st, out = {}, Out()
    for t in ("15:01", "15:36", "15:50"):
        now[0] = pd.Timestamp(f"2026-12-16 {t}", tz="America/New_York")
        A.btc_pass(st, out, 9.0, now[0].tz_convert("UTC"))
    got = [i for i in intents.load() if i["market"] == "QQQ"]
    assert len(got) == 1 and len(out.sent) == 1 and len(rows) == 1
    assert got[0]["usd"] == 40.0 and got[0]["reserve_usd"] == 40.0 and got[0]["max_spread_bp"] == 15.0
    assert got[0]["target"] == rows[0]["intended"] == round(U.size(pd.Series(rows[0]["inputs"]["closes"])), 4)
    assert rows[0]["values"]["units"] == pytest.approx(np.floor(got[0]["target"] * 40 / 690 * 100) / 100)


def test_a_half_day_decides_half_an_hour_before_its_close(hosted, monkeypatch):
    A, now, rows, c = hosted
    monkeypatch.setattr(U.nyse, "is_early_close", lambda d: True)
    st = {}
    for t in ("2026-12-16 12:05", "2026-12-16 12:36", "2026-12-16 15:36"):
        now[0] = pd.Timestamp(t, tz="America/New_York")
        A.btc_pass(st, Out(), 9.0, now[0].tz_convert("UTC"))
    assert len(intents.load()) == len(rows) == 1 and st["qqq_checked"] == "2026-12-16"
    A.btc_pass({}, Out(), 9.0, now[0].tz_convert("UTC"))            # after the close, even if nothing was decided
    assert len(rows) == 1


def test_the_model_returns_are_the_researched_ones():
    """Size after one close, traded at the next, so it earns from the day after that (iteration 48, index48.book)."""
    c = prices(60)
    size = (0.10 / (c.pct_change().rolling(20).std() * 252 ** 0.5)).clip(upper=1).fillna(0)
    held = size.shift(2).fillna(0.0)
    want = held * c.pct_change().fillna(0) - U.COST * held.diff().abs().fillna(0)
    assert np.allclose(U.returns(c), want) and (U.returns(c) != 0).sum() > 30


def test_the_portfolio_halt_counts_the_holding():
    r = pd.Series([-0.10], [pd.Timestamp("2026-12-16")])
    from bestbot_core import portfolio_risk
    s = {"w_btc": 0.45, "lev_btc": 1, "w_us": 0.4, "lev_us": 5, "slow_us": 0.4}
    assert portfolio_risk.model_returns(s, {"slow_us": ("", "", r)}).iloc[0] == pytest.approx(-0.04)
    from bestbot_core import health
    assert health.worst_in_backtest("slow_us") == U.WORST_DROP


def test_nothing_after_a_half_day_on_a_holiday_or_without_yesterdays_close(hosted):
    A, now, rows, c = hosted
    for t in ("2026-12-24 15:36", "2026-12-25 15:36", "2026-12-17 15:36"):       # c ends on the 15th
        now[0] = pd.Timestamp(t, tz="America/New_York")
        A.btc_pass({}, Out(), 9.0, now[0].tz_convert("UTC"))
    assert intents.load() == [] and rows == []


# =============================================================================== the phone
NOW = datetime.now(timezone.utc)


class Shares(Fake):
    """Capital.com with QQQ, the account's leverage for shares, and cash that shrinks with what is held at 1:1."""
    shares = 1

    def answer(self, method, path, body, headers):
        code, out = super().answer(method, path, body, headers)
        if path.endswith("/accounts/preferences") and code == 200:
            out["leverages"]["SHARES"] = {"current": self.shares}
        if path.endswith("/accounts") and code == 200:
            out["accounts"][0]["balance"]["available"] = self.free()
        return code, out

    def free(self):
        return self.equity - sum(p["position"]["size"] * fake_capital.PRICES[p["epic"]][1] for p in self.positions.values())


@pytest.fixture
def broker(monkeypatch):
    monkeypatch.setitem(fake_capital.PRICES, "QQQ", (689.8, 690.2))
    monkeypatch.setitem(fake_capital.SMALLEST, "QQQ", 0.01)
    b = Shares(equity=100.0)
    yield b
    b.server.shutdown()


def follow(broker, home, target, minutes_ago=6, reserve=40.0):
    due = NOW - timedelta(minutes=minutes_ago)
    it = {"id": f"QQQ {due.isoformat()} {target}", "market": "QQQ", "target": target, "usd": 40.0, "due": due.isoformat(),
          "utc": due.isoformat(), "config": SHARED["fingerprint"], "reason": "test", "stop_frac": None, "profit_frac": None,
          "max_spread_bp": 15.0, "reserve_usd": reserve}
    sent = []
    f = F.Follower(home, {}, live=False, notify=lambda t, b: sent.append((t, b)), http=GitHub([it]), api=broker.client(),
                   clock=lambda: NOW)
    f.step()
    return sent


held = lambda b: round(sum(p["position"]["size"] for p in b.positions.values() if p["epic"] == "QQQ"), 4)


def test_the_phone_buys_rounded_down_without_a_stop(broker, tmp_path):
    sent = follow(broker, tmp_path, 0.6)                            # $24 at $690: 0.03
    assert held(broker) == 0.03 and "bought 0.03 QQQ" in sent[-1][0]
    assert all(p["position"]["stopLevel"] is None for p in broker.positions.values())


def test_the_phone_refuses_it_on_leverage_and_says_why(broker, tmp_path):
    broker.shares = 5
    sent = follow(broker, tmp_path, 0.6)
    assert held(broker) == 0 and "leverage for shares isn't 1:1" in sent[-1][1]


def test_it_gives_way_when_cash_is_short(broker, tmp_path):
    broker.positions["C"] = {"epic": "BTCUSD", "position": {"dealId": "C", "size": 0.001, "direction": "BUY", "level": 45330.0,
                                                     "createdDateUTC": "2026-12-01T00:00:00.000"}}
    follow(broker, tmp_path, 1.0)                                   # $54.67 free less the $40 reserve: $14.67, so 0.02
    assert held(broker) == 0.02
    broker.activity.clear()                                         # the next day
    (tmp_path / "done.json").unlink()
    assert follow(broker, tmp_path, 0.0) and held(broker) == 0


def test_a_missed_day_is_not_followed_after_the_close(broker, tmp_path):
    sent = follow(broker, tmp_path, 0.6, minutes_ago=26)
    assert held(broker) == 0 and sent == []                         # tomorrow decides again; only the log says it
    assert "too old" in (tmp_path / "orders.jsonl").read_text()


def test_a_smaller_position_reopens_on_a_full_account(broker, tmp_path):
    """The rest after a cut is paid with the cash the close frees; before 24 December 2026 it stayed closed."""
    broker.equity = 28.0
    broker.positions["Q"] = {"epic": "QQQ", "position": {"dealId": "Q", "size": 0.04, "direction": "BUY", "level": 690.0,
                                                     "createdDateUTC": "2026-12-01T00:00:00.000"}}
    ex = CC.Executor(broker.client(), {**CC.DEFAULTS, "mode": "demo", "auto_trade": True, "epics": {"QQQ": "QQQ"},
                                       "account_usd": 28.0}, notify=lambda *a: None,
                     state_dir=tmp_path / "s", order_log=tmp_path / "orders.jsonl", alert=lambda *a: None)
    rules, price = ex.rules("QQQ")
    ex.target("t", "QQQ", 0.03, price, rules, "r")
    assert held(broker) == 0.03
    assert json.loads((tmp_path / "orders.jsonl").read_text().splitlines()[-1])["action"] == "OPEN"
