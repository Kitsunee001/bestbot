"""Iteration 48: does deciding just BEFORE the half hour, or right after it with streamed prices, earn more? Real ticks.

WRITTEN BEFORE THE FIRST RUN (24 December 2026).
Why: on ticks the live rule loses about 2 bp a trade in the first second after the half hour (iteration 46). Its bounds
  are known long before (opening price, previous close, 14 past sessions), so the only thing missing is the last price.
  A program that never stops could read the price a few seconds early and have its order filled at the half hour.
Same rule, exits and costs for every version (gap filter, stop, 1:3 target, out at 15:30, 1 bp a side, 1 bp more on a
  stop), on HistData ticks and minute bars, bid prices for both. Every check decides again from its own version's position.
  before X: price X seconds before the half hour, order filled 3 seconds after that reading (2.7 s on the simulated broker)
  after Y:  the finished bar, filled Y seconds after the half hour. 20 = pull request 9 (estimate), 381 = live today
MAIN TESTS, 2023-26, net bp a session (sessions without a trade count as 0), paired by session, 10,000 resamples of
  whole months, Holm over the two: (1) before 5 minus after 20; (2) after 3 minus after 20 (streamed prices).
  "Earns more" needs a Holm-corrected p below 0.05. Everything else is context.
Reported too: how often the early decision differs from the finished bar's.

  python research/iteration_48/02_before_the_bar.py <tick cache folder of research/engineering/02_tick_delays.py>
"""
import importlib.util
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from bestbot_core import engines as EN  # noqa: E402
from bestbot_core.brackets import GAP_MIN  # noqa: E402

_s = importlib.util.spec_from_file_location("tick_delays", ROOT / "research" / "engineering" / "02_tick_delays.py")
TD = importlib.util.module_from_spec(_s)
_s.loader.exec_module(TD)

FILL = 3                                                # one process: a busy month of ticks needs about 2 GB
VERSIONS = {**{f"before {x}": (x, FILL - x) for x in (2, 5, 10, 30, 60)}, **{f"after {y}": (0, y) for y in (0, 1, 3, 5, 10, 20, 381)}}


def around(at: pd.Timestamp, cache: Path) -> np.ndarray | None:
    """(seconds from the half hour `at`, bid) from this hour's ticks and the last hour's."""
    parts = [(t[:, 0] + off - at.minute * 60, t[:, 1]) for t, off in
             ((TD.ticks(at - pd.Timedelta(hours=1), cache, None), -3600), (TD.ticks(at, cache, None), 0)) if t is not None]
    if len(parts) < 2:
        return None
    return np.column_stack([np.concatenate(x) for x in zip(*parts)])


def side(price, i, k, d, sigma, top, bot):
    w = 1 if price > top[i] * (1 + sigma[i, k]) else -1 if price < bot[i] * (1 - sigma[i, k]) else 0
    pc = d.prev_close[i] if np.isfinite(d.prev_close[i]) else d.O[i, 0]
    return w if w and w * (d.O[i, 0] / pc - 1) > GAP_MIN else 0


