"""Variant paper test (2026-12-07, user request "yes and 4r for btc"). PRE-REGISTERED. Paper only: nothing is traded.

WHY: in iteration 24, two profit-target variants were ahead on part of the data, but the pre-registered rule did not
choose them:
  - US Tech 100's 1-sigma stop + 3R target was ahead in validation (1.07 vs 0.97) and out of sample (0.68 vs 0.61)
    but behind in training (0.65 vs 0.67);
  - bitcoin's 4xATR stop + 4R target was ahead in training and validation but behind out of sample (0.94 vs 0.97).
Only new data can show whether either lead is real. This test tracks them from 2026-12-07, next to the versions the
bot trades.

WHAT IS TRACKED, with the engines of research/stops/01_stops_targets.py, unchanged:
  US Tech 100 intraday momentum on QQQ 1-minute bars (Yahoo), a_run, 1 bp per side + 1 bp slippage on stop fills:
    - "no stop": the rule the alerts trade by default;
    - "1-sigma stop": the bot's optional setting (us100_stop_sigma = 1);
    - "stop + 3R target": the same stop plus a profit target at 3x the stop distance.
  Bitcoin long-only trend on Yahoo BTC-USD daily bars, b_run, 10 bp per side:
    - "version B": the rule the alerts follow;
    - "4xATR stop + 4R target": a trailing stop 4 x ATR(14) below the highest close since entry, plus a target at
      4x the entry stop distance.
DATA
  - Yahoo keeps 1-minute bars for about 30 days. Every run saves the complete QQQ sessions it can get to
    data/raw/forward/qqq_1m/, one file per full NYSE session (early closes and holidays are skipped, as in the
    research). A saved session is never overwritten. The results are recomputed from these files each time.
  - The trade alerts also save the bars at start-up and after each close. If nothing runs for about 4 weeks, sessions
    are lost. Lost sessions, and sessions with more than 20% of minutes missing, are listed as gaps and left out of
    every variant alike.
  - Quiet minutes carry the last close, as in P0's live feed. The previous close is Yahoo's daily close of the
    previous session.
  - Bitcoin uses the crypto tracker's forward data (data/raw/forward/yahoo_BTC-USD.csv); version B must reproduce
    the tracker's returns to 1e-12, or the results are flagged.
RESULTS count from 2026-12-07: US sessions from that day, bitcoin days from that day's bar.
DECISION at the review on 2027-12-07, and not before:
  - the pairs compared: stop + 3R target vs 1-sigma stop; 1-sigma stop vs no stop; 4xATR + 4R vs version B;
  - ADOPT a variant only if its paper Sharpe is higher AND a paired stationary bootstrap gives p(difference <= 0)
    < 0.05 (block 10, 3000 draws);
  - higher with p >= 0.05: still PROMISING, and tracking continues; lower: REJECT.
  - Until the review, the figures are for information only. A year of data can confirm only a large difference.
FROZEN: state/variant_paper/config.json records the start, the review date and SHA-256 fingerprints of the engine
  functions and of this file's data functions. A later change is flagged, and the results stop counting.

  python -m bot.variant_paper --init   # freeze the test (once)
  python -m bot.variant_paper          # save the latest minute bars, then show the results
  python -m bot.variant_paper --save   # only save the minute bars

This is research, not investment advice.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from bot import crypto_trend_paper as CT
from bot import nyse
from qtr import intraday as I

ROOT = Path(__file__).resolve().parents[1]
ENGINE_FILE = ROOT / "research" / "stops" / "01_stops_targets.py"
ARCHIVE = ROOT / "data" / "raw" / "forward" / "qqq_1m"
STATE = ROOT / "state" / "variant_paper"
RUNLOG = ROOT / "logs" / "variant_paper" / "runs.jsonl"
START = pd.Timestamp("2026-12-07")
REVIEW = pd.Timestamp("2027-12-07")
ARCHIVE_FROM = pd.Timestamp("2026-11-01")      # the 14-session band needs sessions before START
WINDOW_DAYS = 28                                # Yahoo's 1-minute bars reach back about 30 days
SYMBOL = "QQQ"
NY = "America/New_York"
N = 390
MAX_FILLED = 0.20                               # sessions with more missing minutes count as gaps
MIN_DAYS = 20                                   # Sharpe and yearly figures are shown from this many days
US = {"no stop": {}, "1-sigma stop": {"stop_k": 1.0}, "stop + 3R target": {"stop_k": 1.0, "target_m": 3.0}}
BTC = {"version B": {}, "4xATR stop + 4R target": {"stop_k": 4.0, "target_m": 4.0}}
PAIRS = [("US Tech 100", "stop + 3R target", "1-sigma stop"), ("US Tech 100", "1-sigma stop", "no stop"),
         ("Bitcoin", "4xATR stop + 4R target", "version B")]
PPY = {"US Tech 100": 252, "Bitcoin": 365}
_E = None


def engine():
    """research/stops/01_stops_targets.py, loaded by path (it has no side effects on import)."""
    global _E
    if _E is None:
        spec = importlib.util.spec_from_file_location("it24_variant_paper", ENGINE_FILE)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _E = m
    return _E


# =============================================================================== QQQ minute archive
def _yahoo_minutes(start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """QQQ 1-minute OHLC from Yahoo between two dates (end excluded), New York time, at most 7 days per request."""
    import yfinance as yf
    frames, s = [], start
    while s < end:
        e = min(s + pd.Timedelta(days=7), end)
        df = yf.download(SYMBOL, start=str(s.date()), end=str(e.date()), interval="1m", progress=False,
                         auto_adjust=False, multi_level_index=False)
        if df is not None and not df.empty:
            df.index = df.index.tz_convert(NY)
            frames.append(df[["Open", "High", "Low", "Close"]])
        s = e
    if not frames:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close"], index=pd.DatetimeIndex([], tz=NY))
    out = pd.concat(frames).sort_index()
    return out[~out.index.duplicated()]


def _yahoo_closes(start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    """QQQ daily closes (Yahoo, not dividend-adjusted, like the minute bars) between two dates."""
    import yfinance as yf
    df = yf.download(SYMBOL, start=str(start.date()), end=str(end.date()), interval="1d", progress=False,
                     auto_adjust=False, multi_level_index=False)
    if df is None or df.empty:
        return pd.Series(dtype=float)
    idx = pd.DatetimeIndex(df.index)
    idx = idx.tz_localize(None) if idx.tz is not None else idx
    return pd.Series(df["Close"].to_numpy(float), index=idx.normalize())


def session_array(g: pd.DataFrame):
    """(390 x 4 OHLC, filled-minute mask, last published minute) of one regular session from its 1-minute rows
    (New York time). Quiet minutes carry the last close, as in P0's live feed. None if the 09:30 bar is missing."""
    m = (g.index.hour * 60 + g.index.minute - 570).to_numpy()
    keep = (m >= 0) & (m < N)
    a = np.full((N, 4), np.nan)
    a[m[keep]] = g[["Open", "High", "Low", "Close"]].to_numpy(float)[keep]
    ok = np.isfinite(a).all(axis=1)
    if not ok[0]:
        return None
    last = int(np.flatnonzero(ok).max())
    for k in range(1, N):
        if not ok[k]:
            a[k] = a[k - 1, 3]
    return a, ~ok, last


