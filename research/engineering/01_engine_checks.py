"""Backtest engine audit on the real US Tech 100 minute panel (2026-12-23). Reads data, prints JSON, trades nothing.

WRITTEN BEFORE THE FIRST RUN. Each check asks how much one suspected error moves the live rule's result (bracket exits,
opening-gap filter, flat at 15:30, 1 bp a side + 1 bp on stops):
  A1 clock      Are the panel's bars in New York time all year? The first minute of the session has the day's widest
                range; if the source kept winter time in summer, that peak would sit at bar 60 from March to November.
  A2 hindsight  quality_filter drops sessions by their whole-day share of flat minutes, known only at the close.
                Result with those sessions put back.
  A3 half days  The panel leaves out early closes, so the "previous close" after one is a session older than the one the
                live feed uses. Result with the true previous close (QQQ's daily moves carry the level over).
  A4 dividends  The live feed compares QQQ's open with a raw previous close; on ex-dividend mornings QQQ opens lower by
                the dividend. The index panel has no such drop. Result with the live bias put into the panel.
  A5 costs      2 and 3 bp a side; the worst price of the entry minute; every 20th order lost (100 random draws).
  A6 one bar    Trades whose stop and target were both touched in the same minute (the engine takes the stop).

  python research/engineering/01_engine_checks.py [QQQ dividends csv: date,amount]
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from bestbot_core import engines as EN
from bestbot_core.brackets import GAP_MIN
from qtr import intraday as I

SPLIT = {"2010-18": ("2010-01-01", "2018-12-31"), "2019-22": ("2019-01-01", "2022-12-31"),
         "2023-26": ("2023-01-01", "2026-12-31")}


def result(d, cost=1e-4, keep=None, inp=None):
    t = EN.us_bracket_trades(d, inp or EN.us_inputs(d), 3.0, cost=cost, gap_min=GAP_MIN, last_bar=359)
    if keep is not None:
        t = [[x for x in day if keep()] for day in t]
    r = pd.Series([sum(x) for x in t], index=pd.DatetimeIndex(d.dates))
    out = {"trades": sum(map(len, t))}
    for k, (a, b) in SPLIT.items():
        x = r[a:b]
        out[k] = {"sharpe": round(float(x.mean() / x.std() * 252 ** .5), 3), "a_year": round(float(x.mean() * 252), 4)}
    return out, r


def copy(d, **kw):
    f = {k: getattr(d, k) for k in ("dates", "O", "H", "L", "C", "V", "prev_close", "quality")}
    return I.IntradayData(**{**f, **kw})


def clock(d):
    rng = (d.H / d.L - 1)
    m = pd.DatetimeIndex(d.dates).month
    out = {}
    for name, sel in (("April-October", (m >= 4) & (m <= 10)), ("December-February", (m == 12) | (m <= 2))):
        med = np.median(rng[sel], axis=0)
        out[name] = {"widest_bar": int(med.argmax()), "bar0_vs_bar60": round(float(med[0] / med[60]), 2)}
    return out


def true_prev(d, qqq):
    """Previous close carried to the last exchange session before each day by QQQ's own move."""
    q = qqq[qqq > 0].dropna()
    pc, n = np.array(d.prev_close, float), 0
    dates = pd.DatetimeIndex(d.dates)
    raw = I.load_histdata("NSXUSD")
    before = pd.Series(pd.DatetimeIndex(raw.dates)[:-1], index=pd.DatetimeIndex(raw.dates)[1:])   # the panel's previous session
    for i, day in enumerate(dates):
        if day not in before.index or not np.isfinite(pc[i]):
            continue
        j = q.index.searchsorted(day) - 1
        if j < 0 or before[day] not in q.index or q.index[j] == before[day]:
            continue
        pc[i] *= q.iloc[j] / q[before[day]]
        n += 1
    return pc, n


