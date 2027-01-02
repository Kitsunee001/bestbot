"""BESTBOT+ (2026-12-07): the bitcoin weight and alt-coin settings, the ether / XRP trend alerts and their place right
after the bitcoin check. Alerts only: nothing here touches an account."""
import json
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import altcoins as AC
from bestbot_core import live


class Out:
    def __init__(self):
        self.sent = []

    def send(self, title, body, kind, data=None, push=True):
        self.sent.append({"title": title, "body": body, "kind": kind, "data": data, "push": push})


def cfg_file(tmp_path, monkeypatch, **over):
    cfg = {k: v for k, v in json.loads(live.BOT_CONFIG.read_text()).items()
           if k not in ("btc_weight", "alt_coins", "us100_gap_filter")}
    cfg.update({"profile": "balanced", "account_usd": 20, "btc_leverage": 1, **over})
    f = tmp_path / "bot.json"
    f.write_text(json.dumps(cfg))
    monkeypatch.setattr(live, "BOT_CONFIG", f)


def test_bestbot_plus_weights_and_sizes(tmp_path, monkeypatch):
    cfg_file(tmp_path, monkeypatch, btc_weight=0.45, alt_coins={"ETH-USD": 0.075, "XRP-USD": 0.075},
             us100_gap_filter=True)
    s = live.settings()
    assert s["w_btc"] == 0.45 and s["w_us"] == pytest.approx(0.40) and s["us100_gap_filter"] is True
    assert s["btc_usd"] == pytest.approx(20 * 0.45) and s["us100_usd"] == pytest.approx(20 * 0.40 * 5)
    assert s["alt_usd"] == {"ETH-USD": pytest.approx(1.5), "XRP-USD": pytest.approx(1.5)}
    explicit = live.settings("balanced")                       # a profile chosen with --profile keeps its own weights
    assert explicit["w_btc"] == 0.6 and explicit["alt_usd"] == {} and explicit["w_us"] == pytest.approx(0.4)


def test_without_the_new_keys_nothing_changes(tmp_path, monkeypatch):
    cfg_file(tmp_path, monkeypatch)
    s = live.settings()
    assert s["w_btc"] == 0.6 and s["alt_usd"] == {} and s["us100_usd"] == pytest.approx(20 * 0.4 * 5)


@pytest.mark.parametrize("over", [{"alt_coins": {"DOGE-USD": 0.1}}, {"btc_weight": 0.9, "alt_coins": {"ETH-USD": 0.2}},
                                  {"btc_weight": 0}, {"alt_coins": {"ETH-USD": True}}])
def test_bad_settings_stop_with_a_message(tmp_path, monkeypatch, over):
    cfg_file(tmp_path, monkeypatch, **over)
    with pytest.raises(SystemExit):
        live.settings()


def fake_target(shares):
    def f(coin):
        sh = shares[coin]
        if isinstance(sh, Exception):
            raise sh
        return {"date": "2099-01-01", "share": sh, "close": {"ETH-USD": 1663.0, "XRP-USD": 0.943}[coin],
                "long": ["r"] * round(sh * 9), "short": [], "data": "test"}
    return f


def test_alt_pass_alerts_once_a_day_and_pushes_changes():
    s = {"alt_usd": {"ETH-USD": 1.5, "XRP-USD": 30.0}}
    shares = {"ETH-USD": 0.0, "XRP-USD": 5 / 9}
    p = AC.make_pass(s, fake_target(shares))
    st, out = {}, Out()
    p(st, out, pd.Timestamp("2026-12-08 00:05", tz="UTC"))           # before 00:10 UTC: nothing yet
    assert out.sent == []
    p(st, out, pd.Timestamp("2026-12-08 00:30", tz="UTC"))           # first targets: sent and pushed
    assert [m["push"] for m in out.sent] == [True, True]
    assert "XRP: target 56%" in out.sent[1]["title"] and "worst day" in out.sent[1]["body"]
    p(st, out, pd.Timestamp("2026-12-08 06:00", tz="UTC"))           # same day: not again
    assert len(out.sent) == 2
    shares["ETH-USD"] = 1.0
    p(st, out, pd.Timestamp("2026-12-09 00:30", tz="UTC"))
    eth, xrp = out.sent[2], out.sent[3]
    assert eth["push"] and eth["title"] == "Ether: BUY up to 100% (was 0%)" and "hold 0.001 ETH" in eth["body"]  # $1.50 < 0.001 ETH
    assert not xrp["push"] and "no change" in xrp["title"]