def write_session(archive: Path, day: pd.Timestamp, a: np.ndarray, filled: np.ndarray, prev_close: float) -> Path:
    archive.mkdir(parents=True, exist_ok=True)
    path = archive / f"{pd.Timestamp(day).date()}.csv"
    pd.DataFrame({"minute": np.arange(N), "open": a[:, 0], "high": a[:, 1], "low": a[:, 2], "close": a[:, 3],
                  "filled": filled.astype(int), "prev_close": prev_close}).to_csv(path, index=False)
    return path


def save_minutes(now: pd.Timestamp | None = None, fetch=None, closes=None, archive: Path | None = None) -> dict:
    """Save each complete full NYSE session that Yahoo still has and the archive lacks. A session of today counts as
    complete from 16:15 New York if at most 5 final minutes are missing, and from 20:00 in any case (P0's rule)."""
    now = now if now is not None else pd.Timestamp.now(tz=NY)
    archive, fetch, closes = archive or ARCHIVE, fetch or _yahoo_minutes, closes or _yahoo_closes
    today = now.tz_localize(None).normalize()
    lo = max(today - pd.Timedelta(days=WINDOW_DAYS), ARCHIVE_FROM)
    todo = [d for d in nyse.sessions(lo, today)
            if not nyse.is_early_close(d) and not (archive / f"{d.date()}.csv").exists()]
    if today in todo and now < today.tz_localize(NY) + pd.Timedelta(hours=16, minutes=15):
        todo.remove(today)
    if not todo:
        return {"saved": [], "note": "up to date"}
    bars = fetch(min(todo) - pd.Timedelta(days=1), max(todo) + pd.Timedelta(days=2))
    if bars is None or bars.empty:
        return {"saved": [], "note": "Yahoo returned no 1-minute bars"}
    cl = closes(min(todo) - pd.Timedelta(days=10), max(todo) + pd.Timedelta(days=1))
    day_of = bars.index.tz_convert(NY).normalize().tz_localize(None)
    saved = []
    for d in todo:
        res = session_array(bars[day_of == d])
        if res is None:
            continue
        a, filled, last = res
        if d == today and not (now >= d.tz_localize(NY) + pd.Timedelta(hours=20) or last >= N - 6):
            continue
        prev = nyse.previous_session(d)
        pc = float(cl.loc[prev]) if prev in cl.index else float("nan")
        write_session(archive, d, a, filled, pc)
        saved.append(str(d.date()))
    return {"saved": saved, "note": f"saved {len(saved)} session(s)" if saved else "nothing new was complete"}


