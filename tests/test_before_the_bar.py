"""research/iteration_48/02_before_the_bar.py: the early decision uses only earlier ticks, and fills come later."""
import importlib.util
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_s = importlib.util.spec_from_file_location("before_the_bar", ROOT / "research" / "iteration_48" / "02_before_the_bar.py")
B = importlib.util.module_from_spec(_s)
_s.loader.exec_module(B)


def test_a_jump_two_seconds_before_the_bar_is_missed_early_and_the_fill_is_the_later_tick(monkeypatch):
    up = np.full((1, 390), 100.0)
    up[0, 29:] = 102.0                                                # above the 1% band from 10:00 on
    d = types.SimpleNamespace(dates=pd.DatetimeIndex(["2026-03-03"]), O=up.copy(), H=up + 0.1, L=up - 0.1, C=up.copy(),
                              prev_close=np.array([99.0]))
    d.O[0, 29] = 100.0
    ticks = np.array([[-3600.0 + 60 * m, 100.0] for m in range(60)] + [[-2.0, 102.0], [0.5, 102.2], [15.0, 102.4]] +
                     [[60.0 * m, 102.0] for m in range(1, 30)])
    flat = np.array([[-3600.0 + 60 * m, 102.0] for m in range(90)])
    monkeypatch.setattr(B, "around", lambda at, cache: ticks if (at.hour, at.minute) == (10, 0) else flat)
    inputs = (np.full((1, 390), 0.01), None, np.array([100.0]), np.array([99.0]))
    (row,), early = B.month((d, [0], inputs, None))
    assert early["before 5"] == [11, 1] and early["before 2"] == [11, 0]     # the jump came 2 seconds before
    assert row["n after 10"] == 1 and row["after 10"] == (102.0 / 102.4 - 1) - 2e-4      # filled at the 15 s tick
    assert row["after 0"] == (102.0 / 102.2 - 1) - 2e-4
    assert row["n before 5"] == 1 and abs(row["before 5"] + 2e-4) < 1e-12              # it entered at the 10:30 check