def result(d, i, b, w, s, t, fill):
    """(net return, bar of the exit) of a trade filled `fill` seconds from the half hour that starts bar b."""
    j = int(np.searchsorted(t[:, 0], fill))
    if j >= len(t) or t[j, 0] - fill > 30:
        return None
    e, bars = t[j, 1], max(int(fill // 60) + 1, 0) if fill >= 0 else 0
    stop, tgt = e * (1 - w * s), e * (1 + 3 * w * s)
    seg = t[j:int(np.searchsorted(t[:, 0], 60 * bars)), 1]
    hs, ht = (seg <= stop, seg >= tgt) if w > 0 else (seg >= stop, seg <= tgt)
    if hs.any() or ht.any():
        js, jt = (int(x.argmax()) if x.any() else 10 ** 9 for x in (hs, ht))
        px, end, how = (seg[js], b, "stop") if js <= jt else (tgt, b, "target")
    else:
        px, end, how = TD.finish(d, i, b + bars, w, e, s)
    return w * (px / e - 1) - 2e-4 - (1e-4 if how == "stop" else 0), end


def month(args):
    d, days, inputs, cache = args
    sigma, _, top, bot = inputs
    out, early = [], {v: [0, 0] for v in VERSIONS if v.startswith("before")}
    for i in days:
        if np.isnan(sigma[i]).any():
            continue
        T = {k: around(pd.Timestamp(d.dates[i]) + pd.Timedelta(minutes=571 + k), cache) for k in range(29, 330, 30)}
        if any(t is None for t in T.values()):
            continue
        row = {"date": pd.Timestamp(d.dates[i])}
        for name, (x, fill) in VERSIONS.items():
            free, net, n = 0, 0.0, 0
            for k, t in T.items():
                q = int(np.searchsorted(t[:, 0], -x, side="right")) - 1
                w = side(t[q, 1] if x else d.C[i, k], i, k, d, sigma, top, bot)
                if x:
                    early[name][0] += 1
                    early[name][1] += w != side(d.C[i, k], i, k, d, sigma, top, bot)
                if not w or k + 1 < free:
                    continue
                r = result(d, i, k + 1, w, sigma[i, k], t, fill)
                if r is None:
                    continue
                net, n = net + r[0], n + 1
                free = 999 if r[1] is None else (r[1] // 30) * 30 + 30
            row[name], row[f"n {name}"] = net, n
        out.append(row)
    return out, early


def main(cache: Path) -> None:
    d = EN.us_panel()
    d = d.subset(pd.DatetimeIndex(d.dates) >= "2018-11-01")
    inputs = EN.us_inputs(d)
    at = pd.DatetimeIndex(d.dates)
    have = {f.stem[-6:] for f in cache.glob("NSXUSD_T_*.zip")}
    groups = [np.flatnonzero(at.strftime("%Y%m") == m) for m in sorted(set(at[at >= "2019-01-01"].strftime("%Y%m")) & have)]
    rows, early = [], {}
    with ProcessPoolExecutor(1) as ex:
        for o, e in ex.map(month, [(d, g, inputs, cache) for g in groups]):
            rows += o
            for v, (n, c) in e.items():
                early[v] = [early.get(v, [0, 0])[0] + n, early.get(v, [0, 0])[1] + c]
    x = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
    x.to_csv(cache / "before_the_bar.csv", index=False)
    rng, out = np.random.default_rng(48), {"first": str(x.date.min().date()), "last": str(x.date.max().date())}
    for period, g in (("2023-26", x[x.date >= "2023"]), ("2019-22", x[x.date < "2023"])):
        mo = list(g.reset_index(drop=True).groupby(g.date.dt.to_period("M").to_numpy()).indices.values())
        draws = [np.concatenate([mo[q] for q in rng.integers(len(mo), size=len(mo))]) for _ in range(10_000)]
        tab, base = {}, g["after 20"].to_numpy() * 1e4
        for v in VERSIONS:
            r = g[v].to_numpy() * 1e4
            diff = r - base
            bs = np.array([diff[q].mean() for q in draws])
            tab[v] = {"trades": int(g[f"n {v}"].sum()), "bp a trade": round(float(r.sum() / max(g[f"n {v}"].sum(), 1)), 2),
                      "a year %": round(float(r.mean() * 2.51), 2), "sharpe": round(float(r.mean() / r.std() * 252 ** .5), 2),
                      "bp a session against after 20": [round(float(q), 3) for q in (diff.mean(), *np.percentile(bs, [2.5, 97.5]))],
                      "p": round(float(min(1, 2 * min((bs <= 0).mean(), (bs >= 0).mean()))), 4)}
        p = sorted((tab[v]["p"], v) for v in ("before 5", "after 3"))
        out[period] = {"sessions": len(g), **tab, "Holm": {p[0][1]: min(1, 2 * p[0][0]), p[1][1]: min(1, max(2 * p[0][0], p[1][0]))}}
    out["early decision differs from the finished bar's (checks, different)"] = early
    f = Path(__file__).parent / "results" / "before_the_bar.json"
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(out, indent=1))
    print(json.dumps(out))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