def test_one_coin_failing_never_stops_the_other(capsys):
    p = AC.make_pass({"alt_usd": {"ETH-USD": 10.0, "XRP-USD": 10.0}},
                     fake_target({"ETH-USD": RuntimeError("offline"), "XRP-USD": 1.0}))
    st, out = {}, Out()
    p(st, out, pd.Timestamp("2026-12-08 00:30", tz="UTC"))
    assert len(out.sent) == 1 and out.sent[0]["data"]["coin"] == "XRP-USD"
    assert "Ether: data not available" in capsys.readouterr().out
    assert "alt_ETH-USD_checked" not in st                          # retried on the next pass


def test_size_note_rounds_down_and_states_the_worst_day():
    note = AC.size_note("XRP-USD", 30.0, 0.943)
    assert "hold 31 XRP in total" in note and "-55%" in note
    assert "hold none (sell any you have)" in AC.size_note("ETH-USD", 1.5, 1663.0)


def test_the_coins_run_right_after_the_bitcoin_check():
    calls = []
    A = types.SimpleNamespace(btc_pass=lambda st, out, usd, now, force=False, ex=None: calls.append(("btc", usd)))
    live._ORIG.pop("btc_pass", None)
    AC.wrap_btc_pass(A, {"alt_usd": {"ETH-USD": 1.5}}, alt_pass=lambda st, out, now, force, ex=None: calls.append(("alt",)))
    A.btc_pass({}, Out(), 9.0, pd.Timestamp("2026-12-08 00:30", tz="UTC"))
    assert calls == [("btc", 9.0), ("alt",)]
    AC.wrap_btc_pass(A, {"alt_usd": {}})                            # no coins set: back to the plain bitcoin check
    calls.clear()
    A.btc_pass({}, Out(), 9.0, pd.Timestamp("2026-12-08 00:30", tz="UTC"))
    assert calls == [("btc", 9.0)]
    live._ORIG.pop("btc_pass", None)


@pytest.mark.skipif(not (AC.FORWARD / "yahoo_ETH-USD.csv").exists(), reason="ether data not downloaded yet")
def test_coin_target_on_saved_data():
    t = AC.coin_target("ETH-USD", refresh=False)
    assert 0.0 <= t["share"] <= 1.0 and len(t["long"]) + len(t["short"]) <= 9 and t["close"] > 0


def test_coin_targets_go_to_the_order_path_for_the_phone():
    """2026-12-18: each daily coin target goes through A.trade, which the hosted copy publishes to state/trades.json."""
    orders = []
    A = types.SimpleNamespace(trade=lambda ex, key, name, target, usd, reason: orders.append((key, target, usd)))
    p = AC.make_pass({"alt_usd": {"ETH-USD": 1.5, "XRP-USD": 1.5}}, fake_target({"ETH-USD": 1.0, "XRP-USD": 0.0}), A=A)
    p({}, Out(), pd.Timestamp("2026-12-08 00:30", tz="UTC"))
    assert [o[:2] for o in orders] == [("ETH-USD", 1.0), ("XRP-USD", 0.0)] and orders[1][2] == 1.5
    assert orders[0][2] == pytest.approx(1.2 * 0.001 * fake_target({"ETH-USD": 1.0})("ETH-USD")["close"])


@pytest.mark.parametrize("usd,share,step,want", [
    (1.5, 5 / 9, 1.56, 1.2 * 1.56), (1.5, 1.0, 1.56, 1.2 * 1.56), (9.0, 5 / 9, 4.95, 1.2 * 4.95),   # the smallest order
    (1.5, 4 / 9, 1.56, 1.5 * 4 / 9), (1.5, 1.0, 1.9, 1.5), (0.0, 1.0, 1.56, 0.0),       # few rules long; too large an order
    (9.0, 1.0, 4.95, 9.0), (150.0, 5 / 9, 1.56, 150 * 5 / 9)])                           # already above it: unchanged
def test_a_strong_coin_signal_gets_the_smallest_order(usd, share, step, want):
    assert AC.order_money(usd, share, step) * share == pytest.approx(want)


