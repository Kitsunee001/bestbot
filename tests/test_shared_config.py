"""One configuration for the hosted bot, the PC and the phone, and what is checked just before an opening order."""
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest

from bot import capital_com as CC
from bot import shared_config as SC
from bestbot_core import intents
from tests.test_phone import F, SHARED, Account, follower, intent
from tests.test_safeguards import BTC_RULES, RULES, Broker, executor

CFG = json.loads(CC.SHARED.read_text(encoding="utf-8"))


def feed(f, **change):
    """The phone's next read of the orders, with another shared configuration."""
    new = SC.published({**CFG, **change})
    get = f.http.get
    f.http.get = lambda url, headers=None, timeout=None: (
        SimpleNamespace(status_code=200, headers={}, text=json.dumps({"config": new, "intents": f.http.intents}),
                        raise_for_status=lambda: None) if url.startswith(F.FEED) else get(url, headers, timeout))
    return new


def test_the_repositorys_configuration_is_usable_and_any_change_shows():
    assert SC.problem(CFG) is None and SC.problem(SC.published(CFG)) is None
    for k, v in (("account_usd", 7), ("us100_exit_time", "16:00"), ("limits", {**CFG["limits"], "max_order_usd": 36})):
        assert SC.fingerprint({**CFG, k: v}) != SC.fingerprint(CFG) and len(SC.differences({**CFG, k: v}, CFG)) == 1


@pytest.mark.parametrize("bad", [None, {}, {**CFG, "schema": 2}, {**CFG, "account_usd": 0}, {**CFG, "limits": {}},
                                 {**CFG, "limits": {**CFG["limits"], "daily_loss_stop": 0}},
                                 {**CFG, "limits": {**CFG["limits"], "max_order_usd": "35"}},
                                 {**SC.published(CFG), "account_usd": 900}])
def test_a_missing_damaged_or_newer_configuration_is_refused(bad):
    assert SC.problem(bad)


def test_own_limits_can_only_be_lower():
    got = SC.limits(CFG, {"max_order_usd": 1000, "max_total_usd": 10})
    assert got["max_order_usd"] == CFG["limits"]["max_order_usd"] and got["max_total_usd"] == 10
    assert CC.load_config(CC.LIVE_CONFIG)["daily_loss_stop"] == 1 and CC.load_config()["daily_loss_stop"] == 5


def test_the_pc_opens_nothing_with_another_copy_or_without_the_network():
    answer = lambda cfg: lambda url, timeout: SimpleNamespace(raise_for_status=lambda: None, json=lambda: cfg)
    assert SC.against_main(CFG, answer(CFG)) is None
    old = SC.against_main({**CFG, "account_usd": 7, "us100_exit_time": "16:00"}, answer(CFG))
    assert "account_usd: 7 here, 20" in old and "us100_exit_time" in old
    assert "can't be read" in SC.against_main(CFG, lambda *a, **k: 1 / 0)


def test_a_configuration_problem_blocks_entries_but_not_exits(tmp_path):
    broker = Broker()
    ex, _, _ = executor(tmp_path, broker)
    ex.guard = lambda: "the shared configuration can't be read"
    assert ex.target("t", "US100", 0.001, 25000.0, dict(RULES), "r", stop_frac=0.005) == [] and broker.opened == []
    broker.held = [("US100", "D9", "BUY", 0.001)]
    ex.target("t", "US100", 0.0, 25000.0, dict(RULES), "r")
    assert broker.closed == ["D9"]


@pytest.mark.parametrize("change,why", [({"schema": 2}, "update the app"), ({"account_usd": 25}, "another configuration"),
                                        ({"epics": {**CFG["epics"], "us100": "US500"}}, "another configuration")])
def test_the_phone_opens_nothing_when_the_configuration_changed_or_is_newer(tmp_path, change, why):
    f, broker, _ = follower(tmp_path, [intent()])
    feed(f, **change)
    with pytest.raises(CC.CapitalError, match=why):
        f.step()
    assert broker.opened == []
    f, broker, _ = follower(tmp_path / "exit", [intent(target=0)], broker=Account(held=[("US100", "D1", "BUY", 0.001)]))
    feed(f, **change)
    f.step()
    assert broker.closed == ["D1"]


