"""Module 1 (E1.1, E1.2): how much of version B's edge depends on when and how its daily orders are executed?
Binance BTCUSDT one-minute bars stand in for the price path (Capital.com's own quotes were never recorded
historically). Pre-registered in RESEARCH_PLAN.md section 4. Run: python research/iteration_39/scripts/m1_btc_execution.py"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import btc as B, costs as C, data as D, evaluate as E  # noqa: E402

DELAYS = (0, 1, 5, 15, 30, 60, 240)
HS = C.BTC_SIDE             # Capital.com cost against the mid for one market order (7.2 bp a side)


def minute_bars() -> pd.DataFrame:
    m = D.binance_klines("spot", "BTCUSDT", "1m", "2017-08", "2026-11")
    return m.tz_convert("UTC").tz_localize(None)


def shortfall_table(trades: pd.DataFrame, m: pd.DataFrame) -> dict:
    """trades: index = execution day (00:00 UTC), column d = change in share. Returns bp of the sleeve a year."""
    years = (trades.index[-1] - trades.index[0]).days / 365.25
    o = m["open"]
    out = {}
    p0 = o.reindex(trades.index)
    for dl in DELAYS:
        pd_ = o.reindex(trades.index + pd.Timedelta(minutes=dl))
        cost = trades["d"] * (pd_.values / p0.values - 1)            # >0 = paid more (bought higher / sold lower)
        out[f"delay_{dl}m"] = {"bp_of_sleeve_a_year": round(float(np.nansum(cost) / years * 1e4), 1),
                               "mean_bp_per_unit_traded": round(float(np.nansum(cost) / np.nansum(trades['d'].abs()) * 1e4), 2),
                               "missing": int(np.isnan(pd_.values).sum())}
    return out


def limit_table(trades: pd.DataFrame, m: pd.DataFrame) -> dict:
    """Limit x bp better than the 00:00 mid; fills only if the minute low (high for sells) trades through it by the
    half spread plus 1 bp within W minutes; otherwise a market order at minute W. Shortfall is against the 00:00 mid,
    so a market order at 00:00 costs HS (adverse selection is included: both paths end with the same position)."""
    years = (trades.index[-1] - trades.index[0]).days / 365.25
    lo, hi, op = m["low"], m["high"], m["open"]
    out = {"market_at_00:00": {"bp_of_sleeve_a_year": round(float(trades["d"].abs().sum() * HS / years * 1e4), 1)}}
    for W in (15, 60):
        win = {t: (lo.loc[t:t + pd.Timedelta(minutes=W - 1)], hi.loc[t:t + pd.Timedelta(minutes=W - 1)])
               for t in trades.index}
        for x in (2, 5, 10):
            tot, fills = 0.0, 0
            for t, d in trades["d"].items():
                p0 = op.get(t, np.nan)
                pw = op.get(t + pd.Timedelta(minutes=W), np.nan)
                if np.isnan(p0) or np.isnan(pw):
                    continue
                l, h = win[t]
                if d > 0:
                    lim = p0 * (1 - x / 1e4)
                    filled = (l <= lim * (1 - HS - 1e-4)).any()
                else:
                    lim = p0 * (1 + x / 1e4)
                    filled = (h >= lim * (1 + HS + 1e-4)).any()
                fills += int(filled)
                sf = -x / 1e4 if filled else (np.sign(d) * (pw / p0 - 1) + HS)
                tot += abs(d) * sf
            out[f"limit_{x}bp_W={W}m"] = {"bp_of_sleeve_a_year": round(tot / years * 1e4, 1),
                                          "fill_rate": round(fills / len(trades), 3)}
    return out


def minute_vol_by_hour(m: pd.DataFrame) -> dict:
    r = np.log(m["close"]).diff()
    g = r.groupby(m.index.hour)
    v = m["quote_volume"].groupby(m.index.hour).mean()
    return {int(h): {"minute_sd_bp": round(float(x.std() * 1e4), 2), "avg_usd_volume_per_min_m": round(float(v[h] / 1e6), 2)}
            for h, x in g}


if __name__ == "__main__":
    m = minute_bars()
    tb = B.trend_b()
    d = tb["share"].diff().fillna(tb["share"])
    tr = pd.DataFrame({"d": d[d.abs() > 1e-12]})
    tr.index = tr.index + pd.Timedelta(days=1)          # decided at day d's close = executed 00:00 UTC of d+1
    tr = tr.loc["2017-09-01":"2026-11-30"]
    res = {"n_rebalances": int(len(tr)), "units_traded_per_year": float(tr["d"].abs().sum() / ((tr.index[-1] - tr.index[0]).days / 365.25)),
           "periods": {}}
    for k, (a, b) in {"2017-09..2020": ("2017-09-01", "2020-12-31"), "2021-22": ("2021-01-01", "2022-12-31"),
                      "2023-26": ("2023-01-01", "2026-11-30"), "all": ("2017-09-01", "2026-11-30")}.items():
        t = tr.loc[a:b]
        res["periods"][k] = {"delays": shortfall_table(t, m), "limits": limit_table(t, m)}
    res["minute_volatility_and_volume_by_utc_hour"] = minute_vol_by_hour(m.loc["2023-01-01":])
    base = B.sleeve(tb)
    res["version_B_net_return_a_year_2023_26"] = E.stats(E.window(base, "2023-01-01", "2026-11-30"), ppy=365)["cagr"]
    E.save("m1_btc_execution", res)
    import json
    print(json.dumps({k: v for k, v in res.items() if k != "minute_volatility_and_volume_by_utc_hour"}, indent=1))
    print({h: v for h, v in res["minute_volatility_and_volume_by_utc_hour"].items() if h in (0, 1, 8, 13, 14, 15, 20, 23)})
