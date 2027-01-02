"""Live-trading safeguards (2026-12-07): execution records, worst-case loss limits, the daily loss stop, per-market
performance. No test touches a real account: every broker call goes to a fake."""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import brackets as B
from bestbot_core import live
from bestbot_core import performance as PERF
from bot import capital_com as CC

NDX = ROOT / "data" / "processed" / "nsxusd_rth_HISTDATA.npz"
RULES = {"minDealSize": {"value": 0.001}, "minSizeIncrement": {"value": 0.001}, "_decimals": 1, "_lotSize": 1.0,
         "minStopOrProfitDistance": {"unit": "PERCENTAGE", "value": 0.01}, "_bid": 24999.0, "_offer": 25001.0}
BTC_RULES = {"minDealSize": {"value": 0.0001}, "minSizeIncrement": {"value": 0.0001}, "_decimals": 2, "_lotSize": 1.0,
             "_bid": 42990.0, "_offer": 43010.0}


# =============================================================================== arithmetic
def test_worst_case_at_the_stop_counts_spread_slippage_and_fees():
    cfg = {"stop_slippage_bp": 5.0, "fx_fee_pct": 0.0}
    assert CC.stop_risk_usd(0.001, 1.0, 120.0, 2.0, 25000.0, cfg) == pytest.approx(0.001 * (120 + 2 + 12.5))
    cfg["fx_fee_pct"] = 1.0
    assert CC.stop_risk_usd(0.001, 1.0, 120.0, 2.0, 25000.0, cfg) == pytest.approx(0.001 * 134.5 * 1.01)


def test_bitcoin_worst_day_loss():
    cfg = {"btc_stress_drop_pct": 39.0, "fx_fee_pct": 0.0}
    want = 21.5 * 0.39 + 0.0005 * 20.0 + 21.5 * CC.OVERNIGHT_RATE / 360
    assert CC.stress_loss_usd(0.0005, 1.0, 43000.0, 20.0, cfg) == pytest.approx(want)


def test_execution_fields_sign_slippage_against_the_requested_side():
    q = {"bid": 100.0, "offer": 100.5, "time": "2026-12-08T15:00:01"}
    buy = CC.execution_fields("BUY", q, 100.7, 2.0, 1.0, 100.25, 1000.0, 1012.5, 183.4)
    assert buy["requested"] == 100.5 and buy["slippage_pts"] == pytest.approx(0.2)
    assert buy["slippage_bp"] == pytest.approx(0.2 / 100.5 * 1e4, abs=1e-3)
    assert buy["slippage_usd"] == pytest.approx(0.4) and buy["spread_pts"] == pytest.approx(0.5)
    assert buy["latency_ms"] == 183 and buy["wait_s"] == 12.5
    assert buy["vs_decision_bp"] == pytest.approx(0.45 / 100.25 * 1e4, abs=1e-3)
    sell = CC.execution_fields("SELL", q, 99.9, 1.0, 1.0, None, 0.0, 0.0, 0.0)
    assert sell["requested"] == 100.0 and sell["slippage_pts"] == pytest.approx(0.1)      # sold lower: worse
    assert "vs_decision_bp" not in sell
    assert "slippage_pts" not in CC.execution_fields("BUY", None, 100.7, 1.0, 1.0, 100.0, 0.0, 0.0, 0.0)