def main():
    raw = I.load_histdata("NSXUSD")
    d, q = I.quality_filter(raw)
    base, r0 = result(d)
    out = {"sessions": len(d), "last": str(d.dates[-1])[:10], "baseline": base, "A1": clock(d)}

    start = pd.DatetimeIndex(d.dates)[0]
    allday = raw.subset(pd.DatetimeIndex(raw.dates) >= start)
    out["A2"] = {"sessions_put_back": len(allday) - len(d), **result(allday)[0]}

    f = ROOT / "data" / "raw" / "yahoo_QQQ.csv"
    if f.exists():
        y = pd.read_csv(f, index_col=0, parse_dates=True)
        qqq = y["raw_close"] if "raw_close" in y else y["close"]
        pc, n = true_prev(d, qqq)
        d3 = copy(d, prev_close=pc)
        res, r = result(d3)
        out["A3"] = {"mornings_changed": n, "days_with_another_result": int((abs(r - r0) > 1e-12).sum()), **res}
        r_p = pd.Series(d.C[:, -1], index=pd.DatetimeIndex(d.dates)).pct_change()
        both = pd.concat([r_p, qqq.reindex(r_p.index).pct_change()], axis=1).dropna()
        m = both.index.month
        out["A1"]["daily_correlation_with_QQQ"] = {"April-October": round(float(both[(m >= 4) & (m <= 10)].corr().iloc[0, 1]), 4),
                                                    "December-February": round(float(both[(m == 12) | (m <= 2)].corr().iloc[0, 1]), 4)}
        if len(sys.argv) > 1:
            div = pd.read_csv(sys.argv[1], parse_dates=["date"]).set_index("date")["amount"]
            pc, hit, sizes = np.array(d.prev_close, float), [], []
            for i, day in enumerate(pd.DatetimeIndex(d.dates)):
                if day in div.index:
                    p = qqq.index.searchsorted(day) - 1
                    pc[i] *= 1 + div[day] / qqq.iloc[p]
                    hit.append(i)
                    sizes.append(div[day] / qqq.iloc[p])
            res, r = result(copy(d, prev_close=pc))
            ch = abs(r - r0) > 1e-12
            out["A4"] = {"ex_dividend_days": len(hit), "median_drop_pct": round(float(np.median(sizes)) * 100, 3),
                         "gap_filter_pct": round(GAP_MIN * 100, 3), "days_with_another_result": int(ch.sum()),
                         "sum_on_those_days_index": round(float(r0[ch].sum()), 4),
                         "sum_on_those_days_live_bias": round(float(r[ch].sum()), 4), **res}
    rng = np.random.default_rng(45)
    lost = [result(d, keep=lambda: rng.random() > .05)[0]["2023-26"]["sharpe"] for _ in range(100)]
    out["A5"] = {"2bp": result(d, 2e-4)[0], "3bp": result(d, 3e-4)[0],
                 "5pct_orders_lost_2023_26_sharpe_p5_p50_p95": [round(float(x), 2) for x in np.percentile(lost, [5, 50, 95])],
                 "worst_price_of_the_entry_minute": worst_entry(d)}
    out["A6"] = same_bar(d)
    print(json.dumps(out, indent=1))


def walk(d, entry):
    """The engine's steps with a chosen entry price; returns daily sums and the same-minute stop-and-target count."""
    sigma, _, top, bot = EN.us_inputs(d)
    r, both, n = np.zeros(len(d)), 0, 0
    for i in range(len(d)):
        if np.isnan(sigma[i]).any():
            continue
        O, H, L, C = d.O[i], d.H[i], d.L[i], d.C[i]
        pc = d.prev_close[i] if np.isfinite(d.prev_close[i]) else O[0]
        free = 0
        for k in range(29, 330, 30):
            if k + 1 < free:
                continue
            w = 1 if C[k] > top[i] * (1 + sigma[i, k]) else -1 if C[k] < bot[i] * (1 - sigma[i, k]) else 0
            if not w or w * (O[0] / pc - 1) <= GAP_MIN:
                continue
            e, s = entry(O, H, L, C, k + 1, w), sigma[i, k]
            stop, tgt, px, free = e * (1 - w * s), e * (1 + 3 * w * s), C[359], 999
            for j in range(k + 1, 360):
                hs = L[j] <= stop if w > 0 else H[j] >= stop
                ht = H[j] >= tgt if w > 0 else L[j] <= tgt
                both += hs and ht
                if hs:
                    px, free = (min(O[j], stop) if w > 0 else max(O[j], stop)) * (1 - w * 1e-4), (j // 30) * 30 + 30
                    break
                if ht:
                    px, free = (max(O[j], tgt) if w > 0 else min(O[j], tgt)), (j // 30) * 30 + 30
                    break
            r[i] += w * (px / e - 1) - 2e-4
            n += 1
    return pd.Series(r, index=pd.DatetimeIndex(d.dates)), both, n


def worst_entry(d):
    r, _, n = walk(d, lambda O, H, L, C, b, w: H[b] if w > 0 else L[b])
    x = r["2023":]
    return {"trades": n, "2023-26_sharpe": round(float(x.mean() / x.std() * 252 ** .5), 3)}


def same_bar(d):
    r, both, n = walk(d, lambda O, H, L, C, b, w: O[b])
    ref = result(d)[1]
    return {"trades": n, "same_minute": int(both), "largest_difference_from_the_engine": float(abs(r - ref).max())}


if __name__ == "__main__":
    main()
