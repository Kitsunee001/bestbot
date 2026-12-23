"""What does each second of delay cost the live US Tech 100 rule? Real ticks (2026-12-23). Nothing here trades.

WRITTEN BEFORE THE FIRST RUN (experiment ENG-1).
Hypothesis: the live rule's average trade falls as the entry is delayed from 0 to 120 seconds.
Signals: the live rule (bracket exits, opening-gap filter, flat 15:30) on the HistData minute panel, 2019-01 to the
  panel's end; the same trades for every delay. A trade is dropped only if its ticks are missing.
Entry: Dukascopy USATECHIDXUSD ticks (bid and ask), the first tick at or after half hour + delay, for 0, 1, 5, 10, 20, 30,
  60, 120 and 381 seconds (381 = today's real median). The panel and the ticks are two price series of the same index,
  so the tick prices are scaled to the panel at the half hour.
Exit: stop and target set from that entry; ticks decide the rest of the entry minutes, then the panel's minute bars.
Costs, two versions: "standard" = mid price, 1 bp a side, 1 bp more on a stop; "tick spread" = the real ask or bid at the
  entry, half that spread at the exit, 1 bp more on a stop. Dukascopy's spread is not Capital.com's.
Test: paired difference per trade against 0 seconds; 95% interval from 5,000 bootstrap draws of days, seed 45.
Verdict rule: a delay "costs" only if the whole interval is below zero. 2023-26 is reported apart; no choice is made on it.
Change before any result was seen (2026-12-23): Dukascopy refuses free downloads (HTTP 429, a paid route since), so the
  ticks come from HistData, the source of the minute panel itself: the monthly NSXUSD "tick data" files, bid and ask with
  milliseconds. Everything else is as written above. It is no longer a second source, so the clock check below only
  proves that ticks and panel agree with each other.
Also checks the panel's clock and prices against a second source: minute returns after each signal, summer and winter.

  python research/engineering/02_tick_delays.py CACHE_FOLDER
"""
import json
import re
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from bestbot_core import engines as EN
from bestbot_core.brackets import GAP_MIN
from qtr import intraday as I

DELAYS = (0, 1, 5, 10, 20, 30, 60, 120, 381)
SITE = "https://www.histdata.com"
MONTH: dict = {}                                            # the month in memory: signals come in order


def download(y: int, m: int, f: Path, http) -> None:
    """One month's tick file, as the site's own download button gets it: the page holds a token for the form."""
    page = f"{SITE}/download-free-forex-historical-data/?/ascii/tick-data-quotes/nsxusd/{y}/{m}"
    tk = re.search(r'id="tk"[^>]*value="([^"]+)"', http.get(page, timeout=60).text)
    if not tk:
        raise SystemExit(f"no download token on {page}")
    r = http.post(f"{SITE}/get.php", headers={"Referer": page}, timeout=300, data={
        "tk": tk[1], "date": y, "datemonth": f"{y}{m:02d}", "platform": "ASCII", "timeframe": "T", "fxpair": "NSXUSD"})
    if not r.content.startswith(b"PK"):
        raise SystemExit(f"no zip for {y}-{m:02d}: HTTP {r.status_code}, {r.content[:80]!r}")
    f.write_bytes(r.content)
    time.sleep(3)


def ticks(at: pd.Timestamp, cache: Path, http) -> np.ndarray | None:
    """(seconds from the hour, bid, ask) of the New York hour of `at`, or None when the source has none."""
    if MONTH.get("m") != (at.year, at.month):
        f = cache / f"NSXUSD_T_{at.year}{at.month:02d}.zip"
        if not f.exists():
            download(at.year, at.month, f, http)
        with zipfile.ZipFile(f) as zf:
            name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
            x = pd.read_csv(zf.open(name), header=None, names=["ts", "bid", "ask", "v"], dtype={"ts": str})
        t = x.ts.str
        x["s"] = t[11:13].astype(int) * 60 + t[13:15].astype(int) + t[15:18].astype(int) / 1e3
        MONTH.update(m=(at.year, at.month), hours={k: g[["s", "bid", "ask"]].to_numpy()[np.argsort(g.s, kind="stable")]
                                                   for k, g in x.groupby(t[:11])})
    return MONTH["hours"].get(f"{at:%Y%m%d %H}")