# =============================================================================== the executor, with a fake broker
class Broker:
    """A fake Capital.com: positions, quotes, fills with a chosen slippage, stops read back, transactions."""
    env_name = "demo"

    def __init__(self, equity=100.0, slip=0.0, stop_back="echo", held=None, txs=None, tp_back=None):
        self.eq, self.slip, self.stop_back, self.held, self.txs = equity, slip, stop_back, held or [], txs or []
        self.tp_back, self.last_tp = tp_back, {}
        self.opened, self.closed, self.n = [], [], 0
        self.last_stop = {}

    def accounts(self):
        return [{"preferred": True, "currency": "USD", "balance": {"balance": self.eq, "profitLoss": 0.0}}]

    def positions(self):
        out = []
        for e, d, dr, s, *more in self.held:
            q = self.market(e)["snapshot"]
            out.append({"market": {"epic": e, "bid": q["bid"], "offer": q["offer"], "lotSize": 1},
                        "position": {"dealId": d, "direction": dr, "size": s, **(more[0] if more else {})}})
        return out

    def market(self, epic):
        bid, offer = (42990.0, 43010.0) if epic == "BTCUSD" else (24999.0, 25001.0)
        return {"snapshot": {"bid": bid, "offer": offer, "updateTime": "2026-12-08T10:00:00"}}

    def open_position(self, epic, direction, size, stop_distance=None, profit_distance=None):
        self.n += 1
        q = self.market(epic)["snapshot"]
        level = (q["offer"] + self.slip) if direction == "BUY" else (q["bid"] - self.slip)
        self.opened.append({"epic": epic, "direction": direction, "size": size, "stop": stop_distance,
                            "profit": profit_distance})
        deal = f"D{self.n}"
        if stop_distance:
            self.last_stop[deal] = level - stop_distance if direction == "BUY" else level + stop_distance
        if profit_distance:
            self.last_tp[deal] = level + profit_distance if direction == "BUY" else level - profit_distance
        return {"dealStatus": "ACCEPTED", "dealReference": f"o_{self.n}", "dealId": deal, "level": level,
                "date": "2026-12-08T10:00:00.250", "affectedDeals": [{"dealId": deal, "status": "OPENED"}]}

    def close_position(self, deal_id):
        self.closed.append(deal_id)
        self.held = [h for h in self.held if h[1] != deal_id]       # as at the broker: a closed deal is gone
        return {"dealStatus": "ACCEPTED", "dealReference": "c_1", "dealId": deal_id, "level": 24999.0}

    def position(self, deal_id):
        pos = {"level": None, "dealId": deal_id}
        if self.stop_back == "echo":
            pos["stopLevel"] = self.last_stop.get(deal_id)
        elif self.stop_back == "missing":
            pos["stopLevel"] = None
        elif self.stop_back == "far":
            pos["stopLevel"] = self.last_stop.get(deal_id, 0.0) - 2000.0
        if self.tp_back == "echo":
            pos["profitLevel"] = self.last_tp.get(deal_id)
        elif self.tp_back == "missing":
            pos["profitLevel"] = None
        elif self.tp_back == "off":
            pos["profitLevel"] = self.last_tp.get(deal_id, 0.0) + 500.0
        return {"position": pos}

    def transactions(self, start, end, kind=None):
        lo, hi = datetime.fromisoformat(start), datetime.fromisoformat(end)
        return [t for t in self.txs if lo <= datetime.fromisoformat(t["dateUtc"]) <= hi]


def executor(tmp_path, broker, ask=True, **cfg):
    asked, alerts = [], []
    answer = ask if callable(ask) else (lambda prompt: ask)
    ex = CC.Executor(broker, {**CC.DEFAULTS, "epics": {"bitcoin": "BTCUSD", "us100": "US100"}, "max_order_usd": 1000,
                              "max_total_usd": 1000, "rebalance_min_usd": 0.0, **cfg},
                     ask=lambda prompt, t: asked.append(prompt) or answer(prompt), state_dir=tmp_path / "s",
                     order_log=tmp_path / "orders.jsonl", alert=lambda t, b: alerts.append((t, b)))
    return ex, asked, alerts


def rows(tmp_path):
    return [json.loads(x) for x in (tmp_path / "orders.jsonl").read_text().splitlines()]


def test_order_rows_record_execution_quality_and_the_stop_read_back(tmp_path):
    broker = Broker(slip=1.5)
    ex, asked, _ = executor(tmp_path, broker)
    ex.target("US Tech 100 momentum", "US100", 0.001, 25000.0, dict(RULES), "entry", stop_frac=0.005,
              profit_frac=0.015)
    assert broker.opened == [{"epic": "US100", "direction": "BUY", "size": 0.001, "stop": 125.0, "profit": 375.0}]
    assert "Worst case at the stop-loss: about $0.14" in asked[-1] and "Today so far: +0.00" in asked[-1]
    r = rows(tmp_path)[-1]
    assert r["requested"] == 25001.0 and r["level"] == 25002.5 and r["slippage_pts"] == pytest.approx(1.5)
    assert r["slippage_usd"] == pytest.approx(0.0015) and r["spread_pts"] == pytest.approx(2.0)
    assert r["latency_ms"] >= 0 and r["wait_s"] >= 0 and r["broker_time"] == "2026-12-08T10:00:00.250"
    assert r["risk_usd"] == pytest.approx(0.001 * (125 + 2 + 12.5))
    assert r["stop_check"] == "ok" and r["stopLevel"] == pytest.approx(25002.5 - 125.0)
    assert r["risk_usd_actual"] == pytest.approx(0.001 * (125 + 12.50125), abs=1e-4)


