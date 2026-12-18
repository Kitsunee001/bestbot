"""Module 8: bitcoin weekday, weekend and hour-of-day effects (Binance BTCUSDT hourly, UTC; Capital.com costs).
Pre-registered in RESEARCH_PLAN.md section 4. Run: python research/iteration_39/scripts/m8_btc_calendar.py"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import btc as B, evaluate as E, hourly as Hr  # noqa: E402

WINDOWS = {"fri16-mon00": ((4, 16), (0, 0)), "fri16-mon14": ((4, 16), (0, 14)),
           "sat00-mon00": ((5, 0), (0, 0)), "sat00-mon14": ((5, 0), (0, 14))}


def hac_t(x: pd.Series, lag: int = 5) -> float:
    v = x.dropna().values
    n, m = len(v), v.mean()
    d = v - m
    s = d @ d / n
    for k in range(1, lag + 1):
        s += 2 * (1 - k / (lag + 1)) * (d[k:] @ d[:-k]) / n
    return float(m / np.sqrt(s / n))


def describe(h: pd.DataFrame) -> dict:
    daily = (1 + h["ret"]).groupby(h.index.floor("D")).prod() - 1
    out = {}
    for k, (a, b) in E.SPLIT.items():
        d = daily.loc[a:b]
        if len(d) < 50:
            continue
        g = d.groupby(d.index.day_of_week)
        out[k] = {"by_weekday": {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][i]:
                                 {"mean_bp": round(float(v.mean() * 1e4), 1), "sd_pct": round(float(v.std() * 100), 2),
                                  "t_hac": round(hac_t(v), 2), "days": int(len(v))} for i, v in g},
                  "weekend_minus_weekday_mean_bp": round(float((d[d.index.day_of_week >= 5].mean()
                                                                - d[d.index.day_of_week < 5].mean()) * 1e4), 1),
                  "weekend_over_weekday_sd": round(float(d[d.index.day_of_week >= 5].std()
                                                         / d[d.index.day_of_week < 5].std()), 3)}
        hh = h.loc[a:b]
        out[k]["by_hour_mean_bp"] = {int(i): round(float(v.mean() * 1e4), 2) for i, v in hh["ret"].groupby(hh.index.hour)}
        out[k]["by_hour_t"] = {int(i): round(float(v.mean() / v.std() * np.sqrt(len(v))), 2)
                               for i, v in hh["ret"].groupby(hh.index.hour)}
        vol = hh["quote_volume"]
        out[k]["volume_share_by_weekday"] = {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][i]: round(float(v.sum() / vol.sum()), 3)
                                            for i, v in vol.groupby(hh.index.day_of_week)}
        out[k]["volume_share_by_hour"] = {int(i): round(float(v.sum() / vol.sum()), 4) for i, v in vol.groupby(hh.index.hour)}
    return out


def fam(fid, hyp, h, positions: dict, neighbors=None) -> E.Family:
    cfg = {k: (lambda p: (lambda m: Hr.run(h, p, m)))(p) for k, p in positions.items()}
    names = list(cfg)
    nb = neighbors or {n: [m for m in names if m != n] for n in names}
    return E.Family(fid, hyp, cfg, nb, ppy=365)


if __name__ == "__main__":
    h = Hr.bars()
    idx = h.index
    one = pd.Series(1.0, index=idx)
    wnb = {"fri16-mon00": ["fri16-mon14", "sat00-mon00"], "fri16-mon14": ["fri16-mon00", "sat00-mon14"],
           "sat00-mon00": ["sat00-mon14", "fri16-mon00"], "sat00-mon14": ["sat00-mon00", "fri16-mon14"]}
    fams = [fam("F8.1", "hold bitcoin only over the weekend", h,
                {k: one * Hr.window_mask(idx, *w) for k, w in WINDOWS.items()}, wnb)]

    tb = B.trend_b()
    share_h = tb["share"].shift().reindex(idx.floor("D")).set_axis(idx).fillna(0.0)   # decided at the previous close
    base_daily, _ = Hr.run(h, share_h)
    fams.append(fam("F8.2", "version B, but flat over the weekend", h,
                    {k: share_h * (~Hr.window_mask(idx, *w)) for k, w in WINDOWS.items()}, wnb))

    daily = (1 + h["ret"]).groupby(idx.floor("D")).prod() - 1
    sd30 = daily.rolling(30).std().shift()
    fri = daily[daily.index.day_of_week == 4] / sd30[daily.index.day_of_week == 4]
    fri_h = fri.reindex(idx.floor("D") - pd.to_timedelta((idx.day_of_week - 4) % 7, unit="D")).set_axis(idx)
    wk_end = Hr.window_mask(idx, (5, 0), (0, 0))
    pos3 = {}
    for d, s in (("continue", 1), ("reverse", -1)):
        for k in (1.0, 1.5):
            pos3[f"{d}_k={k}"] = (s * np.sign(fri_h) * (fri_h.abs() > k) * wk_end).fillna(0.0)
    fams.append(fam("F8.3", "after a big Friday, trade the weekend", h, pos3,
                    {n: [m for m in pos3 if m != n and (m.split("_")[0] == n.split("_")[0] or m.split("_")[1] == n.split("_")[1])] for n in pos3}))

    mon = idx.day_of_week == 0
    sat = idx.floor("D") - pd.to_timedelta((idx.day_of_week - 5) % 7, unit="D")
    wret = (daily.shift(-1) + 1).mul(daily + 1).sub(1)                      # Sat+Sun compounded, indexed on Saturday
    wz = (wret / (sd30 * np.sqrt(2))).reindex(sat).set_axis(idx)
    pos4 = {}
    for d, s in (("follow", 1), ("fade", -1)):
        for k in (0.0, 1.0):
            pos4[f"{d}_k={k}"] = (s * np.sign(wz) * (wz.abs() > k) * mon).fillna(0.0)
    fams.append(fam("F8.4", "the weekend's move predicts Monday", h, pos4,
                    {n: [m for m in pos4 if m != n and (m.split("_")[0] == n.split("_")[0] or m.split("_")[1] == n.split("_")[1])] for n in pos4}))

    sessions = {"asia_00-08": (0, 8), "europe_08-13": (8, 13), "us_13-21": (13, 21), "late_21-24": (21, 24)}
    pos5 = {k: one * ((idx.hour >= a) & (idx.hour < b)) for k, (a, b) in sessions.items()}
    order = list(pos5)
    fams.append(fam("F8.5", "hold bitcoin only in one session each day", h, pos5,
                    {n: [order[j] for j in (i - 1, i + 1) if 0 <= j < len(order)] for i, n in enumerate(order)}))

    res = [E.run_family(f) for f in fams]
    base_stats = {k: E.stats(E.window(base_daily, *v), ppy=365) for k, v in E.SPLIT.items()}
    p2 = res[1]["configs"][res[1]["pick"]]
    res[1]["checks"]["overlay_beats_version_B_val_and_oos"] = bool(
        p2["validation"]["sharpe"] > base_stats["validation"]["sharpe"]
        and p2["out_of_sample"]["sharpe"] > base_stats["out_of_sample"]["sharpe"])
    bh = {k: E.stats(E.window(Hr.run(h, one)[0], *v), ppy=365) for k, v in E.SPLIT.items()}
    E.log_trials("m8_btc_calendar", res)
    E.save("m8_btc_calendar", {"families": res, "description": describe(h), "version_B_hourly_engine": base_stats,
                               "buy_and_hold": bh})
    print("B", {k: round(v["sharpe"], 2) for k, v in base_stats.items()}, "BH", {k: round(v["sharpe"], 2) for k, v in bh.items()})
    for r in res:
        p = r["configs"][r["pick"]]
        print(r["family"], r["pick"], {k: round(p[k].get("sharpe", np.nan), 2) for k in p}, "p",
              round(r["oos_p_value"], 3), [k[:2] for k, v in r["checks"].items() if v])
        for n, c in r["configs"].items():
            print("   ", n, {k: round(c[k].get("sharpe", np.nan), 2) for k in c}, c["out_of_sample"].get("n_trades"))
    d = describe(h)
    for k, v in d.items():
        print(k, v["weekend_minus_weekday_mean_bp"], v["weekend_over_weekday_sd"], {a: (b["mean_bp"], b["t_hac"]) for a, b in v["by_weekday"].items()})