def load_panel(archive: Path | None = None):
    """(IntradayData of the saved sessions, [sessions left out for missing minutes])."""
    archive = archive or ARCHIVE
    days, bars, pcs, bad = [], [], [], []
    for f in sorted(archive.glob("*.csv")):
        x = pd.read_csv(f)
        if len(x) != N or x["filled"].mean() > MAX_FILLED:
            bad.append(f.stem)
            continue
        days.append(pd.Timestamp(f.stem))
        bars.append(x[["open", "high", "low", "close"]].to_numpy(float))
        pcs.append(float(x["prev_close"].iloc[0]))
    if not days:
        return None, bad
    a = np.stack(bars)
    return I.IntradayData(pd.DatetimeIndex(days), a[:, :, 0], a[:, :, 1], a[:, :, 2], a[:, :, 3],
                          np.zeros(a.shape[:2]), np.array(pcs)), bad


# =============================================================================== results
def us_daily(panel) -> pd.DataFrame:
    """Daily returns of the US variants (a_run), and whether each session had its 14-session band."""
    E = engine()
    inp = E.a_inputs(panel)
    out = pd.DataFrame({name: E.a_run(panel, inp, **kw)[0] for name, kw in US.items()})
    out["band"] = ~np.isnan(inp[0]).any(axis=1)
    return out


def btc_frame(fwd):
    """b_run's input (research b_inputs, plus the forward days), and the crypto tracker's version-B returns."""
    x = CT.instrument(CT.prices("BTC-USD", fwd), "BTC-USD")
    a, b, r_cc, pos, signs = CT.versions(x)
    atr = pd.Series(CT.research().atr(x["H"], x["L"], x["C"], 14), index=x["dates"])
    df = pd.DataFrame({"O": x["O"], "H": x["H"], "L": x["L"], "C": x["C"], "share": pos.to_numpy(),
                       "atr": atr.to_numpy()}, index=x["dates"])
    return df, b


