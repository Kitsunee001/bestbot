"""BestBot engines: at 1x they reproduce the tested research rules exactly; leverage, fees and stop-outs behave."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import engines as EN
from bestbot_core import portfolio as PF
from qtr import intraday as I

NDX = ROOT / "data" / "processed" / "nsxusd_rth_HISTDATA.npz"


@pytest.fixture(scope="module")
def ndx():
    d, _ = I.quality_filter(I.load_histdata("NSXUSD"))
    return d, EN.us_inputs(d)


@pytest.mark.skipif(not NDX.exists(), reason="Nasdaq minute panel not copied")
@pytest.mark.parametrize("stop_k", [None, 1.0])
def test_us_sleeve_at_1x_reproduces_a_run(ndx, stop_k):
    d, inp = ndx
    ref, _ = EN.research_stops().a_run(d, inp, stop_k=stop_k)
    sums = np.array([sum(t) for t in EN.us_trades(d, inp, stop_k)])
    np.testing.assert_allclose(sums, ref.to_numpy(), atol=1e-12)
    assert (ref != 0).sum() > 2000


@pytest.mark.skipif(not NDX.exists(), reason="Nasdaq minute panel not copied")
def test_us_margin_stop_outs_at_high_leverage(ndx):
    d, inp = ndx
    sub = d.subset((d.dates >= "2020-02-01") & (d.dates <= "2020-04-30"))
    r100 = EN.us_daily(sub, EN.us_inputs(sub), leverage=100)
    assert (r100 <= -0.49).any()                       # a 0.5% move against the entry halves the sleeve
    assert (r100 >= -1.0).all()


def test_btc_sleeve_at_1x_reproduces_version_b():
    df, b = EN.btc_inputs()
    r = EN.btc_daily(df, 1.0)
    np.testing.assert_allclose(r.to_numpy(), b.to_numpy(), atol=1e-12)
    assert (b != 0).sum() > 1000


def test_btc_leverage_pays_fees_and_gets_stopped_out():
    df, b = EN.btc_inputs()
    r20, held = EN.btc_daily(df, 20.0, with_held=True)
    assert len(r20) == len(df) and len(held) == len(df) and (r20 >= -1.0).all()
    assert (r20 <= -0.45).sum() > 5                     # stop-outs halve the sleeve on big down days
    r2 = EN.btc_daily(df, 2.0)
    r2_nofee = EN.btc_daily(df, 2.0, fee_spread=-1.0)  # a negative spread cancels most of the fee: returns rise
    assert r2_nofee.sum() > r2.sum()


def test_combine_single_sleeves_and_costs():
    idx = pd.date_range("2024-01-01", "2024-03-31")
    rb = pd.Series(0.01, index=idx)
    ru = pd.Series(-0.005, index=idx[idx.day_of_week < 5])
    np.testing.assert_allclose(PF.combine(rb, ru, 1.0).to_numpy(), rb.to_numpy())
    alone = PF.combine(rb, ru, 0.0)
    assert np.isclose((1 + alone).prod(), (1 + ru).prod())
    mixed = PF.combine(rb, ru, 0.5, lev_btc=2.0)
    assert (1 + mixed).prod() < (1 + PF.combine(rb, ru, 0.5, cost=0.0)).prod()   # rebalancing costs something
