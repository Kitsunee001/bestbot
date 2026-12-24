"""Iteration 47, E2: which price should make the US Tech 100 signal, QQQ (live) or the index? See PLAN.md.

  python research/iteration_47/02_signal_source.py <folder of 00_download.py>
The future (NQ=F) is left out here: its hourly bars start on the hour, so they don't show the prices at :30.
With the HistData panel on this machine (the owner's PC) it also counts how often each source agrees with it.
"""
import importlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
from bestbot_core.brackets import GAP_MIN  # noqa: E402
from bot import p0 as P  # noqa: E402

frame = importlib.import_module("01_data_accuracy").frame
BARS = [59, 119, 179, 239, 299, 359]                  # the minutes that end at 10:30, 11:30 ... 15:30
OUT = Path(__file__).parent / "results" / "signal_source.json"


def yahoo(folder: Path, sym: str) -> pd.DataFrame:
    """One row a session: open, the six prices, the previous close."""
    h = frame(json.loads((folder / f"{sym}_1h.json").read_text()))
    h = h[h.index.minute == 30]
    day = h.index.normalize().tz_localize(None)
    x = h["close"].groupby([day, h.index.hour * 60 - 540 + 29 + 30 - 30]).last().unstack()
    x.columns = [int(c) + 30 for c in x.columns]           # the bar that starts at 09:30 ends with minute 59
    c = frame(json.loads((folder / f"{sym}_1d2.json").read_text()))["close"].dropna()
    c.index = c.index.normalize().tz_localize(None)
    x = x.reindex(columns=BARS)
    x["O"] = h[h.index.hour == 9]["open"].groupby(day[h.index.hour == 9]).first()
    x["prev"] = c.reindex(c.index.union(x.index)).shift(1).reindex(x.index)
    return x[[P.YahooMinuteFeed.trading_day(d) for d in x.index]].dropna()


def panel() -> pd.DataFrame | None:
    try:
        from bestbot_core import engines as EN
        d = EN.us_panel()
    except (Exception, SystemExit) as e:                                  # noqa: BLE001
        print(f"no HistData panel here ({type(e).__name__}): {e}")
        return None
    x = pd.DataFrame(d.C[:, BARS], index=pd.DatetimeIndex(d.dates), columns=BARS)
    return x.assign(O=d.O[:, 0], prev=d.prev_close)


def signals(x: pd.DataFrame) -> pd.DataFrame:
    """Per session and bar: 1 long, -1 short, 0 nothing, after the gap filter."""
    sigma = (x[BARS].div(x.O, axis=0) - 1).abs().rolling(14).mean().shift(1)
    top, bot = x[["O", "prev"]].max(axis=1), x[["O", "prev"]].min(axis=1)
    side = x[BARS].gt((1 + sigma).mul(top, axis=0)).astype(int) - x[BARS].lt((1 - sigma).mul(bot, axis=0)).astype(int)
    return side.where(side.mul(x.O / x.prev - 1, axis=0) > GAP_MIN, 0)[sigma.notna().all(axis=1)]


def first_trade(sig: pd.DataFrame, price: pd.DataFrame) -> pd.Series:
    """The day's first signal, held on the index until 15:30, net of 1 bp a side (0 on a day without one)."""
    out = {}
    for d in sig.index.intersection(price.index):
        k = next((b for b in BARS[:-1] if sig.at[d, b]), None)
        out[d] = sig.at[d, k] * (price.at[d, 359] / price.at[d, k] - 1) - 2e-4 if k else 0.0
    return pd.Series(out)


def mean_ci(v: np.ndarray) -> list:
    rng = np.random.default_rng(47)
    b = [v[rng.integers(len(v), size=len(v))].mean() for _ in range(10_000)]
    return [round(float(x) * 1e4, 2) for x in (v.mean(), *np.percentile(b, [2.5, 97.5]))]


def main(folder: Path) -> None:
    from math import comb
    q, n, h = yahoo(folder, "QQQ"), yahoo(folder, "^NDX"), panel()
    s = {"QQQ": signals(q), "^NDX": signals(n)}
    if h is not None:
        s["HistData"] = signals(h)
    same = lambda a, b: (a.loc[a.index.intersection(b.index)], b.loc[a.index.intersection(b.index)])
    a, b = same(s["QQQ"], s["^NDX"])
    res = {"sessions": len(a), "first": str(a.index[0].date()), "last": str(a.index[-1].date()),
           "QQQ and ^NDX": {"checks": int(a.size), "different": int((a != b).to_numpy().sum()),
                            "days_with_a_difference": int((a != b).any(axis=1).sum())}}
    t = {k: first_trade(v, n) for k, v in s.items() if k != "HistData"}
    j = pd.concat(t, axis=1).dropna()
    res["first signal to 15:30 on the index, bp a session [mean, 95%]"] = {
        **{k: mean_ci(j[k].to_numpy()) for k in j}, "^NDX minus QQQ": mean_ci((j["^NDX"] - j["QQQ"]).to_numpy()),
        "trades": {k: int((j[k] != 0).sum()) for k in j}}
    if h is not None:
        days = a.index.intersection(b.index).intersection(s["HistData"].index)
        A, B, H = (s[k].loc[days].to_numpy() for k in ("QQQ", "^NDX", "HistData"))
        only_q, only_n = int(((A == H) & (B != H)).sum()), int(((B == H) & (A != H)).sum())
        m, lo = only_q + only_n, min(only_q, only_n)
        res["agreement with HistData"] = {
            "sessions": len(days), "last": str(days[-1].date()), "checks": int(H.size), "QQQ": round(float((A == H).mean()), 4),
            "^NDX": round(float((B == H).mean()), 4), "only QQQ agrees": only_q, "only ^NDX agrees": only_n,
            "McNemar p": round(min(1.0, 2 * sum(comb(m, i) for i in range(lo + 1)) / 2 ** m), 5) if m else None}
        d = h.index.intersection(n.index)
        res["HistData against Yahoo's index, bp [median, 95%, worst]"] = [round(float(x), 1) for x in np.percentile(
            np.abs(h.loc[d, BARS] / n.loc[d, BARS] - 1).to_numpy() * 1e4, [50, 95, 100])]
    OUT.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
