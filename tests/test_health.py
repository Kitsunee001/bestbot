"""Strategy health (bestbot_core/health.py): each live strategy's drop since 2026-12-07 against its worst backtest drop,
and the one-time warning in the daily summary. Read-only: nothing here changes a signal or trades."""
import sys
import types
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import brackets
from bestbot_core import daily_summary as DS
from bestbot_core import engines as EN
from bestbot_core import health as H


def test_drawdown():
    assert abs(H.drawdown(pd.Series([0.1, -0.2, 0.05])) + 0.2) < 1e-12        # 1.1 -> 0.88: -20%
    assert abs(H.drawdown(pd.Series([-0.1])) + 0.1) < 1e-12           # the starting value counts as a peak
    assert H.drawdown(pd.Series([0.02, 0.01])) == 0.0 and H.drawdown(pd.Series(dtype=float)) == 0.0


def test_backtest_worsts():
    assert round(H.worst_in_backtest("P1 bitcoin trend"), 3) == -0.372
    assert round(H.worst_in_backtest("P2 ether + XRP trend"), 3) == -0.313
    assert round(H.worst_in_backtest("Q2 US100 brackets + gap filter (1x)"), 3) == -0.067


def row(key="us100", drop=-0.10, limit=-0.067):
    return {"key": key, "name": "US Tech 100 brackets", "days": 30, "drop": drop, "worst_backtest": limit,
            "breached": drop < limit}


def test_warn_once_then_rearm():
    st = {}
    assert [r["key"] for r in H.new_breaches([row()], st)] == ["us100"]
    assert H.new_breaches([row(drop=-0.12)], st) == []                  # still past it: no second warning
    assert H.new_breaches([row(drop=-0.03)], st) == [] and st["health_warned"] == []   # recovered: re-armed
    assert [r["key"] for r in H.new_breaches([row(drop=-0.08)], st)] == ["us100"]


def test_summary_line_and_warning_text():
    ok = H.summary_line([row(drop=-0.02)])
    assert "US Tech 100 brackets -2% (backtest worst -7%)" in ok and ok.endswith("all inside their tested range.")
    assert H.summary_line([row()]).endswith("PAST its backtest worst: US Tech 100 brackets.")
    title, body = H.warning(row())
    assert "dropped more than in its backtest" in title and "-10%" in body and "-7%" in body


def test_check_on_saved_data():
    rows = H.check({"alt_coins": {"ETH-USD": 0.075, "XRP-USD": 0.075}, "us100_gap_filter": True, "us100_target_r": 3})
    assert [r["key"] for r in rows] == ["btc", "alts", "us100"]
    assert all(r["drop"] <= 0 and r["worst_backtest"] < 0 for r in rows)
    keys = [r["key"] for r in H.check({"us100_target_r": 3})]
    assert keys == ["btc", "us100"]                                     # no alt coins set: no alt row


def test_engine_gap_filter_matches_the_live_alerts():
    from bot import variant_paper as VP
    panel, _ = VP.load_panel()
    i = list(pd.DatetimeIndex(panel.dates)).index(pd.Timestamp("2026-12-03"))
    inp = EN.us_inputs(panel)
    off = EN.us_bracket_trades(panel, inp, 3.0, 1.0)
    on = EN.us_bracket_trades(panel, inp, 3.0, 1.0, gap_min=brackets.GAP_MIN)
    assert len(off[i]) == 1 and len(on[i]) == 0       # the live replay of that day sent no entry (gap filter)
    assert all(len(a) <= len(b) for a, b in zip(on, off))


def test_daily_summary_carries_health_and_warns_once(tmp_path):
    log = tmp_path / "alerts.jsonl"
    log.write_text("")
    A = types.SimpleNamespace(LOG=log, save_state=lambda st: None,
                              P=types.SimpleNamespace(CHECKS=list(range(12)),
                                                      YahooMinuteFeed=types.SimpleNamespace(trading_day=lambda d: True)))
    sent, clock = [], {"t": pd.Timestamp("2026-12-10 21:31", tz="UTC")}

    class Out:
        def send(self, title, body, kind, extra=None, push=True):
            sent.append((kind, title, body))

    DS.install(A, {}, now=lambda: clock["t"], out=Out(), checker=lambda s: [row()])
    st = {}
    A.save_state(st)
    assert [k for k, _, _ in sent] == ["daily_summary", "health_warning"]
    assert "PAST its backtest worst" in sent[0][2]
    clock["t"] = pd.Timestamp("2026-12-11 21:31", tz="UTC")
    A.save_state(st)
    assert [k for k, _, _ in sent] == ["daily_summary", "health_warning", "daily_summary"]
