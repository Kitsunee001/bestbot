"""Bitcoin 1:1 vs 2:1 on paper (2026-12-07): fees, margin, sizes, the frozen decision rule, and agreement with the
backtest engines. Paper only: nothing here touches an account."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import btc_leverage as BL
from bestbot_core import portfolio as PF
from bestbot_core import performance as PERF


def bars(closes, share):
    idx = pd.date_range("2026-01-01", periods=len(closes), freq="D")
    c = np.asarray(closes, float)
    return pd.DataFrame({"O": c, "H": c * 1.001, "L": c * 0.999, "C": c, "share": share, "rf": 0.03}, index=idx)


def test_the_overnight_fee_is_charged_above_1x_only():
    df = bars(np.linspace(100, 110, 11), 1.0)
    one, two = BL.btc_sleeve(df, 1.0), BL.btc_sleeve(df, 2.0)
    assert (one["fee"] == 0).all()
    held = two["held"] > 0
    assert two.loc[held, "fee"].to_numpy() == pytest.approx(np.full(held.sum(), 2 * BL.BTC_FEE_NIGHT))
    r = df["C"].pct_change().to_numpy()
    # day 2 holds the whole position at 2:1 with no change in size: the price move twice, minus one night's fee
    assert two["ret"].iloc[2] == pytest.approx(2 * r[2] - 2 * BL.BTC_FEE_NIGHT)
    # entering costs the trading cost on the notional, at each leverage
    assert one["trading"].iloc[1] == pytest.approx(BL.BTC_COST) and two["trading"].iloc[1] == pytest.approx(2 * BL.BTC_COST)


def test_the_account_matches_portfolio_combine():
    rng = np.random.default_rng(7)
    idx = pd.date_range("2026-11-20", periods=60, freq="D")
    sleeve = pd.DataFrame({"ret": rng.normal(0, 0.03, 60), "held": rng.choice([0.0, 0.5, 1.0], 60),
                           "fee": 0.0, "trading": 0.0}, index=idx)
    us_idx = idx[idx.day_of_week < 5]
    r_us = pd.Series(rng.normal(0, 0.01, len(us_idx)), index=us_idx)
    traded = pd.Series(True, index=us_idx)
    for lev in (1.0, 2.0):
        acc = BL.account(sleeve, r_us, traded, 0.6, lev, 5.0)
        ref = PF.combine(sleeve["ret"], r_us, 0.6, sleeve["held"], lev, cost=BL.BTC_COST)
        assert acc["ret"].to_numpy() == pytest.approx(ref.reindex(acc.index).to_numpy(), abs=1e-12)


def test_same_weight_same_margin_double_exposure():
    df = bars(np.full(5, 100.0), 1.0)
    empty_us = pd.Series(dtype=float)
    a1 = BL.account(BL.btc_sleeve(df, 1.0), empty_us, pd.Series(dtype=bool), 0.6, 1.0, 5.0)
    a2 = BL.account(BL.btc_sleeve(df, 2.0), empty_us, pd.Series(dtype=bool), 0.6, 2.0, 5.0)
    d = a1.index[1]
    assert a1.loc[d, "btc_margin"] == pytest.approx(0.6) and a2.loc[d, "btc_margin"] == pytest.approx(0.6)
    assert a1.loc[d, "btc_value"] == pytest.approx(0.6) and a2.loc[d, "btc_value"] == pytest.approx(1.2)


def test_worst_drop_counts_a_loss_on_the_first_day():
    assert BL.worst_drop(pd.Series([0.97, 0.9506])) == pytest.approx(-0.0494)
    assert BL.worst_drop(pd.Series([1.02, 1.05])) == 0.0 and BL.worst_drop(pd.Series(dtype=float)) == 0.0


def test_sizes_round_down_and_never_up():
    s2 = BL.sizes(20.0, 0.6, 1.0, 46409.0, 2.0)      # wants $24: five 0.0001 steps of $4.64
    s1 = BL.sizes(20.0, 0.6, 1.0, 46409.0, 1.0)      # wants $12: two steps
    assert s2["btc"] == pytest.approx(0.0005) and s1["btc"] == pytest.approx(0.0002)
    assert s2["margin_usd"] == pytest.approx(s2["value_usd"] / 2) and s1["margin_usd"] == pytest.approx(s1["value_usd"])
    assert s1["fee_per_night_usd"] == 0 and s2["fee_per_night_usd"] == pytest.approx(s2["value_usd"] * BL.BTC_FEE_NIGHT)
    assert BL.sizes(20.0, 0.6, 0.3, 46409.0, 1.0)["btc"] == 0      # $3.60 wanted: below one step, so no position


def test_the_frozen_rule():
    a = {"leverage": 2.0, "days": 30, "return": 0.10, "worst_drop": -0.30}
    b = {"leverage": 1.0, "days": 30, "return": 0.05, "worst_drop": -0.12}
    v = BL.verdict(a, b, pd.Timestamp("2027-01-15"))
    assert v["preferred"] == "1:1" and v["status"].startswith("provisional")
    a2 = {**a, "return": 0.40, "worst_drop": -0.20}
    assert BL.verdict(a2, b, pd.Timestamp("2027-07-01"))["preferred"] == "2:1"
    assert BL.verdict({**a, "days": 0}, b, pd.Timestamp("2026-12-07"))["status"] == "no paper days yet"


def test_trades_report_result_and_giveback_at_each_leverage():
    df = bars([100, 100, 110, 121, 100, 100, 100], [0, 1, 1, 1, 0, 0, 0])
    sl = {L: BL.btc_sleeve(df, L) for L in (2.0, 1.0)}
    closed, open_ = BL.episodes(sl)
    assert len(closed) == 1 and open_ is None
    e = closed[0]
    g1 = np.prod(1 + sl[1.0]["ret"].iloc[2:6].to_numpy())     # day 2 entry .. day 5, the exit day
    assert e["result"]["1"] == pytest.approx(g1 - 1)
    assert e["giveback"]["2"] > e["giveback"]["1"] > 0


def test_overnight_charges_are_counted_apart_and_read_back(tmp_path):
    txs = [{"dateUtc": "2026-12-08T22:00:00", "transactionType": "SWAP", "size": "-0.03", "instrumentName": "Bitcoin/USD",
            "currency": "EUR"},
           {"dateUtc": "2026-12-09T22:00:00", "transactionType": "SWAP", "size": "-0.02", "instrumentName": "Bitcoin/USD"}]
    v = PERF.real_view(txs, {"BTCUSD": "Bitcoin/USD"})
    assert v["BTCUSD"]["overnight"] == pytest.approx(-0.05) and v["BTCUSD"]["overnight_charges"] == 2
    log = tmp_path / "performance.json"
    log.write_text(json.dumps({"run_utc": "2026-12-10T09:00:00+00:00", "since": "2026-12-07", "real": v}))
    act = BL.actual_overnight(log)
    assert act["amount"] == pytest.approx(-0.05) and act["charges"] == 2 and act["currency"] == "EUR"
    assert "not read yet" in BL.actual_overnight(tmp_path / "missing.json")["note"]
    none = PERF.real_view(txs[:0], {"BTCUSD": "Bitcoin/USD"})            # no bitcoin rows at all: zero, not "re-run"
    log.write_text(json.dumps({"run_utc": "2026-12-10T09:00:00+00:00", "since": "2026-12-07", "real": none}))
    assert BL.actual_overnight(log)["charges"] == 0


def test_the_backtest_reference_reproduces_the_research():
    """CFD_RESEARCH_REPORT.md, 2023-01..2026-11 with Capital.com's fee: 1:1 +19.9% a year, worst -21%; 2:1 +18.2%,
    worst -46% (quant-trend-research/results/cfd/existing_btc.json)."""
    from bestbot_core import engines as EN
    from bot import crypto_trend_paper as CT
    df, _ = EN.btc_inputs(CT.fetch_forward("BTC-USD", refresh=False)[0])
    for lev, cagr, dd in ((1.0, 0.19885, -0.21377), (2.0, None, -0.46)):
        r = BL.btc_sleeve(df, lev)["ret"].loc["2023-01-01":"2026-11-30"]
        st = PF.stats(r)
        if cagr is not None:
            assert st["cagr"] == pytest.approx(cagr, abs=0.003)
        assert st["max_drawdown"] == pytest.approx(dd, abs=0.01)


def test_the_comparison_runs_on_saved_data(tmp_path, monkeypatch):
    monkeypatch.setattr(BL, "OUT", tmp_path / "btc_leverage.json")
    out = BL.compute(refresh=False, now=pd.Timestamp("2026-12-07"), start=pd.Timestamp("2026-10-01"))
    a, b = out["accounts"]["2"], out["accounts"]["1"]
    assert a["days"] == b["days"] > 0 and a["btc_days"] == b["btc_days"]
    assert b["overnight_fees_usd"] == 0 and a["overnight_fees_usd"] > 0
    assert a["margin_avg_held"] == pytest.approx(b["margin_avg_held"], rel=0.05)
    assert a["exposure_avg_held"] == pytest.approx(2 * b["exposure_avg_held"], rel=0.05)
    assert json.loads((tmp_path / "btc_leverage.json").read_text())["start"] == "2026-10-01"


def test_paper_worst_drop_starts_from_the_starting_value():
    """bestbot_core/paper.py: a loss on the first paper day counts (fixed 2026-12-07, before any paper day)."""
    eq = (1 + pd.Series([-0.03, -0.02, 0.01])).cumprod()
    dd = float((eq / eq.cummax().clip(lower=1.0) - 1).clip(upper=0.0).min())
    assert dd == pytest.approx(0.97 * 0.98 - 1) and dd == pytest.approx(BL.worst_drop(eq))
    src = (ROOT / "bestbot_core" / "paper.py").read_text()
    assert "eq.cummax().clip(lower=1.0)" in src


def test_btc_leverage_in_bot_json_replaces_the_profiles_bitcoin_leverage(tmp_path, monkeypatch):
    from bestbot_core import live
    cfg = {k: v for k, v in json.loads(live.BOT_CONFIG.read_text()).items()
           if k not in ("btc_leverage", "btc_weight", "alt_coins", "us100_gap_filter")}
    f = tmp_path / "bot.json"
    monkeypatch.setattr(live, "BOT_CONFIG", f)
    f.write_text(json.dumps({**cfg, "profile": "balanced", "btc_leverage": 1, "account_usd": 20}))
    s = live.settings()
    assert s["lev_btc"] == 1 and s["profile_lev_btc"] == 2 and s["btc_leverage_set"]
    assert s["btc_usd"] == pytest.approx(20 * 0.6) and s["w_btc"] == 0.6 and s["lev_us"] == 5
    assert s["us100_usd"] == pytest.approx(20 * 0.4 * 5)                  # US Tech 100 unchanged
    assert live.settings("balanced")["lev_btc"] == 2                      # a profile chosen with --profile keeps its own
    for bad in (0, -1, "1", True):
        f.write_text(json.dumps({**cfg, "profile": "balanced", "btc_leverage": bad}))
        with pytest.raises(SystemExit):
            live.settings()
    f.write_text(json.dumps({**cfg, "profile": "balanced"}))             # no line: the profile's 2:1
    assert live.settings()["lev_btc"] == 2 and not live.settings()["btc_leverage_set"]


def test_the_comparison_labels_the_live_leverage():
    assert BL.label(1.0, 1) == "1:1 (live)" and BL.label(2.0, 1) == "2:1 (paper only)"
    assert BL.label(2.0, 2) == "2:1 (live)"
