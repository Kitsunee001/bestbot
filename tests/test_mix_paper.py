"""Paper test of the 60% index basket + 40% bitcoin trend mix (2026-12-07): the frozen rules, the combination, the
review rule, and an end-to-end run on the saved data. Paper only: nothing here touches an account."""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import btc_leverage as BL
from bestbot_core import mix_paper as MP
from bestbot_core import portfolio as PF

CACHE = [MP.FORWARD / f"yahoo_{tk.replace('^', 'IDX_')}.csv" for tk, *_rest in MP.INDICES.values()]


def test_index_weight_is_capped_volatility_targeting_split_eight_ways():
    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2026-01-01", periods=80)
    calm = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.004, 80)), index=idx)      # about 6% a year: capped at 1
    wild = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.03, 80)), index=idx)       # about 48% a year
    for c in (calm, wild):
        vol = c.pct_change().rolling(20, min_periods=20).std() * math.sqrt(260)
        expect = (np.minimum(1.0, 0.15 / vol) / 8).fillna(0.0)
        assert MP.index_weight(c).to_numpy() == pytest.approx(expect.to_numpy())
    assert MP.index_weight(calm).iloc[-1] == pytest.approx(1 / 8)
    assert MP.index_weight(wild).iloc[-1] < 1 / 8
    assert (MP.index_weight(calm).iloc[:20] == 0).all()           # no position before 20 daily returns


def test_the_mix_is_portfolio_combine_at_forty_percent_bitcoin():
    rng = np.random.default_rng(2)
    idx = pd.date_range("2026-11-01", periods=60, freq="D")
    rb = pd.Series(rng.normal(0, 0.03, 60), index=idx)
    held = pd.Series(rng.choice([0.0, 0.5, 1.0], 60), index=idx)
    ri = pd.Series(rng.normal(0, 0.01, 60), index=idx)
    got = MP.combine(rb, held, ri)
    want = PF.combine(rb, ri, 0.4, held, 1.0, cost=BL.BTC_COST)
    assert got.to_numpy() == pytest.approx(want.to_numpy(), abs=1e-12)


def test_worst_drop_counts_a_first_day_loss():
    assert MP.worst_drop(pd.Series([0.97, 0.97 * 0.98])) == pytest.approx(0.97 * 0.98 - 1)
    assert MP.worst_drop(pd.Series([1.02, 1.05])) == 0.0 and MP.worst_drop(pd.Series(dtype=float)) == 0.0


def test_the_review_rule_and_no_judgement_before_the_first_paper_day():
    v = MP.verdict(0.0, 0.0, 0, pd.Timestamp("2026-12-07"))
    assert v["stays_candidate"] is None and v["status"] == "no paper days yet"
    assert MP.verdict(0.05, -0.10, 30, pd.Timestamp("2027-01-15"))["stays_candidate"] is True
    assert MP.verdict(0.05, -0.30, 30, pd.Timestamp("2027-01-15"))["stays_candidate"] is False
    assert MP.verdict(-0.01, -0.05, 30, pd.Timestamp("2027-01-15"))["stays_candidate"] is False
    assert MP.verdict(0.02, -0.05, 200, pd.Timestamp("2027-07-01"))["status"].startswith("first review passed")


@pytest.mark.skipif(not all(p.exists() for p in CACHE), reason="index data not saved yet (run 'BestBot mix' once)")
def test_end_to_end_on_the_saved_data(tmp_path, monkeypatch):
    monkeypatch.setattr(MP, "OUT", tmp_path / "mix.json")
    monkeypatch.setattr(MP, "STATE", tmp_path / "config.json")
    out = MP.compute(refresh=False, now=pd.Timestamp("2026-12-07"), start=pd.Timestamp("2026-10-01"))
    assert out["days"] > 0 and math.isfinite(out["return"]) and out["worst_drop"] <= 0
    assert len(out["positions_now"]["indices"]) == 8 and out["review"]["stays_candidate"] in (True, False)
    saved = json.loads((tmp_path / "mix.json").read_text())
    assert saved["start"] == "2026-10-01" and saved["config"]["rules_unchanged"] is True
    assert json.loads((tmp_path / "config.json").read_text())["frozen"] == "2026-12-07"