def btc_daily(df) -> pd.DataFrame:
    E = engine()
    return pd.DataFrame({name: E.b_run(df, **kw)[0] for name, kw in BTC.items()})


def fingerprints() -> dict:
    E = engine()
    return {"engine_sha256": CT.fingerprint([E.a_inputs, E.a_run, E.b_run], E),
            "tracker_sha256": CT.fingerprint([session_array, save_minutes, load_panel, us_daily, btc_frame, btc_daily],
                                             sys.modules[__name__])}


def summary(r: pd.Series, ppy: int) -> dict:
    r = r.fillna(0.0)
    out = {"days": int(len(r)), "return": float((1 + r).prod() - 1) if len(r) else 0.0}
    if len(r):
        out.update(worst_day=float(r.min()), max_drawdown=engine().stats(r, ppy)["max_drawdown"])
    if len(r) >= MIN_DAYS and r.std() > 0:
        s = engine().stats(r, ppy)
        out.update(sharpe=s["sharpe"], per_year=s["ann_return"])
    return out


def decide(a: pd.Series, b: pd.Series, ppy: int) -> dict:
    """The pre-registered review rule for one pair (variant a against b)."""
    E = engine()
    sa, sb = E.stats(a, ppy)["sharpe"], E.stats(b, ppy)["sharpe"]
    p = E.paired_p(a.fillna(0.0), b.fillna(0.0), ppy)
    return {"sharpe": sa, "against": sb, "p": p,
            "verdict": "ADOPT" if sa > sb and p < 0.05 else ("PROMISING" if sa > sb else "REJECT")}