def test_the_phone_takes_lower_limits_but_never_higher_ones(tmp_path):
    for i, (usd, want) in enumerate(((10, 10), (500, F.LIMITS["max_order_usd"]))):
        f, _, _ = follower(tmp_path / str(i), [])
        feed(f, limits={**CFG["limits"], "max_order_usd": usd})
        f.step()
        assert f.ex.cfg["max_order_usd"] == want and f.ex.cfg["account_usd"] == CFG["account_usd"]


def test_the_hosted_bot_publishes_its_configuration_even_without_an_order(tmp_path):
    p = tmp_path / "trades.json"
    intents.publish_config(p)
    assert json.loads(p.read_text())["config"] == SHARED
    before = p.read_text()
    intents.publish_config(p)                                       # unchanged: nothing new to save
    assert p.read_text() == before


# =============================================================================== just before an opening order
def test_every_opening_order_reports_what_it_commits(tmp_path):
    ex, asked, _ = executor(tmp_path, Broker(equity=25.0), account_usd=20.0)
    ex.target("t", "US100", 0.001, 25000.0, {**RULES, "_margin_pct": 5.0}, "r", stop_frac=0.005)
    b = json.loads((tmp_path / "orders.jsonl").read_text().splitlines()[-1])["before_order"]
    assert set(b) == {"market", "balance", "currency", "configured_balance", "leverage_on_account", "notional", "margin",
                      "available", "max_loss", "exposure_after"}
    assert (b["balance"], b["currency"], b["configured_balance"], b["notional"], b["margin"], b["exposure_after"]) == \
        (25.0, "USD", 20.0, 25.0, 1.25, 25.0) and 0.12 < b["max_loss"] < 0.15
    assert "largest planned loss 0.14" in asked[-1] and "BestBot plans with 20.00" in asked[-1]


@pytest.mark.parametrize("free,indices,opened", [(5.46, 50, 1), (0.40, 50, 0), (5.46, 2, 0), (5.46, None, 1), (1.0, None, 0)])
def test_a_small_account_trades_the_planned_size_while_its_own_leverage_covers_it(tmp_path, capsys, free, indices, opened):
    """25 Dec 2026, Islam's decision. $25 of US Tech 100 needs $0.50 at 50:1 and $12.50 at 2:1; when the account's
    leverage can't be read, the market's own 5% margin counts."""
    broker = Broker(equity=free)
    broker.accounts = lambda: [{"preferred": True, "currency": "USD",
                                "balance": {"balance": 5.46, "profitLoss": 0.0, "available": free}}]
    broker.preferences = lambda: {"leverages": {"INDICES": {"current": indices}}}
    ex, asked, _ = executor(tmp_path, broker, account_usd=20.0)
    ex.target("t", "US100", 0.001, 25000.0, {**RULES, "_margin_pct": 5.0}, "r", stop_frac=0.005)
    assert [o["size"] for o in broker.opened] == [0.001] * opened
    assert "BestBot plans with 20.00" in asked[-1] if opened else "is more than the" in capsys.readouterr().out


def small(tmp_path, eq, **kw):
    broker = Broker(equity=eq, **kw)
    broker.preferences = lambda: {"leverages": {"INDICES": {"current": 50}, "CRYPTOCURRENCIES": {"current": 5}}}
    return broker, executor(tmp_path, broker, account_usd=20.0, max_trade_risk_usd=0.5)[0]


@pytest.mark.parametrize("epic,rules,price,planned,eq,size", [
    ("US100", RULES, 25000.0, 0.004, 10.0, 0.002), ("US100", RULES, 25000.0, 0.004, 5.46, 0.001),
    ("US100", RULES, 25000.0, 0.001, 5.46, 0.001), ("US100", RULES, 25000.0, 0.004, 17.0, 0.004),
    ("US100", RULES, 25000.0, 0.0009, 5.46, None), ("BTCUSD", BTC_RULES, 43000.0, 0.0002, 5.46, 0.0001)])
