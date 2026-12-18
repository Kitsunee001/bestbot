"""Open-to-close (same-session) strategies on daily bars: the position opens at 09:30 and closes at 16:00."""
from __future__ import annotations

import pandas as pd

from . import costs as C


def open_to_close(frame: pd.DataFrame, side: pd.Series, cost_mult: float = 1.0) -> tuple[pd.Series, pd.Series]:
    """side: +1 / -1 / 0 per day, decided before the open. Returns (daily net returns, per-trade net returns)."""
    s = side.reindex(frame.index).fillna(0.0)
    s = s.where(frame["oc"].notna(), 0.0)
    r = s * frame["oc"].fillna(0.0) - (s != 0) * 2 * C.INDEX_SIDE * cost_mult
    return r, r[s != 0]
