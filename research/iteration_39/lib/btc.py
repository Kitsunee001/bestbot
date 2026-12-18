"""Bitcoin inputs: BestBot's version-B trend share (the project's own code, unchanged) and Binance daily features."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import costs as C, data as D, evaluate as E  # noqa: F401  (evaluate puts the repo on sys.path)

END = "2026-11-30"


def trend_b() -> pd.DataFrame:
    """Daily Yahoo BTC-USD bars (UTC days) with version B's share decided at each close (bestbot_core.engines)."""
    from bestbot_core import engines
    df, _ = engines.btc_inputs()
    return df.loc[:END]


def sleeve(df: pd.DataFrame, share: pd.Series | None = None, cost_mult: float = 1.0) -> pd.Series:
    """Daily net return of a bitcoin sleeve at 1:1 holding `share` (decided at each close) with Capital.com's
    7.2 bp a side, via the project's engine (bestbot_core.engines.btc_daily)."""
    from bestbot_core import engines
    x = df.copy()
    if share is not None:
        x["share"] = share.reindex(x.index).fillna(0.0).to_numpy()
    return engines.btc_daily(x, 1.0, cost=C.BTC_SIDE * cost_mult)


def binance_daily() -> pd.DataFrame:
    """One row per UTC day d, every column known by 00:00 UTC of day d+1."""
    spot = D.binance_klines("spot", "BTCUSDT", "1d", "2017-08", "2026-11")
    perp = D.binance_klines("futures/um", "BTCUSDT", "1d", "2019-09", "2026-11")
    f = D.binance_funding("BTCUSDT", "2019-09", "2026-11")
    m = D.binance_metrics("BTCUSDT", "2020-09-01", "2026-12-16")
    h = D.binance_klines("spot", "BTCUSDT", "1h", "2017-08", "2026-11")
    day = lambda i: i.tz_convert("UTC").tz_localize(None).floor("D")
    out = pd.DataFrame(index=day(spot.index))
    out["close"] = spot["close"].to_numpy()
    out["perp_close"] = perp["close"].set_axis(day(perp.index)).reindex(out.index)
    out["basis"] = out["perp_close"] / out["close"] - 1
    out["funding"] = f["funding"].groupby(day(f.index)).mean().reindex(out.index)      # 00/08/16 UTC settlements of d
    mm = m[m["sum_open_interest"] > 0]
    last = mm.groupby(day(mm.index)).last()                                              # last snapshot before 00:00 d+1
    out["oi"] = last["sum_open_interest"].reindex(out.index)
    out["ls_ratio"] = last["count_long_short_ratio"].reindex(out.index)
    lr = np.log(h["close"]).diff()
    out["rv2"] = (lr ** 2).groupby(day(h.index)).sum().reindex(out.index)
    out["ret3"], out["ret7"] = np.log(out["close"]).diff(3), np.log(out["close"]).diff(7)
    out["doi3"], out["doi7"] = np.log(out["oi"]).diff(3), np.log(out["oi"]).diff(7)
    return out.loc[:END]