def test_ether_and_xrp_pause_while_they_move_like_bitcoin(monkeypatch):
    """2027-01-01, the user's decision: above 0.70 nothing is held, at 0.70 as before, and a missing price changes nothing."""
    monkeypatch.setattr(AC.pd.Timestamp, "now", staticmethod(lambda tz=None: pd.Timestamp("2099-01-02", tz=tz)))
    orders, link, day = [], {"v": 0.70}, {"d": "2099-01-01"}
    A = types.SimpleNamespace(trade=lambda ex, key, name, target, usd, reason: orders.append((key, target, usd, reason)))
    target = lambda coin: {**fake_target({"ETH-USD": 1.0, "XRP-USD": 5 / 9})(coin), "date": day["d"]}

    def link_fn(d):
        assert d == day["d"]
        if isinstance(link["v"], Exception):
            raise link["v"]
        return link["v"]
    p, st, out = AC.make_pass({"alt_usd": {"ETH-USD": 1.5, "XRP-USD": 1.5}}, target, A, link_fn), {}, Out()

    def targets(d, value):
        day["d"], link["v"] = d, value
        orders.clear()
        p(st, out, pd.Timestamp(d, tz="UTC") + pd.Timedelta(days=1, minutes=30))
        return [round(o[1], 3) for o in orders]
    assert targets("2099-01-01", 0.70) == [1.0, 0.556]
    assert targets("2099-01-02", 0.7001) == [0.0, 0.0]
    assert [o[2] for o in orders] == [1.5, 1.5] and "Paused" in orders[0][3]     # the smallest-order rule lifts nothing
    assert out.sent[-2]["title"].startswith("Ether: SELL down to 0%") and "move together (0.70" in out.sent[-2]["body"]
    assert targets("2099-01-03", None) == targets("2099-01-04", RuntimeError("offline")) == [0.0, 0.0]
    assert targets("2099-01-05", 0.2) == [1.0, 0.556] and "Paused" not in out.sent[-1]["body"]


def test_the_link_is_the_correlation_of_what_the_two_rules_earned():
    days = pd.date_range("2026-01-01", periods=200)
    close, share = pd.Series([100.0, 110.0, 99.0, 99.0], days[:4]), pd.Series([0.0, 1.0, 0.0, 0.0], days[:4])
    got = AC.rule_result(close, share, 0.001)
    assert got.tolist() == pytest.approx([0, 0, -0.1 - 0.001 - AC.LINK_FEE, -0.001])      # bought at 110, sold at 99
    wave = pd.Series(range(200), days).mod(7).astype(float)
    both = pd.DataFrame({"BTC-USD": wave, "ETH-USD": -2 * wave})
    last = str(days[-1].date())
    assert AC.link(last, both) == pytest.approx(-1) and AC.link(last, both.assign(**{"ETH-USD": wave})) == pytest.approx(1)
    assert AC.link(last, both.assign(**{"ETH-USD": 0.0})) == 0.0                          # ether's rule did nothing
    assert AC.link("2026-08-01", both) is None and AC.link(str(days[100].date()), both) is None    # no price; too short


def test_the_pause_is_decided_on_a_day_only_the_backup_has(monkeypatch):
    """2 Jan 2027: Yahoo lacked 1 January, the targets had it from Coinbase, and the pause was silently left out."""
    from bestbot_core import altcoins as AC
    from bestbot_core import backup_prices as BP
    from bot import crypto_trend_paper as CT
    today = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    days = pd.date_range(end=today - pd.Timedelta(days=1), periods=600, name="date")
    close = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0.002, 0.03, 600))), days)
    bars = pd.DataFrame({k: close for k in ("open", "high", "low", "close")}).assign(volume=1e6)
    monkeypatch.setattr(CT, "fetch_forward", lambda coin, refresh=True: (bars[:-1], "cached"))
    monkeypatch.setattr(CT, "prices", lambda coin, fwd, today=None: fwd)
    monkeypatch.setattr(AC, "coin_prices", lambda coin, refresh=True: (bars[:-1], "cached"))
    monkeypatch.setattr(BP, "coinbase_daily", lambda product, start, end, get=None: bars[start:])
    assert AC.link(str(days[-1].date())) > 0.99