def test_a_small_account_trades_a_smaller_size_down_to_the_smallest_order(tmp_path, epic, rules, price, planned, eq, size):
    broker, ex = small(tmp_path, eq)
    ex.target("t", epic, planned, price, dict(rules), "r", stop_frac=0.002 if epic == "US100" else None)
    assert [o["size"] for o in broker.opened] == ([] if size is None else [size])


def test_the_loss_limits_shrink_with_the_account_and_never_grow(tmp_path):
    _, ex = small(tmp_path, 5.46)
    assert ex.limit("max_trade_risk_usd") == pytest.approx(0.273) and ex.limit("max_btc_stress_loss_usd") == pytest.approx(2.73)
    assert ex.daily_result()["limit"] == pytest.approx(1.365)
    _, big = small(tmp_path / "big", 1000.0)
    assert big.limit("max_trade_risk_usd") == 0.5 and big.daily_result()["limit"] == 5.0
    broker, ex = small(tmp_path / "wide", 5.46)                                  # a 1.5% stop would lose $0.39
    assert ex.target("t", "US100", 0.001, 25000.0, dict(RULES), "r", stop_frac=0.015) == [] and broker.opened == []


def test_a_quarter_of_a_small_account_lost_today_stops_new_trades(tmp_path):
    broker, ex = small(tmp_path, 5.46)
    ex.daily_result()                                                   # the day starts at 5.46: the limit is 1.365
    broker.eq = 4.11
    assert not ex.daily_result()["hit"]
    broker.eq = 4.09
    assert ex.daily_result()["hit"] and ex.daily_result()["limit"] == pytest.approx(1.365)
    assert ex.target("t", "US100", 0.001, 25000.0, dict(RULES), "r", stop_frac=0.002) == [] and broker.opened == []


@pytest.mark.parametrize("snap,why", [({"bid": 25099.0, "offer": 25101.0}, "moved"), ({"marketStatus": "CLOSED"}, "CLOSED"),
                                      ({"bid": None}, "couldn't be read"), ({"delayTime": 10}, "old")])
def test_a_wrong_price_just_before_sending_opens_nothing_but_closing_goes_on(tmp_path, snap, why):
    broker = Broker()
    real = broker.market
    broker.market = lambda epic: {"snapshot": {**real(epic)["snapshot"], **snap}}
    broker.server_time = None
    ex, _, alerts = executor(tmp_path, broker)
    if why == "moved":
        assert ex.target("t", "US100", 0.001, 25000.0, dict(RULES), "r", stop_frac=0.005) == [] and why in alerts[-1][1]
    else:                                                   # nothing was sent: the caller's next look tries again
        with pytest.raises(CC.CapitalError, match=why):
            ex.target("t", "US100", 0.001, 25000.0, dict(RULES), "r", stop_frac=0.005)
    assert broker.opened == [] and not (tmp_path / "s" / "UNCONFIRMED").exists()
    broker.held = [("US100", "D9", "BUY", 0.001)]
    broker.positions = lambda: [{"market": {"epic": "US100"}, "position": {"dealId": d, "direction": x, "size": s}}
                                for _, d, x, s in broker.held]
    ex.target("t", "US100", 0.0, 25000.0, dict(RULES), "r")
    assert broker.closed == ["D9"]


@pytest.mark.parametrize("per_share,opened", [(41.0, 1), (40.0, 0), (None, 1)])
def test_the_phone_compares_capital_coms_price_with_the_signals(tmp_path, per_share, opened):
    f, broker, sent = follower(tmp_path, [intent(signal_price=609.8, index_per_share=per_share)])      # US100 at 25,000
    f.step()
    assert len(broker.opened) == opened and (opened or "away from the price" in sent[-1][1])


def test_nothing_is_checked_on_a_half_day():
    from bestbot_core import on_time as T
    import pandas as pd
    assert T.near(pd.Timestamp("2026-12-24 15:28", tz="UTC")) is None       # closes at 13:00 New York
    assert T.near(pd.Timestamp("2026-12-23 15:28", tz="UTC")) is not None