def signals(d):
    """The baseline's trades (row, entry bar, side, stop distance), entry at the next minute's open."""
    sigma, _, top, bot = EN.us_inputs(d)
    out = []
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
            out.append((i, k + 1, w, sigma[i, k]))
            b = finish(d, i, k + 1, w, O[k + 1], sigma[i, k])[1]
            free = 999 if b is None else (b // 30) * 30 + 30
    return out


def finish(d, i, b0, w, e, s):
    """(exit price before costs, bar it happened or None at 15:30, how), from bar b0 on."""
    O, H, L = d.O[i], d.H[i], d.L[i]
    stop, tgt = e * (1 - w * s), e * (1 + 3 * w * s)
    for j in range(b0, 360):
        if (L[j] <= stop) if w > 0 else (H[j] >= stop):
            return (min(O[j], stop) if w > 0 else max(O[j], stop)), j, "stop"
        if (H[j] >= tgt) if w > 0 else (L[j] <= tgt):
            return (max(O[j], tgt) if w > 0 else min(O[j], tgt)), j, "target"
    return d.C[i][359], None, "time"


def trade(d, i, b, w, s, t, half, delay, real):
    """Net return of one trade entered `delay` seconds after the half hour at `half` seconds of the tick hour."""
    at = lambda x: min(int(np.searchsorted(t[:, 0], x)), len(t) - 1)
    mid = (t[:, 1] + t[:, 2]) / 2
    scale = d.O[i, b] / mid[at(half)]
    j = at(half + delay)
    if t[j, 0] - (half + delay) > 30:
        return None
    hs = (t[j, 2] - t[j, 1]) / 2 / mid[j]
    e = (t[j, 2] if w > 0 else t[j, 1]) * scale if real else mid[j] * scale
    bars = delay // 60 + 1                                  # whole minutes that the ticks have to cover
    stop, tgt = e * (1 - w * s), e * (1 + 3 * w * s)
    seg = mid[j:at(half + 60 * bars)] * scale
    px = how = None
    hit_s, hit_t = (seg <= stop, seg >= tgt) if w > 0 else (seg >= stop, seg <= tgt)
    if hit_s.any() or hit_t.any():
        js, jt = (int(x.argmax()) if x.any() else 10 ** 9 for x in (hit_s, hit_t))
        px, how = (seg[js], "stop") if js <= jt else (tgt, "target")
    else:
        px, _, how = finish(d, i, b + bars, w, e, s)
    cost = (hs if real else 2e-4) + (1e-4 if how == "stop" else 0.0)
    return w * (px / e - 1) - cost, w * (mid[j] / mid[at(half)] - 1), hs


def main():
    cache = Path(sys.argv[1])
    cache.mkdir(parents=True, exist_ok=True)
    d, _ = I.quality_filter(I.load_histdata("NSXUSD"))
    d = d.subset(pd.DatetimeIndex(d.dates) >= "2018-11-01")
    sig = [x for x in signals(d) if d.dates[x[0]] >= pd.Timestamp("2019-01-01")]
    http, rows, same = requests.Session(), [], []
    for n, (i, b, w, s) in enumerate(sig):
        at = pd.Timestamp(d.dates[i]) + pd.Timedelta(minutes=570 + b)       # the files are in New York time, like the panel
        t = ticks(at, cache, http)
        if t is None or not len(t) or t[0, 0] > at.minute * 60 + 30:
            continue
        half = at.minute * 60
        res = {(dl, real): trade(d, i, b, w, s, t, half, dl, real) for dl in DELAYS for real in (False, True)}
        if any(v is None for v in res.values()):
            continue
        rows.append({"date": pd.Timestamp(d.dates[i]), "side": w, "half_spread_bp": res[0, True][2] * 1e4,
                     **{f"std_{k}": res[k, False][0] for k in DELAYS}, **{f"spr_{k}": res[k, True][0] for k in DELAYS},
                     **{f"drift_{k}": res[k, False][1] for k in DELAYS}})
        mid = (t[:, 1] + t[:, 2]) / 2
        idx = [min(int(np.searchsorted(t[:, 0], half + 60 * m)), len(t) - 1) for m in range(21)]
        m = pd.Timestamp(d.dates[i]).month
        same += [(4 <= m <= 10, x, y) for x, y in zip(np.diff(mid[idx]) / mid[idx][:-1], np.diff(d.O[i, b:b + 21]) / d.O[i, b:b + 20])]
        if n % 100 == 0:
            print(f"{n}/{len(sig)}", file=sys.stderr, flush=True)
    x, z = pd.DataFrame(rows), pd.DataFrame(same, columns=["summer", "ticks", "panel"])
    x.to_csv(cache / "trades.csv", index=False)
    rng = np.random.default_rng(45)
    out = {"signals": len(sig), "with_ticks": len(x), "first": str(x.date.min())[:10], "last": str(x.date.max())[:10],
           "minute_return_correlation": {k: round(float(g[["ticks", "panel"]].corr().iloc[0, 1]), 3) for k, g in
                                         (("summer", z[z.summer]), ("winter", z[~z.summer]))},
           "spread_bp_median_p95": [round(float(v) * 2, 2) for v in np.percentile(x.half_spread_bp, [50, 95])]}
    years = lambda g: (g.date.max() - g.date.min()).days / 365.25
    for period, g in (("2019-26", x), ("2019-22", x[x.date < "2023"]), ("2023-26", x[x.date >= "2023"])):
        days = list(g.groupby("date").indices.values())
        draws = [np.concatenate([days[q] for q in rng.integers(len(days), size=len(days))]) for _ in range(5000)]
        for kind in ("std", "spr"):
            tab = {}
            for dl in DELAYS:
                v = g[f"{kind}_{dl}"].to_numpy() * 1e4
                diff = v - g[f"{kind}_0"].to_numpy() * 1e4
                bs = [diff[q].mean() for q in draws] if dl else [0.0]
                day = g.assign(v=v / 1e4).groupby("date").v.sum()
                full = np.r_[day.to_numpy(), np.zeros(max(int(years(g) * 251) - len(day), 0))]
                tab[f"{dl}s"] = {"net_bp": round(float(v.mean()), 2), "sharpe": round(float(full.mean() / full.std() * 252 ** .5), 2),
                                 "a_year_pct": round(float(v.sum() / 100 / years(g)), 2), "win": round(float((v > 0).mean()), 3),
                                 "against_0s_bp": round(float(diff.mean()), 2),
                                 "interval_95": [round(float(q), 2) for q in np.percentile(bs, [2.5, 97.5])],
                                 "median_drift_bp": round(float(g[f"drift_{dl}"].median() * 1e4), 2)}
            out[f"{period} {'standard' if kind == 'std' else 'tick spread'}"] = {"trades": len(g), **tab}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