def test_the_35_and_65_dollar_caps_hold_for_every_order(tmp_path):
    """max_order_usd caps the position in each market and max_total_usd caps both markets together, positions placed
    by hand included; both are valued from the account at the mid price."""
    caps = {"max_order_usd": 35.0, "max_total_usd": 65.0, "max_trade_risk_usd": 10.0, "max_btc_stress_loss_usd": 100.0}
    broker = Broker()
    ex, _, _ = executor(tmp_path, broker, **caps)
    ex.target("US Tech 100 momentum", "US100", 0.004, 25000.0, dict(RULES), "entry", stop_frac=0.005)
    assert broker.opened[-1]["size"] == pytest.approx(0.001)              # a $100 target: one $25 step (two = $50)
    broker.held = [("US100", "D1", "BUY", 0.001)]                          # $25 of US Tech 100 held
    ex.target("Bitcoin trend", "BTCUSD", 0.002, 43000.0, dict(BTC_RULES), "target")
    assert broker.opened[-1]["size"] == pytest.approx(0.0008)             # $34.40: under $35, and $59.40 in total
    broker.held = [("US100", "D1", "BUY", 0.0016)]                         # $40 held, e.g. placed by hand
    ex.target("Bitcoin trend", "BTCUSD", 0.002, 43000.0, dict(BTC_RULES), "target")
    assert broker.opened[-1]["size"] == pytest.approx(0.0005)             # $21.50: only $25 of room left
    broker.held += [("BTCUSD", "B1", "BUY", 0.0005)]
    n = len(broker.opened)
    assert ex.target("Bitcoin trend", "BTCUSD", 0.002, 43000.0, dict(BTC_RULES), "target") == []
    assert len(broker.opened) == n                                         # $61.50 held: no step fits under $65
    for o in broker.opened:
        assert o["size"] * (25001.0 if o["epic"] == "US100" else 43010.0) <= 35.0 + 0.05


def test_worst_case_limit_cuts_the_size_or_skips_the_trade(tmp_path):
    broker = Broker()
    ex, asked, _ = executor(tmp_path, broker, max_trade_risk_usd=0.5)
    ex.target("US Tech 100 momentum", "US100", 0.01, 25000.0, dict(RULES), "entry", stop_frac=0.005)
    assert broker.opened[-1]["size"] == pytest.approx(0.003)                # 0.1395 a step: 3 steps fit in $0.50
    assert "Size cut from 0.01 to 0.003" in asked[-1]
    ex2, _, _ = executor(tmp_path, broker, max_trade_risk_usd=0.05)
    assert ex2.target("US Tech 100 momentum", "US100", 0.01, 25000.0, dict(RULES), "entry", stop_frac=0.005) == []
    assert len(broker.opened) == 1                                         # even 0.001 is above $0.05


def test_bitcoin_has_a_worst_day_cap_and_other_markets_need_a_stop(tmp_path):
    broker = Broker()
    ex, asked, _ = executor(tmp_path, broker, max_btc_stress_loss_usd=10.0)
    ex.target("Bitcoin trend", "BTCUSD", 0.001, 43000.0, dict(BTC_RULES), "target 100%")
    assert broker.opened[-1]["size"] == pytest.approx(0.0005)             # 43 dollars would lose 16.8; 0.0005 fits
    assert "worst day (-39%)" in asked[-1]
    assert ex.target("Gold", "GOLD", 1.0, 2000.0, {"minDealSize": {"value": 0.01}, "minSizeIncrement": {"value": 0.01}},
                     "entry") == []
    assert len(broker.opened) == 1


