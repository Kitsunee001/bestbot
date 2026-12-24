"""CRYPTO-TREND paper tracker: a pre-registered forward test of iteration 12's crypto trend composite on BTC and
ETH. Set up 2026-12-06 at the user's request. Paper only: it trades nothing and costs nothing.

WHAT IS TRACKED
The rules are frozen. The engine imports the research code and re-implements none of it.
  A. CT long/short (the iteration-12 rule):
     - The equal-weight composite of iteration 11's 9 daily trend and breakout rules on each coin: #1 EMA 20/50+200,
       #2 ADX, #3 Donchian, #4 Ichimoku, #5 Supertrend, #7 squeeze, #8 volatility expansion, #9 retest, #10 volume
       breakout.
     - Run with iteration 11's engine (realise): decided at the close, executed at the next open, sized to 10%
       volatility per rule, 10 bp per side, returns in excess of cash.
     - BTC and ETH are weighted equally.
     - This is iteration 12's near miss: Sharpe 0.66, t 1.84 on 20 other coins.
  B. CT long-only at 1:1 (descriptive only; chosen after seeing iteration 12):
     - The share of the 9 rules that are long sets the fraction of each coin's half of the account held (0-100%,
       no leverage).
     - Traded at the close that gives the signal (in practice just after 00:00 UTC), 10 bp per side, no interest on
       cash. Trading one full day later cut the 2015-2026 backtest from 44% to 41% a year (Sharpe 1.40 -> 1.33).
     - Shown as a $25 paper account, the user's planned size.
  Benchmark: buy and hold BTC and ETH 50/50, at 1:1.

DATA
  - Yahoo daily BTC-USD and ETH-USD, the research source.
  - The research snapshot (data/raw/yahoo_*.csv, to 2026-11-30) is never modified. New days are downloaded free
    into data/raw/forward/.
  - Only complete UTC days are used: the current day is dropped. Signals use the full history, exactly as in the
    research engine.

FORWARD PERIOD
  - Results start 2026-12-07; the first decision is the close of 2026-12-06.
  - Every run recomputes the whole forward period from the frozen rules and the data, so missed days are caught up.

FREEZE
  --init stores fingerprints of:
    - the source code the rules depend on: the 9 rule functions, realise, and every helper and constant they use;
    - this tracker's own calculation functions.
  If either changes, the status marks the forward results invalid.

JUDGED in December 2027 (12 months), as pre-registered here:
  - A: report net Sharpe, t and max drawdown. CRYPTO-TREND-COMPOSITE moves from rejected (near miss) to
    oos-promising only if both hold:
      - A's forward Sharpe is > 0;
      - iteration 12's 7.8 years and the forward year together reach t >= 2 (pooled).
  - B: "worth considering" only if, over the year, its max drawdown is smaller than buy-and-hold's and its Sharpe is
    at least buy-and-hold's. B was chosen after seeing data, so this test alone can never validate it.
  - Nothing here ever trades real money automatically.

  python -m bot.crypto_trend_paper --init   # freeze (once)
  python -m bot.crypto_trend_paper          # update the free data and show the status
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import inspect
import json
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "state" / "crypto_trend"
RUNLOG = ROOT / "logs" / "crypto_trend" / "runs.jsonl"
FORWARD_DATA = ROOT / "data" / "raw" / "forward"
RULES_FILE = ROOT / "research" / "user20" / "01_twenty_strategies.py"
START = pd.Timestamp("2026-12-07")
JUDGED = "2027-12"
COINS = ["BTC-USD", "ETH-USD"]
COST_B = 10e-4
ACCOUNT_B = 25.0
PPY = 365
_U = None


# =============================================================================== research code (imported, frozen)
def research():
    global _U
    if _U is None:
        spec = importlib.util.spec_from_file_location("u20_crypto_paper", RULES_FILE)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _U = m
    return _U


def trend_rules():
    return [r for r in research().DAILY if r[2] in ("trend-following", "breakout")]


def fingerprint(objs, module) -> str:
    """SHA-256 of the source of the given functions and of every module function / simple constant they use."""
    seen, parts = set(), []

    def visit_code(code):
        for name in code.co_names:
            visit_name(name)
        for c in code.co_consts:
            if isinstance(c, types.CodeType):
                visit_code(c)

    def visit_name(name):
        if name not in module.__dict__ or name in seen:
            return
        val = module.__dict__[name]
        if isinstance(val, types.FunctionType) and val.__module__ == module.__name__:
            seen.add(name)
            parts.append(inspect.getsource(val))
            visit_code(val.__code__)
        elif isinstance(val, (int, float, str, tuple, list, dict)) and not name.startswith("_"):
            seen.add(name)
            parts.append(f"{name} = {val!r}")

    for o in objs:
        visit_name(o.__name__)
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def fingerprints() -> dict:
    u = research()
    rules = fingerprint([fn for *_, fn, _sp in trend_rules()] + [u.realise], u)
    me = fingerprint([instrument, versions, prices], sys.modules[__name__])
    return {"rules_sha256": rules, "tracker_sha256": me}


# =============================================================================== data and calculation
def prices(coin: str, forward: pd.DataFrame | None, today: pd.Timestamp | None = None) -> pd.DataFrame:
    """Research snapshot (never modified) plus complete forward days."""
    snap = research().yahoo(coin)
    if forward is None or forward.empty:
        return snap
    today = today if today is not None else pd.Timestamp(datetime.now(timezone.utc).date())
    fwd = forward[(forward.index > snap.index[-1]) & (forward.index < today)]
    fwd = fwd[fwd["close"].notna() & (fwd["close"] > 0)]
    out = pd.concat([snap, fwd[snap.columns.intersection(fwd.columns)]]).sort_index()
    out.index.name = snap.index.name
    return out


def instrument(df: pd.DataFrame, coin: str) -> dict:
    """The crypto branch of the research loader (load_instruments), on any price table."""
    u = research()
    O, H, L, C, V = (np.array(df[c], float) for c in ("open", "high", "low", "close", "volume"))
    prevc = np.r_[C[0], C[:-1]]
    O = np.where(O > 0, O, prevc)
    H = np.fmax(np.fmax(H, O), C)
    L = np.fmin(np.fmin(L, O), C)
    V = np.nan_to_num(V)
    ann = (u.RF * 252).reindex(df.index.union(u.RF.index)).ffill().reindex(df.index)
    rf = np.nan_to_num(np.array(ann / 365.0, float))
    return dict(name=coin, cls="crypto", dates=df.index, O=O, H=H, L=L, C=C, V=V, has_vol=True, rf=rf, ppy=365, ex=None)


def versions(x: dict):
    """A: CT long/short daily net excess return (research engine). B: CT long-only 1:1. Also close-to-close returns,
    B's position (share of rules long, decided at each close) and each rule's signal."""
    u = research()
    nets, longs, signs = [], [], {}
    for num, name, fam, fn, sp in trend_rules():
        p = np.nan_to_num(np.asarray(fn(x), float))
        nets.append(u.realise(x, p)["net"].to_numpy())
        longs.append((p > 0).astype(float))
        signs[num] = p
    idx = x["dates"]
    a = pd.Series(np.mean(nets, axis=0), index=idx)
    pos = pd.Series(np.mean(longs, axis=0), index=idx)
    held = pos.shift(1).fillna(0.0)
    r_cc = pd.Series(x["C"], index=idx).pct_change().fillna(0.0)
    b = held * r_cc - COST_B * held.diff().abs().fillna(held.abs())
    return a, b, r_cc, pos, pd.DataFrame(signs, index=idx)


def fetch_forward(coin: str, refresh: bool = True) -> tuple[pd.DataFrame | None, str]:
    from qtr.data import download_yahoo
    path = FORWARD_DATA / f"yahoo_{coin}.csv"
    try:
        return download_yahoo(coin, start="2026-11-01", refresh=refresh, cache_dir=FORWARD_DATA), "updated" if refresh else "cached"
    except Exception as e:                                          # offline: fall back to the last download
        if path.exists():
            return pd.read_csv(path, index_col=0, parse_dates=True), f"cached (update failed: {type(e).__name__})"
        return None, f"no forward data ({type(e).__name__})"


def forward_window(s: pd.Series | pd.DataFrame, today: pd.Timestamp | None = None):
    today = today if today is not None else pd.Timestamp(datetime.now(timezone.utc).date())
    return s[(s.index >= START) & (s.index < today)]


def stats(r: pd.Series) -> dict:
    r = r.fillna(0.0)
    w = (1 + r).cumprod()
    sd = r.std()
    out = {"days": int(len(r)), "return": float(w.iloc[-1] - 1) if len(r) else 0.0,
           "max_drawdown": float((w / w.cummax().clip(lower=1.0) - 1).min()) if len(r) else 0.0}
    if len(r) >= 20 and sd > 0:
        out["sharpe"] = float(r.mean() / sd * np.sqrt(PPY))
        out["t"] = out["sharpe"] * np.sqrt(len(r) / PPY)
    return out


def compute(refresh: bool = True):
    per, notes = {}, {}
    for coin in COINS:
        fwd, notes[coin] = fetch_forward(coin, refresh)
        df = prices(coin, fwd)
        a, b, r_cc, pos, signs = versions(instrument(df, coin))
        per[coin] = {"A": a, "B": b, "BH": r_cc, "pos": pos, "signs": signs, "last": df.index[-1]}
    cols = {}
    for k in ("A", "B", "BH"):
        for coin in COINS:
            cols[f"{k} {coin[:3]}"] = forward_window(per[coin][k])
    led = pd.DataFrame(cols).fillna(0.0)
    for k in ("A", "B", "BH"):
        led[k] = led[[f"{k} {c[:3]}" for c in COINS]].mean(axis=1)
    for coin in COINS:
        led[f"B position {coin[:3]}"] = forward_window(per[coin]["pos"])
    return led, per, notes


# =============================================================================== freeze and status
def config(create: bool = False) -> dict:
    p = STATE / "config.json"
    if p.exists():
        if create:
            raise SystemExit("Already initialised (state/crypto_trend/config.json); the freeze is never overwritten.")
        return json.loads(p.read_text())
    if not create:
        raise SystemExit("Crypto trend tracker not initialised: run with --init first.")
    cfg = {"strategy": "CRYPTO-TREND-COMPOSITE forward test (iteration 12 rule) + long-only 1:1 view",
           "rules_file": str(RULES_FILE.relative_to(ROOT)), "rules": [f"#{n} {name}" for n, name, *_ in trend_rules()],
           "coins": COINS, "forward_start": str(START.date()), "judged": JUDGED, "cost_per_side_b": COST_B,
           "account_b_usd": ACCOUNT_B, **fingerprints(),
           "frozen_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    STATE.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=1))
    return cfg


def status(cfg: dict, refresh: bool = True) -> dict:
    fp = fingerprints()
    valid = fp["rules_sha256"] == cfg["rules_sha256"] and fp["tracker_sha256"] == cfg["tracker_sha256"]
    led, per, notes = compute(refresh)
    STATE.mkdir(parents=True, exist_ok=True)
    led.to_csv(STATE / "ledger.csv")
    s = {k: stats(led[k]) if len(led) else stats(pd.Series(dtype=float)) for k in ("A", "B", "BH")}
    latest = {coin[:3]: {"data_through": str(per[coin]["last"].date()),
                         "rules_long": int((per[coin]["signs"].iloc[-1] > 0).sum()),
                         "rules_short": int((per[coin]["signs"].iloc[-1] < 0).sum()),
                         "b_share_long": float(per[coin]["pos"].iloc[-1])} for coin in COINS}
    out = {"run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "valid": valid, "data": notes,
           "forward_days": int(len(led)), "stats": s, "latest": latest,
           "b_account_usd": ACCOUNT_B * (1 + s["B"]["return"]), "bh_account_usd": ACCOUNT_B * (1 + s["BH"]["return"])}
    RUNLOG.parent.mkdir(parents=True, exist_ok=True)
    with open(RUNLOG, "a") as f:
        f.write(json.dumps(out, default=float) + "\n")
    return out


def show(cfg: dict, out: dict):
    print(f"CRYPTO-TREND paper tracker | forward from {cfg['forward_start']} | judged {cfg['judged']} | paper only")
    if not out["valid"]:
        print("!! The rule code or this tracker changed since the freeze: forward results are INVALID.")
    for coin, n in out["data"].items():
        print(f"  {coin}: data {n}; complete days through {out['latest'][coin[:3]]['data_through']}")
    if out["forward_days"] == 0:
        print("  No forward days yet: the first result is the UTC day 2026-12-07 (decision at the close of 2026-12-06).")
    for k, lab in (("A", "A  CT long/short (iteration-12 rule, net excess)"), ("B", "B  CT long-only 1:1 (descriptive)"),
                   ("BH", "   Buy and hold 50/50 (benchmark)")):
        v = out["stats"][k]
        sh = f", Sharpe {v['sharpe']:.2f} (t {v['t']:.2f})" if "sharpe" in v else ""
        print(f"  {lab:50s} {v['days']:4d} days: return {v['return']:+.2%}, max DD {v['max_drawdown']:.1%}{sh}")
    print(f"  $25 paper account: B ${out['b_account_usd']:.2f}  vs  buy and hold ${out['bh_account_usd']:.2f}")
    print("  Next day's positions (decided at the latest close):")
    for coin, v in out["latest"].items():
        print(f"    {coin}: {v['rules_long']} of 9 rules long, {v['rules_short']} short -> B holds {v['b_share_long']:.0%} "
              f"of its {coin} half in {coin}, the rest in cash")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--init", action="store_true", help="freeze the rules and the start date (once)")
    ap.add_argument("--offline", action="store_true", help="use the last downloaded data")
    a = ap.parse_args(argv)
    cfg = config(create=a.init)
    if a.init:
        print(f"Frozen: rules {cfg['rules_sha256'][:12]}..., tracker {cfg['tracker_sha256'][:12]}...; "
              f"forward from {cfg['forward_start']}, judged {cfg['judged']}")
    show(cfg, status(cfg, refresh=not a.offline))


if __name__ == "__main__":
    main()