def config(create: bool = False) -> dict:
    p = STATE / "config.json"
    if p.exists():
        if create:
            raise SystemExit("Already frozen (state/variant_paper/config.json); the freeze is never overwritten.")
        return json.loads(p.read_text())
    if not create:
        raise SystemExit("Variant paper test not frozen: run with --init first.")
    cfg = {"test": "VARIANT-PAPER: iteration 24 stop/target variants on new data (paper only)",
           "engine_file": str(ENGINE_FILE.relative_to(ROOT)), "start": str(START.date()), "review": str(REVIEW.date()),
           "us_variants": US, "btc_variants": BTC, "pairs": PAIRS, "max_filled": MAX_FILLED, **fingerprints(),
           "frozen_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    STATE.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=1))
    return cfg


def status(cfg: dict, refresh: bool = True, now: pd.Timestamp | None = None) -> dict:
    now = now if now is not None else pd.Timestamp.now(tz=NY)
    valid = all(fingerprints()[k] == cfg[k] for k in ("engine_sha256", "tracker_sha256"))
    panel, bad = load_panel()
    us = us_daily(panel) if panel is not None else pd.DataFrame(columns=[*US, "band"], index=pd.DatetimeIndex([]),
                                                                  dtype=float)
    us = us[(us.index >= START) & us["band"].astype(bool)].drop(columns="band")
    try:
        expected = [d for d in nyse.sessions(START, now.tz_localize(None).normalize() - pd.Timedelta(days=1))
                    if not nyse.is_early_close(d)] if now.tz_localize(None) > START else []
    except ValueError:                                  # the calendar file ends: no gap list
        expected = []
    gaps = [str(d.date()) for d in expected if d not in us.index]
    fwd, note = CT.fetch_forward("BTC-USD", refresh)
    df, b = btc_frame(fwd)
    btc_all = btc_daily(df)
    engine_ok = float((btc_all["version B"] - b).abs().max()) < 1e-12
    btc = CT.forward_window(btc_all)
    led = {"US Tech 100": us, "Bitcoin": btc}
    out = {"run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "valid": valid and engine_ok,
           "code_unchanged": valid, "btc_engine_check": engine_ok, "btc_data": note,
           "us_saved_through": str(panel.dates[-1].date()) if panel is not None else None,
           "btc_data_through": str(df.index[-1].date()), "us_gaps": gaps, "us_incomplete_sessions": bad,
           "stats": {m: {v: summary(led[m][v], PPY[m]) for v in led[m].columns} for m in led}}
    if now.tz_localize(None) >= REVIEW:
        out["review"] = {f"{a} vs {b}": decide(led[m][a], led[m][b], PPY[m]) for m, a, b in PAIRS}
    STATE.mkdir(parents=True, exist_ok=True)
    us.to_csv(STATE / "ledger_us100.csv")
    btc.to_csv(STATE / "ledger_btc.csv")
    RUNLOG.parent.mkdir(parents=True, exist_ok=True)
    with open(RUNLOG, "a") as f:
        f.write(json.dumps(out, default=float) + "\n")
    return out


def _pct(x, digits=1):
    return "-" if x is None else f"{x:+.{digits}%}"


def show(cfg: dict, out: dict, saved: dict | None = None) -> None:
    print("Variant paper test: paper only, nothing is traded. "
          f"Results from {cfg['start']}; decision on {cfg['review']}.")
    print(f"Frozen {cfg['frozen_utc']}. Code unchanged since the freeze: {'yes' if out['code_unchanged'] else 'NO'}"
          + ("" if out["btc_engine_check"] else " | BITCOIN ENGINE CHECK FAILED: results do not count"))
    if saved is not None:
        print(f"QQQ minute bars: {saved['note']}{' (' + ', '.join(saved['saved']) + ')' if saved['saved'] else ''}.")
    heads = {"US Tech 100": f"US Tech 100 intraday momentum (QQQ 1-minute, 1 bp per side); minute bars saved through "
                            f"{out['us_saved_through']}",
             "Bitcoin": f"Bitcoin long-only trend (daily, 10 bp per side); data through {out['btc_data_through']}"}
    for m, st in out["stats"].items():
        print(f"\n{heads[m]}")
        print(f"  {'variant':24s} {'days':>5s} {'total':>8s} {'per year':>9s} {'Sharpe':>7s} {'worst day':>10s} "
              f"{'max drop':>9s}")
        for v, s in st.items():
            sh = f"{s['sharpe']:+.2f}" if "sharpe" in s else "-"
            print(f"  {v:24s} {s['days']:5d} {_pct(s['return']):>8s} {_pct(s.get('per_year')):>9s} {sh:>7s} "
                  f"{_pct(s.get('worst_day'), 2):>10s} {_pct(s.get('max_drawdown')):>9s}")
        if m == "US Tech 100":
            print(f"  Sessions missing (left out of every variant): {', '.join(out['us_gaps']) or 'none'}")
    if "review" in out:
        print("\nREVIEW (pre-registered rule: ADOPT needs a higher Sharpe and p < 0.05)")
        for k, r in out["review"].items():
            print(f"  {k}: {r['sharpe']:+.2f} vs {r['against']:+.2f}, p = {r['p']:.3f} -> {r['verdict']}")
    else:
        print(f"\nSharpe and yearly figures appear from {MIN_DAYS} days on. Nothing is decided before {cfg['review']}; "
              "a year of data can confirm only a large difference.")
    print("This is research, not investment advice.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--init", action="store_true", help="freeze the test (once)")
    ap.add_argument("--save", action="store_true", help="only save new QQQ minute bars")
    ap.add_argument("--offline", action="store_true", help="use saved data only (no download)")
    a = ap.parse_args(argv)
    if a.init:
        cfg = config(create=True)
        print(f"Frozen {cfg['frozen_utc']}: results from {cfg['start']}, decision on {cfg['review']}.")
    if a.save:
        r = save_minutes()
        print(f"QQQ minute bars: {r['note']}{' (' + ', '.join(r['saved']) + ')' if r['saved'] else ''}.")
        return
    cfg = config()
    saved = None
    if not a.offline:
        try:
            saved = save_minutes()
        except Exception as e:                           # offline or Yahoo down: show what is saved
            saved = {"saved": [], "note": f"not updated ({type(e).__name__}: {e})"}
    show(cfg, status(cfg, refresh=not a.offline), saved)


if __name__ == "__main__":
    main()