def test_daily_loss_stop_blocks_new_risk_keeps_exits_and_survives_a_restart(tmp_path):
    broker = Broker(equity=100.0, held=[("US100", "D0", "BUY", 0.001)])
    ex, asked, alerts = executor(tmp_path, broker, daily_loss_stop=5.0)
    assert ex.daily_result()["pnl"] == 0.0                                 # first look today: start equity saved
    broker.eq = 94.0
    ex2, asked2, alerts2 = executor(tmp_path, broker, daily_loss_stop=5.0)   # a restart keeps the start equity
    done = ex2.target("US Tech 100 momentum", "US100", -0.001, 25000.0, dict(RULES), "reverse", stop_frac=0.005)
    assert broker.closed == ["D0"] and broker.opened == []                 # the exit went through, the short did not
    assert [r["action"] for r in done] == ["CLOSE"]
    assert len(alerts2) == 1 and "daily loss limit" in alerts2[0][0]
    ex2.daily_result()
    assert len(alerts2) == 1                                               # announced once
    broker.eq = 101.0
    assert not ex2.daily_result()["hit"]


def test_a_reduction_still_reopens_its_remainder_under_the_daily_stop(tmp_path):
    broker = Broker(equity=90.0, held=[("BTCUSD", "B1", "BUY", 0.0005)])
    ex, _, _ = executor(tmp_path, broker, daily_loss_stop=5.0)
    st = tmp_path / "s" / "day.json"
    st.parent.mkdir(parents=True)
    st.write_text(json.dumps({"day": datetime.now(timezone.utc).date().isoformat(), "start_equity": 100.0,
                              "first_seen_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}))
    ex.target("Bitcoin trend", "BTCUSD", 0.0003, 43000.0, dict(BTC_RULES), "target 60%")
    assert broker.closed == ["B1"] and broker.opened[-1]["size"] == pytest.approx(0.0003)


def test_daily_result_adds_earlier_trades_and_ignores_deposits(tmp_path):
    now = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc)
    txs = [{"dateUtc": "2026-12-08T09:00:00", "transactionType": "TRADE", "size": "-3.0", "instrumentName": "US Tech 100"},
           {"dateUtc": "2026-12-08T15:30:00", "transactionType": "DEPOSIT", "size": "100.0"}]
    broker = Broker(equity=100.0, txs=txs)
    ex, _, _ = executor(tmp_path, broker, daily_loss_stop=5.0)
    assert ex.daily_result(now)["pnl"] == pytest.approx(-3.0)              # booked before the first look
    broker.eq = 198.0                                                      # +100 deposited, -2 traded since
    day = ex.daily_result(now + timedelta(hours=1))
    assert day["pnl"] == pytest.approx(-5.0) and day["hit"]


def test_a_new_position_without_its_stop_is_reported_and_offered_for_closing(tmp_path):
    broker = Broker(stop_back="missing")
    ex, asked, alerts = executor(tmp_path, broker)
    ex.target("US Tech 100 momentum", "US100", 0.001, 25000.0, dict(RULES), "entry", stop_frac=0.005)
    assert alerts and "NO stop-loss" in alerts[-1][1]
    assert "Close this position now" in asked[-1] and broker.closed == ["D1"]
    assert [r.get("action") for r in rows(tmp_path)] == ["OPEN", "CLOSE"]
    broker2 = Broker(stop_back="far")
    ex2, asked2, alerts2 = executor(tmp_path, broker2, ask=lambda prompt: "Close this position" not in prompt)
    ex2.target("US Tech 100 momentum", "US100", 0.001, 25000.0, dict(RULES), "entry", stop_frac=0.005)
    assert "above your limit" in alerts2[-1][1] and broker2.closed == []    # declined: left open, user told


# =============================================================================== performance
def test_trade_statistics():
    s = PERF.stats([2.0, -1.0, -1.0, 3.0, -2.0], r=[1.0, -0.5, -0.5, 1.5, -1.0])
    assert s["trades"] == 5 and s["win_rate"] == pytest.approx(0.4)
    assert s["profit_factor"] == pytest.approx(5 / 4) and s["payoff"] == pytest.approx(2.5 / (4 / 3))
    assert s["net"] == pytest.approx(1.0) and s["max_drawdown"] == pytest.approx(-2.0) and s["avg_r"] == pytest.approx(0.1)
    assert PERF.stats([])["trades"] == 0 and PERF.curve_drawdown([1, 1, 1]) == 0.0


def test_real_trades_are_split_by_market():
    txs = [{"dateUtc": "2026-12-08T15:00:00", "transactionType": "TRADE", "size": "1.2", "instrumentName": "US Tech 100",
            "currency": "USD"},
           {"dateUtc": "2026-12-08T16:00:00", "transactionType": "TRADE", "size": "-0.5", "instrumentName": "US Tech 100"},
           {"dateUtc": "2026-12-08T22:00:00", "transactionType": "SWAP", "size": "-0.1", "instrumentName": "Bitcoin/USD"},
           {"dateUtc": "2026-12-09T01:00:00", "transactionType": "TRADE", "size": "3.0", "instrumentName": "Bitcoin/USD"},
           {"dateUtc": "2026-12-09T02:00:00", "transactionType": "DEPOSIT", "size": "50"}]
    v = PERF.real_view(txs, {"US100": "US Tech 100", "BTCUSD": "Bitcoin/USD"}, limit_usd=0.4)
    assert v["US100"]["trades"] == 2 and v["US100"]["profit_factor"] == pytest.approx(2.4)
    assert v["US100"]["over_limit"] == 1 and v["US100"]["currency"] == "USD"
    assert v["BTCUSD"]["trades"] == 1 and v["BTCUSD"]["fees"] == pytest.approx(-0.1)
    assert v["BTCUSD"]["net"] == pytest.approx(2.9) and v["BTCUSD"]["max_drawdown"] == pytest.approx(-0.1)
    assert v["other"]["trades"] == 0


def test_history_is_read_one_day_at_a_time_and_completed_days_are_cached(tmp_path):
    class Api:
        calls = []

        def transactions(self, start, end, kind=None):
            self.calls.append((start, end))
            return [{"dateUtc": start, "transactionType": "TRADE", "size": "1"}]
    api, now = Api(), datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
    got = PERF.fetch_transactions(api, datetime(2026, 12, 7).date(), now, tmp_path)
    assert len(got) == 3 and len(api.calls) == 3 and api.calls[-1][1] == "2026-12-09T12:00:00"
    PERF.fetch_transactions(api, datetime(2026, 12, 7).date(), now, tmp_path)
    assert len(api.calls) == 4                                             # only today is read again


def test_execution_view_summarizes_bestbots_fills(tmp_path):
    log = tmp_path / "orders.jsonl"
    log.write_text("\n".join(json.dumps(r) for r in [
        {"epic": "US100", "dealStatus": "ACCEPTED", "slippage_bp": 0.4, "slippage_usd": 0.001, "spread_bp": 0.8,
         "latency_ms": 200, "wait_s": 9.0, "risk_usd": 0.14, "stop_check": "ok"},
        {"epic": "US100", "dealStatus": "ACCEPTED", "slippage_bp": -0.2, "slippage_usd": -0.0005, "spread_bp": 0.6,
         "latency_ms": 400, "wait_s": 3.0, "stop_check": "unread"},
        {"epic": "US100", "skipped": ["open BUY"]}]))
    v = PERF.execution_view(log, {"epics": {"us100": "US100", "bitcoin": "BTCUSD"}})["US100"]
    assert v["orders"] == 2 and v["slippage_bp_avg"] == pytest.approx(0.1) and v["latency_ms_max"] == 400
    assert v["cost_bp_avg"] == pytest.approx((0.8 + 0.1) / 2) and v["assumed_bp"] == 1.0
    assert v["stop_checks"]["ok"] == 1 and v["stop_checks"]["unread"] == 1 and v["skipped"] == 1


@pytest.mark.skipif(not NDX.exists(), reason="Nasdaq minute panel not present")
def test_trade_details_match_the_backtest_engine():
    from bestbot_core import engines as EN
    from qtr import intraday as I
    d, _ = I.quality_filter(I.load_histdata("NSXUSD"))
    inp = EN.us_inputs(d)
    det = PERF.us_bracket_details(d, inp, 3.0)
    sums = pd.Series([t["ret"] for t in det], index=[t["date"] for t in det]).groupby(level=0).sum()
    ref = pd.Series([sum(t) for t in EN.us_bracket_trades(d, inp, 3.0)], index=pd.DatetimeIndex(d.dates))
    ref = ref[ref != 0]
    np.testing.assert_allclose(sums.reindex(ref.index).fillna(0).to_numpy(), ref.to_numpy(), atol=1e-12)
    assert {t["kind"] for t in det} == {"stop", "target", "close"}
    stops = [t["r"] for t in det if t["kind"] == "stop"]
    assert max(stops) < -0.5                                               # a stop-loss costs about 1R


# =============================================================================== alerts
def test_entry_alert_gives_the_worst_case_and_says_skip_above_the_limit():
    s = {"lev_us": 5, "max_spread_bp": {"us100": 3.0, "bitcoin": 50.0}}
    info = {"time": "10:30", "price": 654.55, "upper": 650.0, "lower": 640.0, "average": 648.0, "sigma": 0.0043}
    cfg = {**CC.DEFAULTS}
    title, body = B.entry_message(1, info, 40.0, 1.0, 3.0, s, cfg)
    assert "Set a stop-loss 116 points" in body and "Worst case at the stop-loss: about $0.14" in body
    title, body = B.entry_message(1, info, 40.0, 1.0, 3.0, s, {**cfg, "max_trade_risk_usd": 0.05})
    assert "skip this trade" in body and "Set a stop-loss" not in body


def test_bitcoin_buy_alert_states_the_worst_day(monkeypatch):
    from bot import alerts as A
    monkeypatch.setattr(CC, "load_config", lambda path=None: {**CC.DEFAULTS})
    orig = (A.btc_message, A.us100_message, A.us100_stop_setting)
    try:
        live.patch_alerts(A, {"lev_btc": 2, "lev_us": 5, "us_stop_sigma": 1.0,
                              "max_spread_bp": {"us100": 3.0, "bitcoin": 50.0}})
        b = {"date": "2026-12-07", "share": 0.5, "close": 43000.0, "long": ["x"] * 5, "short": []}
        body = A.btc_message(0.0, b, 48.0)[1]
        assert "worst day (-39%, 12 March 2020) would cost this position about $8." in body
        assert "worst day" not in A.btc_message(0.75, b, 48.0)[1]           # selling: no worst-case line
    finally:
        A.btc_message, A.us100_message, A.us100_stop_setting = orig


@pytest.mark.skipif(not NDX.exists(), reason="Nasdaq minute panel not present")
def test_alerted_trades_stop_for_the_day_after_the_daily_loss(monkeypatch):
    """Days whose first trade lost and which had more entries, run through the live bracket pass: with a tiny daily
    limit, only the first entry is alerted, then the day-stop message once, and nothing more that day. With the
    limit off, the same days alert every entry."""
    from bestbot_core import engines as EN
    from bot import alerts as A
    from bot import p0 as P
    from qtr import intraday as I
    ndx, _ = I.quality_filter(I.load_histdata("NSXUSD"))
    det = PERF.us_bracket_details(ndx, EN.us_inputs(ndx), 3.0)
    by_day = {}
    for t in det:
        by_day.setdefault(t["date"], []).append(t)
    days = [d for d, ts in by_day.items() if d >= pd.Timestamp("2024-01-01") and len(ts) >= 2 and ts[0]["ret"] < 0
            and P.YahooMinuteFeed.trading_day(d)][:3]
    assert days, "the minute history has days with a losing first trade and a second entry"

    class Feed(P.ReplayFeed):
        def ready(self, s_, date, bar):
            return True

    class Out:
        def __init__(self):
            self.sent = []

        def send(self, title, body, kind, extra=None, push=True):
            self.sent.append(kind)

    feed = Feed({A.SYMBOL: ndx}, pd.read_csv(ROOT / "data/raw/yahoo_SPY.csv", index_col=0, parse_dates=True).index)
    monkeypatch.setattr(A, "LATE", pd.Timedelta(days=1))
    s = {"lev_us": 5, "max_spread_bp": {"us100": 3.0, "bitcoin": 50.0}}
    for limit, stops in ((1e-6, True), (0.0, False)):
        monkeypatch.setattr(B, "daily_limit", lambda: limit)
        for d in days:
            out = Out()
            # index points stand in for QQQ prices here, so a large size keeps whole 0.001 steps in the model result
            B.make_pass(s, 3.0)({}, out, 1e6, feed, pd.Timestamp(f"{d.date()} 16:30", tz="America/New_York"), None, 1.0)
            kinds = out.sent
            if stops:
                assert kinds.count("us100_daily_stop") == 1 and kinds.count("us100") == 1, (d, kinds)
                assert kinds.index("us100_daily_stop") > kinds.index("us100_exit")
                assert kinds[kinds.index("us100_daily_stop") + 1:] == []
            else:
                assert "us100_daily_stop" not in kinds and kinds.count("us100") == len(by_day[d]), (d, kinds)


# =============================================================================== Discord delivery
def test_webhook_failures_are_reported_without_the_url(monkeypatch, capsys):
    from bot import notifier as NT

    class Answer:
        def __init__(self, code, body=None):
            self.status_code, self.body = code, body

        def json(self):
            if self.body is None:
                raise ValueError("no JSON")
            return self.body
    url = "https://discord.com/api/webhooks/123/SECRET-TOKEN"
    monkeypatch.setenv("QTR_WEBHOOK_URL", url)
    n = NT.Notifier({"min_level": "INFO"})
    monkeypatch.setattr(NT.requests, "post", lambda *a, **k: Answer(404, {"message": "Unknown Webhook", "code": 10015}))
    n.send("WARNING", "title", "body")
    seen = capsys.readouterr()
    assert n.last_error == "HTTP 404 (Unknown Webhook)" and "FAILED" in seen.out and "make a new one" in seen.out
    assert "SECRET" not in seen.out + seen.err
    monkeypatch.setattr(NT.requests, "post", lambda *a, **k: Answer(204))
    n.send("WARNING", "title", "body")
    assert n.last_status == 204 and n.last_error is None

    def unreachable(*a, **k):
        raise NT.requests.ConnectionError(f"Max retries exceeded with url: {url}")
    monkeypatch.setattr(NT.requests, "post", unreachable)
    n.send("WARNING", "title", "body")
    seen = capsys.readouterr()
    assert n.last_error == "ConnectionError" and "SECRET" not in seen.out + seen.err


def test_take_profit_is_read_back_and_flagged(tmp_path):
    for mode, want in (("echo", "ok"), ("missing", "missing"), ("off", "differs"), (None, "unread")):
        broker = Broker(tp_back=mode)
        ex, asked, alerts = executor(tmp_path / mode.__str__(), broker)
        ex.target("US Tech 100 momentum", "US100", 0.001, 25000.0, dict(RULES), "entry", stop_frac=0.005,
                  profit_frac=0.015)
        r = rows(tmp_path / mode.__str__())[-1]
        assert r["tp_check"] == want and r["profitLevel_expected"] == pytest.approx(25001.0 + 375.0)
        assert bool(alerts) == (want in ("missing", "differs"))       # the phone hears about a missing or wrong one
        assert r["stop_check"] == "ok"                                 # the stop-loss check is unchanged


def test_portfolio_halt_blocks_new_risk_but_not_exits(tmp_path, monkeypatch):
    monkeypatch.setattr(CC, "PORTFOLIO_HALT", tmp_path / "portfolio_halt.json")
    CC.PORTFOLIO_HALT.write_text("{}")
    broker = Broker(held=[("US100", "D9", "BUY", 0.002)])
    ex, asked, _ = executor(tmp_path, broker)
    ex.target("US Tech 100 momentum", "US100", 0.004, 25000.0, dict(RULES), "add", stop_frac=0.005)
    assert broker.opened == [] and asked == []                     # adding risk: refused before asking
    ex.target("US Tech 100 momentum", "US100", 0.0, 25000.0, dict(RULES), "exit")
    assert broker.closed == ["D9"]                                 # the exit goes through


# =============================================================================== automatic trading (2026-12-15)
def test_a_target_below_one_step_sells_the_step_held(tmp_path):
    """$4 of bitcoin wanted, one 0.0001 step ($4.30) held: rounded down, the target is no bitcoin, so it sells, even
    with your $5 rebalance band (the alerts say "hold none (sell any you have)")."""
    broker = Broker(held=[("BTCUSD", "B1", "BUY", 0.0001)])
    ex, _, _ = executor(tmp_path, broker, rebalance_min_usd=5.0)
    ex.target("Bitcoin trend", "BTCUSD", 4.0 / 43000.0, 43000.0, dict(BTC_RULES), "target 44%")
    assert broker.closed == ["B1"] and broker.opened == []
    broker.held = [("BTCUSD", "B2", "BUY", 0.0001)]                        # $5 wanted rounds to the step held: no order
    assert ex.target("Bitcoin trend", "BTCUSD", 5.0 / 43000.0, 43000.0, dict(BTC_RULES), "target 56%") == []


def test_auto_trade_sends_without_asking_and_reports_every_order(tmp_path):
    broker = Broker()
    ex, asked, alerts = executor(tmp_path, broker, ask=False, auto_trade=True)
    ex.target("US Tech 100 momentum", "US100", 0.001, 25000.0, dict(RULES), "entry", stop_frac=0.005,
              profit_frac=0.015)
    assert asked == [] and len(broker.opened) == 1                         # no typed YES needed
    assert alerts[-1][0] == "BestBot bought 0.001 US100 (demo, not real money)" and "stop-loss at 24876" in alerts[-1][1]
    broker.held = [("US100", "D1", "BUY", 0.001)]
    ex.target("US Tech 100 momentum", "US100", 0.0, 25000.0, dict(RULES), "exit")
    assert broker.closed == ["D1"] and alerts[-1][0] == "BestBot closed your long 0.001 US100 (demo, not real money)"

    off, asked2, alerts2 = executor(tmp_path / "off", Broker(), ask=False)   # switch off: asks, and "no" sends nothing
    off.target("US Tech 100 momentum", "US100", 0.001, 25000.0, dict(RULES), "entry", stop_frac=0.005)
    assert asked2 and off.api.opened == [] and alerts2 == []


def test_auto_trade_alerts_when_an_order_outcome_is_unknown(tmp_path):
    class Down(Broker):
        def open_position(self, *a, **k):
            raise TimeoutError("no answer")

    ex, _, alerts = executor(tmp_path, Down(), ask=False, auto_trade=True)
    ex.target("Bitcoin trend", "BTCUSD", 0.0002, 43000.0, dict(BTC_RULES), "target 100%")
    assert alerts[-1][0] == "BestBot: order outcome unknown" and (tmp_path / "s" / "UNCONFIRMED").exists()


def test_ether_and_xrp_get_the_worst_day_cap_with_their_own_worst_days(tmp_path):
    """2026-12-18: the phone trades ether and XRP like bitcoin, without a stop-loss, under max_btc_stress_loss_usd."""
    broker = Broker(equity=1e6)
    ex, asked, _ = executor(tmp_path, broker, epics={"bitcoin": "BTCUSD", "us100": "US100", "XRP-USD": "XRPUSD"},
                            max_btc_stress_loss_usd=20000.0, max_order_usd=1e6, max_total_usd=1e6)
    rules = {"minDealSize": {"value": 1}, "minSizeIncrement": {"value": 1}, "_lotSize": 1.0, "_bid": 24999.0,
             "_offer": 25001.0}
    ex.target("XRP trend", "XRPUSD", 3.0, 25000.0, dict(rules), "target 100%")
    assert broker.opened[-1]["size"] == 1                                  # one unit loses about $13,750 at -55%
    assert "worst day (-55%)" in asked[-1] and "XRP" in asked[-1]
    assert ex.target("Ether trend", "ETHUSD", 1.0, 25000.0, dict(rules), "target") == []   # no epic set: no order
