"""US Tech 100 out at 15:30 paper test (bestbot_core/flat1530_paper.py) and the engine's last_bar option."""
from types import SimpleNamespace

import numpy as np
import pandas as pd

from bestbot_core import engines as EN
from bestbot_core import flat1530_paper as F


class Panel(SimpleNamespace):
    def __len__(self):
        return self.C.shape[0]


def session(signal_bar: int, rise_to: float = 103.0):
    """Two sessions of 390 bars: the first is skipped (no sigma), the second is flat at 100 until signal_bar, where
    the close jumps to 101 (above the 0.5% band), then rises in a straight line to `rise_to` at the close."""
    C = np.full((2, 390), 100.0)
    C[1, signal_bar:] = np.linspace(101.0, rise_to, 390 - signal_bar)
    O = np.r_[[C[0]], [np.r_[100.0, C[1, :-1]]]]
    d = Panel(O=O, H=np.maximum(O, C), L=np.minimum(O, C), C=C, prev_close=np.array([np.nan, 100.0]),
                        dates=pd.DatetimeIndex(["2027-01-04", "2027-01-05"]))
    sigma = np.vstack([np.full(390, np.nan), np.full(390, 0.005)])
    return d, (sigma, np.zeros((2, 390)), np.full(2, 100.0), np.full(2, 100.0))


def test_last_bar_exits_at_1530_and_skips_the_1530_entry():
    d, inp = session(329)                                    # signal at the 15:00 check, entry at 15:00
    live = EN.us_bracket_trades(d, inp, 3.0, 1.0, cost=0.0, slip=0.0)[1]
    early = EN.us_bracket_trades(d, inp, 3.0, 1.0, cost=0.0, slip=0.0, last_bar=359)[1]
    entry = d.O[1, 330]
    assert len(live) == len(early) == 1
    assert np.isclose(live[0], 3 * 0.005, atol=1e-9)                        # the 3R target (1.5%) before 16:00
    assert np.isclose(early[0], d.C[1, 359] / entry - 1)                    # out at the 15:30 close instead
    d, inp = session(359)                                    # first signal at the 15:30 check
    assert len(EN.us_bracket_trades(d, inp, 3.0, 1.0, cost=0.0, slip=0.0)[1]) == 1
    assert EN.us_bracket_trades(d, inp, 3.0, 1.0, cost=0.0, slip=0.0, last_bar=359)[1] == []


def test_summary_line_and_frozen_config(tmp_path):
    assert F.summary_line({}) == "Paper test, US Tech 100 out at 15:30 vs 16:00: starts 15 December."
    res = {"16:00 (live)": {"return": 0.012, "worst_drop": -0.01, "sessions": 20, "trades": 9},
           "15:30": {"return": 0.015, "worst_drop": -0.008, "sessions": 20, "trades": 9}}
    assert F.summary_line(res) == ("Paper test since 15 Dec, US Tech 100 out at 15:30 vs 16:00 (1:1): +1.50% vs "
                                   "+1.20% over 20 sessions (decision 2027-12-15).")
    p = tmp_path / "config.json"
    cfg = F.config(p)
    assert cfg["start"] == "2026-12-15" and cfg["last_bar"] == 359 and cfg["fingerprint"] == F.fingerprint()
    p.write_text(p.read_text().replace(cfg["fingerprint"], "0" * 16))
    assert F.config(p)["fingerprint"] == "0" * 16                          # written once, never rewritten
