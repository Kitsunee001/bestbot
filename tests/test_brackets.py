"""US Tech 100 brackets (iteration 25): the streaming engine and the backtest engine reproduce the research exactly;
alerts and orders carry the stop-loss and the take-profit."""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import brackets as B
from bestbot_core import engines as EN
from bot import capital_com as CC
from bot import p0 as P
from qtr import intraday as I

NDX = ROOT / "data" / "processed" / "nsxusd_rth_HISTDATA.npz"


def it25():
    spec = importlib.util.spec_from_file_location("it25_brackets", ROOT / "research" / "stops" / "02_brackets.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.skipif(not NDX.exists(), reason="Nasdaq minute panel not present")
def test_streaming_bracket_engine_reproduces_iteration_25():
    research = it25()
    ndx, _ = I.quality_filter(I.load_histdata("NSXUSD"))
    cal = pd.read_csv(ROOT / "data/raw/yahoo_SPY.csv", index_col=0, parse_dates=True).index
    feed = P.ReplayFeed({"QQQ": ndx}, cal)
    days = [d for d in ndx.dates if pd.Timestamp("2023-06-01") <= d <= pd.Timestamp("2024-12-31")]
    cost, slip, got, exits = 1e-4, 1e-4, {}, {"stop": 0, "target": 0}
    for d in days:
        eng = B.US100Bracket(feed, stop_k=1.0, target_r=3.0)
        O, H, L, C = feed.today("QQQ", d)
        ret, entry = 0.0, np.nan
        for k in P.CHECKS:
            res = eng.check(d, k)
            if res is None:
                continue
            old, new, info = res
            if info["exit"]:
                bar, fill, kind, level = info["exit"]
                fill = fill * (1 - old * slip) if kind == "stop" else fill
                ret += old * (fill / entry - 1) - cost
                old, exits[kind] = 0, exits[kind] + 1
            if new != 0 and old == 0:
                entry = O[k + 1]
                ret -= cost
        if eng.pos != 0:
            hit = eng.bracket_hit(O, H, L, len(C) - 1)
            px = C[-1] if hit is None else (hit[1] * (1 - eng.pos * slip) if hit[2] == "stop" else hit[1])
            ret += eng.pos * (px / entry - 1) - cost
        got[d] = ret
    ref, _ = research.us_bracket(ndx, research.E.a_inputs(ndx), 3)
    r = ref.loc[days[0]:days[-1]]
    e = pd.Series(got).reindex(r.index).fillna(0.0)
    assert exits["stop"] > 50 and exits["target"] > 10
    np.testing.assert_allclose(e.values, r.values, atol=1e-12)


@pytest.mark.skipif(not NDX.exists(), reason="Nasdaq minute panel not present")
def test_backtest_bracket_engine_reproduces_iteration_25():
    research = it25()
    d, _ = I.quality_filter(I.load_histdata("NSXUSD"))
    inp = EN.us_inputs(d)
    ref, _ = research.us_bracket(d, inp, 3)
    sums = np.array([sum(t) for t in EN.us_bracket_trades(d, inp, 3.0)])
    np.testing.assert_allclose(sums, ref.to_numpy(), atol=1e-12)


def test_entry_alert_gives_stop_and_target_in_points():
    s = {"lev_us": 5, "max_spread_bp": {"us100": 3.0, "bitcoin": 50.0}}
    info = {"time": "10:30", "price": 654.55, "upper": 650.0, "lower": 640.0, "average": 648.0, "sigma": 0.0043}
    title, body = B.entry_message(1, info, 40.0, 1.0, 3.0, s)
    assert title == "US Tech 100: BUY (go long) now"
    assert "Set a stop-loss 116 points and a take-profit 347 points" in body and "1:3" in body
    assert "0.001 US Tech 100 contract" in body and "closes itself" in body
    title, body = B.entry_message(-1, info, 18.0, 1.0, 3.0, s)
    assert "skip this trade" in body and "take-profit" not in body


class FakeAPI:
    env_name = "demo"

    def __init__(self):
        self.opened = []

    def positions(self):
        return []

    def market(self, epic):
        return {"snapshot": {"bid": 99.99, "offer": 100.01}}

    def accounts(self):
        return [{"preferred": True, "balance": {"balance": 100.0, "profitLoss": 0.0}}]

    def open_position(self, epic, direction, size, stop_distance=None, profit_distance=None):
        self.opened.append({"epic": epic, "direction": direction, "size": size, "stop": stop_distance,
                            "profit": profit_distance})
        return {"dealStatus": "ACCEPTED", "dealReference": "o_1", "dealId": "D1", "level": 100.0}


def test_orders_carry_stop_and_take_profit(tmp_path):
    api, asked = FakeAPI(), []
    ex = CC.Executor(api, {**CC.DEFAULTS, "max_order_usd": 100, "max_total_usd": 100},
                     ask=lambda prompt, t: asked.append(prompt) or True, state_dir=tmp_path / "s",
                     order_log=tmp_path / "orders.jsonl")
    rules = {"minDealSize": {"value": 0.001}, "minSizeIncrement": {"value": 0.001}, "_decimals": 1,
             "minStopOrProfitDistance": {"unit": "PERCENTAGE", "value": 0.1}}
    ex.target("US Tech 100 momentum", "US100", 0.2, 100.0, rules, "entry", stop_frac=0.005, profit_frac=0.015)
    assert api.opened == [{"epic": "US100", "direction": "BUY", "size": 0.2, "stop": 0.5, "profit": 1.5}]
    assert "stop-loss 0.5 points (0.50%)" in asked[-1] and "take-profit 1.5 points (1.50%)" in asked[-1]


def test_replay_of_a_saved_day_sends_entry_and_exit():
    from bestbot_core import replay
    sent = replay.replay("2026-12-04")
    kinds = [k for k, _, _ in sent]
    assert "us100" in kinds and "us100_exit" in kinds
    entry = next(b for k, _, b in sent if k == "us100")
    assert "Set a stop-loss" in entry and "take-profit" in entry


@pytest.mark.parametrize("end", ["16:00", "15:30"])
def test_flat_at_1530_opens_nothing_at_the_last_check_and_closes_at_1530(end, monkeypatch):
    """us100_exit_time "15:30" (2026-12-18): no entry at the 15:30 check; an open trade closes from 15:30 on."""
    from bestbot_core import live
    from bot import alerts as A

    def check(self, date, k):                        # a long at 15:00 or at 15:30, nothing else
        old, self.pos = self.pos, (1 if k in (want_k, ) and self.pos == 0 else self.pos)
        if self.pos and self.entry_bar is None:
            self.entry_bar, self.entry_sigma = k + 1, 0.005
        self.last_bar = k + 1
        return old, self.pos, {"time": P.check_time(k), "price": 600.0, "upper": 599.0, "lower": 590.0,
                               "average": 595.0, "sigma": 0.005, "exit": None, "stopped": None}

    class Feed:
        def ready(self, *a):
            return True

    monkeypatch.setattr(B.US100Bracket, "check", check)
    monkeypatch.setattr(A, "trade", lambda *a, **k: None)
    s = {**live.settings(), "us100_exit_time": end, "us100_gap_filter": False}
    for want_k, at in ((359, "15:30"), (329, "15:00")):
        sent = []
        out = type("O", (), {"send": lambda self, t, b, k, e=None, push=True: sent.append((k, t))})()
        st = {}
        now = pd.Timestamp("2026-12-17 15:36" if end == "15:30" else "2026-12-17 15:46", tz="America/New_York")
        B.make_pass(s)(st, out, 40.0, Feed(), now, None, 1.0)
        entries = [t for k, t in sent if k == "us100"]
        closes = [t for k, t in sent if k == "us100_close"]
        if at == "15:30" and end == "15:30":
            assert entries == [] and closes == [] and st["us_pos"] == 0
        else:
            assert len(entries) == 1 and len(closes) == 1 and st["us_pos"] == 0
            assert ("15:30 NY" in closes[0]) == (end == "15:30")
