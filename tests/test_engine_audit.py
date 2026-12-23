"""The backtest engines against the classic errors (2026-12-23 audit): seeing the future, fills that are too good, fees
that are too low. All on made-up prices, so it runs everywhere."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import engines as EN
from bestbot_core import performance as PF
from bestbot_core import portfolio
from qtr import intraday as I
from qtr import metrics


def panel(days=600, seed=1, sub=20):
    """Sessions whose prices are a pure coin toss, minute by minute, with overnight gaps: nothing to earn."""
    rng = np.random.default_rng(seed)
    path = np.cumsum(rng.standard_normal((days, 390 * sub)) * 4e-4 / np.sqrt(sub), axis=1)
    gap, last, rows, prev = rng.normal(0, .007, days), 100.0, [], []
    for i in range(days):
        p = last * np.exp(gap[i] + np.r_[0.0, path[i]])
        prev.append(last if i else np.nan)
        last = p[-1]
        w = np.stack([p[b * sub:(b + 1) * sub + 1] for b in range(390)])
        rows.append((w[:, 0], w.max(1), w.min(1), w[:, -1]))
    O, H, L, C = (np.array(x) for x in zip(*rows))
    return I.IntradayData(pd.bdate_range("2019-01-01", periods=days), O, H, L, C, np.ones_like(C), np.array(prev))


def test_nothing_after_a_bar_changes_what_happened_before_it():
    d = panel(120)
    full = EN.us_bracket_trades(d, EN.us_inputs(d), 3.0)
    day, bar = 80, 200
    e = I.IntradayData(d.dates, *(x.copy() for x in (d.O, d.H, d.L, d.C)), d.V, d.prev_close.copy())
    for x in (e.O, e.H, e.L, e.C):                                  # another future: everything after the bar +5%
        x[day, bar + 1:] *= 1.05
        x[day + 1:] *= 1.05
    e.prev_close[day + 1:] *= 1.05
    inp, inp2 = EN.us_inputs(d), EN.us_inputs(e)
    assert np.array_equal(inp[0][:day + 1], inp2[0][:day + 1], equal_nan=True)      # the band: earlier days only
    assert np.array_equal(inp[1][day, :bar + 1], inp2[1][day, :bar + 1])            # the day's average: earlier bars only
    assert EN.us_bracket_trades(e, inp2, 3.0)[:day] == full[:day]
    pick = lambda x, i: [(t["side"], t["entry"]) for t in PF.us_bracket_details(x, i, 3.0) if t["date"] == d.dates[day]]
    a, b = pick(d, inp), pick(e, inp2)
    before = [t for t in a if t[1] in set(d.O[day, :bar + 1])]
    assert b[:len(before)] == before


def test_a_coin_toss_market_earns_nothing_before_costs_and_loses_the_costs():
    d = panel()
    inp = EN.us_inputs(d)
    for fn in (lambda c, s: EN.us_bracket_trades(d, inp, 3.0, cost=c, slip=s), lambda c, s: EN.us_trades(d, inp, 1.0, cost=c, slip=s)):
        free = np.array([x for t in fn(0.0, 0.0) for x in t])
        assert len(free) > 400 and abs(free.mean()) < 3 * free.std() / len(free) ** .5
        paid = np.array([x for t in fn(1e-4, 1e-4) for x in t])
        assert free.mean() - paid.mean() == pytest.approx(2.5e-4, abs=0.5e-4)        # 2 bp, and 1 bp more on stops


def test_a_gap_through_the_stop_fills_at_the_worse_price_and_the_stop_comes_first():
    d = panel(60)
    i = 30
    d.O[i], d.H[i], d.L[i], d.C[i] = (np.full(390, 100.0) for _ in range(4))
    d.prev_close[i] = 99.0
    inp = EN.us_inputs(d)
    s = inp[0][i, 29]
    d.C[i, 29] = 100 * (1 + s) + 0.5                      # breaks above the band at 10:00
    d.L[i, 40], d.H[i, 40] = 100 * (1 - 1.5 * s), 100 * (1 + 4 * s)  # one minute touches both levels
    x = [t for t in PF.us_bracket_details(d, inp, 3.0) if t["date"] == d.dates[i]][0]
    assert x["kind"] == "stop" and x["exit"] == pytest.approx(100 * (1 - s) * (1 - 1e-4))
    d.O[i, 40] = d.L[i, 40]                                         # it opens below the stop: filled there
    x = [t for t in PF.us_bracket_details(d, inp, 3.0) if t["date"] == d.dates[i]][0]
    assert x["exit"] == pytest.approx(100 * (1 - 1.5 * s) * (1 - 1e-4))


def test_bitcoin_holds_what_was_decided_the_day_before_and_pays_the_published_fee():
    idx = pd.date_range("2024-01-01", periods=5)
    df = pd.DataFrame({"O": 100.0, "H": 100.0, "L": 100.0, "C": [100, 100, 110, 110, 110.0], "share": [0, 1, 1, 0, 0.0], "rf": .05}, index=idx)
    r = EN.btc_daily(df, 1.0, cost=0.0)
    assert r.tolist() == pytest.approx([0, 0, .10, 0, 0])            # decided on day 2's close, earns day 3
    lev = EN.btc_daily(df, 2.0, cost=0.0)
    assert lev.iloc[3] == pytest.approx(-2 * 0.0006164)              # a flat night at 2:1 costs Capital.com's fee


def test_a_loss_from_the_first_day_counts_as_a_drop():
    r = pd.Series([-0.10, 0.05], index=pd.date_range("2024-01-01", periods=2))
    assert portfolio.stats(r)["max_drawdown"] == pytest.approx(-0.10) == metrics.drawdown(r).min()
    assert PF.compounded_drawdown(r) == pytest.approx(-0.10)


def test_the_trade_list_and_the_engine_agree_on_the_1530_exit():
    d = panel(200)
    inp = EN.us_inputs(d)
    a = [t["ret"] for t in PF.us_bracket_details(d, inp, 3.0, gap_min=0.001, last_bar=359)]
    b = [x for t in EN.us_bracket_trades(d, inp, 3.0, gap_min=0.001, last_bar=359) for x in t]
    assert len(a) > 50 and np.allclose(a, b, atol=1e-12)


def test_the_morning_after_a_half_day_uses_the_half_days_close():
    """The panel has no early closes; the live feed has. 2 January is missing here, as a half day would be."""
    d = panel(3)
    d.dates = pd.DatetimeIndex(["2024-01-01", "2024-01-03", "2024-01-04"])
    qqq = pd.Series([400.0, 408.0, 410.0, 411.0], index=pd.date_range("2024-01-01", periods=4))
    old = d.prev_close.copy()
    new, n = EN.true_prev(d, d, qqq)
    assert n == 1 and new[1] == pytest.approx(old[1] * 408 / 400) and new[2] == old[2]
