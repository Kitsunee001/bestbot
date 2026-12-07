"""Every strategy that worked (2026-12-07): the frozen rules of bestbot_core/allstrats.py and the opening-gap filter
option of the US Tech 100 brackets. Paper and alerts only: nothing here touches an account."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import allstrats as AS
from bestbot_core import brackets as B
from bot import p0 as P
from qtr import intraday as I

NDX = ROOT / "data" / "processed" / "nsxusd_rth_HISTDATA.npz"


def bars(close, high=None, low=None):
    idx = pd.date_range("2025-01-01", periods=len(close), freq="B")
    c = pd.Series(close, index=idx, dtype=float)
    return pd.DataFrame({"open": c, "high": c * 1.01 if high is None else high, "low": c * 0.99 if low is None else low,
                         "close": c, "volume": 0.0})


def test_ibs_buys_a_close_near_the_low():
    df = bars([100, 100, 100], high=pd.Series([101, 101, 101.0]).values, low=pd.Series([99, 99, 99.0]).values)
    df.loc[df.index[1], "close"] = 99.2                   # (99.2 - 99) / 2 = 0.1 < 0.2
    s = AS.ibs_signal(df)
    assert list(s) == [0.0, 1.0, 0.0]


def test_rsi2_needs_the_200_day_trend_and_exits_above_the_5_day_average():
    up = list(np.linspace(100, 150, 230))
    df = bars(up + [140, 139, 151])                       # a two-day dip in an uptrend, then a jump
    s = AS.rsi2_signal(df)
    assert s.iloc[-3] == 1.0 or s.iloc[-2] == 1.0          # enters on the dip
    assert s.iloc[-1] == 0.0                              # out once the close is back above the 5-day average
    assert AS.rsi2_signal(bars(list(np.linspace(150, 100, 230)) + [90, 89]))[-2:].sum() == 0   # no trend, no trade


def test_volatility_managed_weight():
    rng = np.random.default_rng(1)
    calm = 100 * np.cumprod(1 + rng.normal(0, 0.003, 60))    # about 5% a year: full weight
    wild = 100 * np.cumprod(1 + rng.normal(0, 0.03, 60))     # about 48% a year: about 15/48
    assert AS.v1_weight(bars(calm)).iloc[-1] == pytest.approx(1.0)
    assert 0.15 < AS.v1_weight(bars(wild)).iloc[-1] < 0.6


def test_12_month_trend_sign_and_volatility_scale():
    rng = np.random.default_rng(2)
    up = 100 * np.cumprod(1 + 0.001 + rng.normal(0, 0.01, 400))
    dn = 100 * np.cumprod(1 - 0.001 + rng.normal(0, 0.01, 400))
    t_up, t_dn = AS.t1_target(bars(up), "indices"), AS.t1_target(bars(dn), "indices")
    assert t_up > 0 > t_dn
    assert abs(t_up) == pytest.approx(0.10 / (0.01 * np.sqrt(260)), rel=0.25)       # 10% / about 16% a year
    assert AS.t1_target(bars(up[:200]), "indices") == 0.0                            # under 300 returns: no position


def test_units_round_down_and_flag_the_minimum():
    assert AS.units_text("ETH", 3.5, 1663.0) == "0.002 units ($3)"
    assert "below the minimum" in AS.units_text("UK100", 50.0, 9800.0)
    assert AS.units_text("BTC", 0.0, 46000.0) == "no position"


@pytest.mark.skipif(not NDX.exists(), reason="Nasdaq minute panel not present")
def test_gap_filter_option_only_removes_entries_against_the_gap():
    ndx, _ = I.quality_filter(I.load_histdata("NSXUSD"))
    cal = pd.read_csv(ROOT / "data/raw/yahoo_SPY.csv", index_col=0, parse_dates=True).index
    feed = P.ReplayFeed({"QQQ": ndx}, cal)
    days = [d for d in ndx.dates if pd.Timestamp("2024-01-02") <= d <= pd.Timestamp("2024-03-29")]
    plain = filtered = skipped_against = 0
    for d in days:
        e0, e1 = B.US100Bracket(feed), B.US100Bracket(feed, gap_min=B.GAP_MIN)
        O = feed.today("QQQ", d)[0]
        pc = feed.prev_close("QQQ", d)
        pc = O[0] if not np.isfinite(pc) else pc
        for k in P.CHECKS:
            r0, r1 = e0.check(d, k), e1.check(d, k)
            if r0 and r0[0] == 0 and r0[1] != 0:
                plain += 1
                gap_ok = r0[1] * (O[0] / pc - 1) > B.GAP_MIN
                if not gap_ok:
                    skipped_against += 1
            if r1 and r1[0] == 0 and r1[1] != 0:
                filtered += 1
                assert r1[1] * (O[0] / pc - 1) > B.GAP_MIN       # every filtered entry has the gap on its side
    assert 0 < filtered < plain and skipped_against > 0


def test_gap_filter_is_off_unless_the_config_turns_it_on(tmp_path, monkeypatch):
    from bestbot_core import live
    cfg = json.loads(live.BOT_CONFIG.read_text())
    assert live.settings()["us100_gap_filter"] == bool(cfg.get("us100_gap_filter", False))
    f = tmp_path / "bot.json"
    f.write_text(json.dumps({**cfg, "us100_gap_filter": True}))
    monkeypatch.setattr(live, "BOT_CONFIG", f)
    assert live.settings()["us100_gap_filter"] is True


def test_backtest_summary_ships_with_the_bot():
    bt = json.loads(AS.BACKTEST.read_text())
    assert "in_sample_warning" in bt and len(bt["portfolios"]) >= 5
    for p in bt["portfolios"].values():
        assert {"training", "validation", "out_of_sample", "full"} <= set(p)
