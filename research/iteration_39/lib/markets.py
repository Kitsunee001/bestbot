"""Daily market frames built from the cached Yahoo data."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import data as D


def tbill() -> pd.Series:
    """13-week T-bill yield as a fraction, known at the previous close (shifted one row)."""
    x = D.yahoo_daily("^IRX")["close"]
    return (x.where(x > -5) / 100).clip(lower=0)


def index_frame(sym: str) -> pd.DataFrame:
    """Adjusted daily bars plus the inputs every index module needs, all known by the open of day t:
    gap (adjusted open / previous adjusted close - 1), sd20 (sd of the 20 previous close-to-close returns),
    oc (open-to-close return of day t), cc (close-to-close of day t), rf (T-bill at t-1), nights (calendar nights
    from t-1 to t), vix_prev (VIX close at t-1)."""
    d = D.yahoo_daily(sym).copy()
    f = d["adjclose"] / d["close"]
    out = pd.DataFrame(index=d.index)
    out["open"] = d["open"] * f
    out["close"] = d["adjclose"]
    out["high"], out["low"] = d["high"] * f, d["low"] * f
    out["cc"] = out["close"].pct_change()
    out["oc"] = out["close"] / out["open"] - 1
    out["gap"] = out["open"] / out["close"].shift() - 1
    out["sd20"] = out["cc"].rolling(20).std().shift()
    rf = tbill().reindex(out.index.union(tbill().index)).ffill().reindex(out.index)
    out["rf"] = rf.shift().fillna(0.0)
    out["nights"] = out.index.to_series().diff().dt.days.fillna(1).astype(float)
    vix = D.yahoo_daily("^VIX")["close"]
    out["vix_prev"] = vix.reindex(out.index.union(vix.index)).ffill().reindex(out.index).shift()
    bad = (out["open"] <= 0) | out["open"].isna() | (out["gap"].abs() > 0.25)
    out.loc[bad, ["oc", "gap"]] = np.nan
    return out
