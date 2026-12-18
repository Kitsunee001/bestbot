"""Gold and silver trend paper test (bestbot_core/metals_paper.py, 2026-12-18)."""
import numpy as np
import pandas as pd

from bestbot_core import metals_paper as M


def frame(path):
    idx = pd.bdate_range("2025-01-01", periods=len(path))
    c = pd.Series(path, index=idx)
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 0.0})


def test_only_days_after_the_start_count_and_an_uptrend_earns():
    n = 520                                                   # about two years of a steady 0.1% a day rise
    path = 100 * np.cumprod(np.full(n, 1.001))
    res = M.compute({"GLD": frame(path), "SLV": frame(path)})
    assert res["sessions"] == sum(frame(path).index > M.START)
    assert min(res["share"].values()) > 0.5                   # most trend rules long
    assert res["return"] > 0 and res["worst_drop"] == 0.0


def test_summary_line():
    assert M.summary_line({"sessions": 0}) == "Paper test, gold and silver trend: starts after 18 December."
    line = M.summary_line({"return": 0.012, "worst_drop": -0.004, "sessions": 9, "share": {"GLD": 1.0, "SLV": 5 / 9}})
    assert line == ("Paper test since 18 Dec, gold and silver trend (1:1, with fees): +1.20% over 9 sessions, worst "
                    "drop -0.40%; now holding GLD 100%, SLV 56%.")
