"""Unit, look-ahead and cost tests for iteration 39's research code. Run: python -m pytest research/iteration_39/tests -q"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from lib import costs as C, evaluate as E, hold, hourly as Hr, intraday, predict  # noqa: E402


def frame(n=300, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2019-01-01", periods=n)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    opn = close * np.exp(rng.normal(0, 0.003, n))
    f = pd.DataFrame({"open": opn, "close": close}, index=idx)
    f["cc"] = f["close"].pct_change()
    f["oc"] = f["close"] / f["open"] - 1
    f["gap"] = f["open"] / f["close"].shift() - 1
    f["sd20"] = f["cc"].rolling(20).std().shift()
    f["rf"], f["nights"] = 0.02, f.index.to_series().diff().dt.days.fillna(1).astype(float)
    return f


def test_open_to_close_costs_both_sides():
    f = frame()
    side = pd.Series(1.0, index=f.index)
    r, t = intraday.open_to_close(f, side)
    assert np.allclose(r.values, f["oc"].values - 2 * C.INDEX_SIDE, equal_nan=False)
    r2, _ = intraday.open_to_close(f, side, 2.0)
    assert np.allclose(r - r2, 2 * C.INDEX_SIDE)


def test_close_to_close_uses_yesterdays_decision_and_charges_financing():
    f = frame()
    pos = pd.Series(0.0, index=f.index)
    pos.iloc[10] = 1.0                                      # decided at close 10 -> earns day 11 only
    r, t = hold.close_to_close(f, pos)
    assert r.iloc[10] == 0.0
    fee = (0.02 + C.INDEX_FEE_SPREAD) / 360 * f["nights"].iloc[11]
    assert r.iloc[11] == pytest.approx(f["cc"].iloc[11] - C.INDEX_SIDE - fee)
    assert r.iloc[12] == pytest.approx(-C.INDEX_SIDE)       # closing trade
    assert len(t) == 1


def test_no_lookahead_in_gap_signal():
    """Changing the future must not change today's signal inputs."""
    f = frame()
    g = f.copy()
    g.loc[g.index[200]:, ["close", "open"]] *= 1.5
    g["cc"] = g["close"].pct_change()
    g["sd20"] = g["cc"].rolling(20).std().shift()
    assert np.allclose(f["sd20"].iloc[:200].dropna(), g["sd20"].iloc[:200].dropna())
    assert (f["sd20"].iloc[:200].dropna().index == g["sd20"].iloc[:200].dropna().index).all()


def test_weekly_holds_last_weekday_signal():
    idx = pd.bdate_range("2024-01-01", periods=15)
    s = pd.Series(np.arange(15, dtype=float), index=idx)
    w = hold.weekly(s)
    assert w.loc["2024-01-05"] == 4 and w.loc["2024-01-08"] == 4 and w.loc["2024-01-12"] == 9


def test_hourly_engine_short_fee_and_costs():
    idx = pd.date_range("2024-01-01", periods=48, freq="h")
    h = pd.DataFrame({"ret": 0.0}, index=idx)
    pos = pd.Series(-1.0, index=idx)
    daily, trades = Hr.run(h, pos)
    total = (1 + daily).prod() - 1
    assert total == pytest.approx((1 - C.BTC_SIDE) * (1 - C.BTC_SHORT_NIGHT) ** 2 - 1, rel=1e-9)


def test_window_mask_wraps_the_week():
    idx = pd.date_range("2024-01-05", periods=24 * 4, freq="h")    # Fri..Mon
    m = Hr.window_mask(idx, (4, 16), (0, 0))
    assert not m.loc["2024-01-05 15:00"] and m.loc["2024-01-05 16:00"] and m.loc["2024-01-07 23:00"]
    assert not m.loc["2024-01-08 00:00"]


def test_holm_and_bootstrap():
    adj = E.holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adj["a"] == pytest.approx(0.03) and adj["c"] == pytest.approx(0.06) and adj["b"] == pytest.approx(0.06)
    rng = np.random.default_rng(1)
    idx = pd.date_range("2020-01-01", periods=1000)
    assert E.boot_p(pd.Series(rng.normal(0.002, 0.01, 1000), index=idx)) < 0.01
    assert E.boot_p(pd.Series(rng.normal(-0.002, 0.01, 1000), index=idx)) > 0.9


def test_family_picks_on_training_only():
    idx = pd.date_range("2018-01-01", "2026-06-30", freq="B")
    good_train = pd.Series(np.where(idx < "2021-01-01", 0.001, -0.001), index=idx) + 0.0001 * np.sin(np.arange(len(idx)))
    good_later = -good_train
    fam = E.Family("T", "test", {"a": lambda m: (good_train, None), "b": lambda m: (good_later, None)})
    res = E.run_family(fam)
    assert res["pick"] == "a"
    assert E.verdict(res, 0.01) == "Rejected"


def test_dm_test_detects_better_model():
    rng = np.random.default_rng(3)
    e0 = pd.Series(rng.normal(0, 1, 500))
    e1 = pd.Series(rng.normal(0, 0.8, 500))
    assert predict.dm_test(e0, e1)["p_new_not_better"] < 0.01


def test_order_log_report_on_synthetic_log(tmp_path):
    spec = importlib.util.spec_from_file_location("olr", HERE / "scripts" / "m1_order_log_report.py")
    olr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(olr)
    rows = []
    for i in range(40):
        rows.append({"epic": "BTCUSD", "dealStatus": "ACCEPTED", "side": "BUY" if i % 2 else "SELL", "action": "OPEN",
                     "decided_utc": f"2026-12-{8 + i % 10:02d}T00:00:0{i % 10}.000+00:00",
                     "sent_utc": f"2026-12-{8 + i % 10:02d}T00:00:1{i % 10}.000+00:00", "wait_s": 10, "latency_ms": 300,
                     "spread_bp": 7 + i % 3, "slippage_bp": 0.5 * (i % 4), "size": 0.001 * (1 + i % 2),
                     "vs_decision_bp": 4.0})
    rows.append({"epic": "BTCUSD", "dealStatus": "REJECTED", "side": "BUY"})
    p = tmp_path / "orders.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in rows))
    rep = olr.report(olr.load(p))
    assert rep["orders"] == 41 and rep["status_counts"]["REJECTED"] == 1
    a = rep["markets"]["BTCUSD"]["all"]
    assert a["measured"] == 40 and a["enough_to_judge"]
    assert a["slippage_bp_mean"] == pytest.approx(0.75)
    assert a["cost_vs_mid_bp_mean"] == pytest.approx(0.75 + np.mean([7 + i % 3 for i in range(40)]) / 2)


CACHE = HERE / "data" / "yahoo" / "QQQ.csv"


@pytest.mark.skipif(not CACHE.exists(), reason="data not downloaded (run scripts/00_fetch_data.py)")
def test_cached_data_integrity():
    from lib import data as D
    for s in ("QQQ", "SPY", "^GDAXI", "IEF"):
        d = D.yahoo_daily(s)
        assert not d.index.duplicated().any() and d.index.is_monotonic_increasing
        assert (d[["open", "high", "low", "close"]].dropna() > 0).all().all()
    f = D.binance_funding("BTCUSDT", "2019-09", "2026-11")
    assert f["funding"].abs().max() <= 0.003 + 1e-12          # Binance's cap
    assert (f.index.to_series().diff().dropna().dt.total_seconds().div(3600).round() == 8).all()  # ms jitter
