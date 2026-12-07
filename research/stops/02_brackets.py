"""Iteration 25 (2026-12-07): set-and-forget brackets (stop-loss + take-profit) on the two alert strategies.
PRE-REGISTERED.

The user can't watch the market, so every alert should come with a stop-loss and a take-profit that the user sets
once in the Capital.com app. The broker then closes the trade. The user asked for "high risk to reward". So each
entry here carries a stop and a target at R times the stop distance, with R of 3 or more for bitcoin. The trade then
exits ONLY at the stop or the target; the rule's own exit signals are not used.

A. BITCOIN, daily (Yahoo BTC-USD, research snapshot 2015-05..2026-11; costs 10 bp per side):
   - Entry: at a daily close, with no trade open, when more than half of the 9 trend rules are long (version B's
     share > 0.5). It is a full position, unlike version B's fractional one. It re-enters at a later close if the
     majority is still long.
   - Stop: k x ATR(14) below the entry, known at the entry close. Target: R x that distance above the entry.
     k in {1.5, 2, 3}, R in {3, 4, 5}: 9 variants.
   - Fills: checked on daily bars. A gap fills at the open; otherwise at the level. A day touching both counts as
     the stop.
   - Base: version B as it stands, with its own exits.
B. US TECH 100 intraday (HistData NSXUSD 1-minute 2010-11..2026-11; 1 bp per side, plus 1 bp slippage on stop fills):
   - Entry: the noise-boundary rule at the 30-minute checks, when flat, filled at the next minute's open.
   - Stop: 1 sigma from the entry. Target: R x sigma, R in {2, 3, 4}: 3 variants.
   - Exits only at the stop, the target or the 16:00 close; the rule's own exits and reversals are not used.
   - Re-entry is allowed at a later check after a stop or a target.
   - Base: the 1-sigma stop with the rule's own exits (iteration 24's S1, what the bot trades now).
SELECTION AND VERDICT, as in iteration 24:
  - The variant with the highest training net Sharpe is chosen.
  - PASS: validation >= base, AND out of sample > base with a paired stationary bootstrap p < 0.05.
  - PROMISING: validation >= base and out of sample > base, but p >= 0.05.
  - REJECT: otherwise.
  - Bitcoin windows: training 2015-05..2020, validation 2021-22, out of sample 2023-26.
  - US Tech 100 windows: training 2010-11..2018, validation 2019-22, out of sample 2023-26.
REPORTED, NOT CRITERIA: trades per year (alerts to act on), win rate, average win / loss, worst trade, max drawdown.
COUNTED TRIALS: 12 (9 + 3). Both markets' data was seen before, so the split protects only the choice of variant.
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
import pandas as pd

from qtr import intraday as I
from qtr import registry as REG

spec = importlib.util.spec_from_file_location("it24", ROOT / "research" / "stops" / "01_stops_targets.py")
E = importlib.util.module_from_spec(spec)
spec.loader.exec_module(E)
OUT = ROOT / "results" / "stops"


def btc_bracket(df, k, R, thresh=0.5, cost=E.B_COST):
    """Daily returns and trade returns of set-and-forget long brackets on the trend composite."""
    O, H, L, C, share, atr = (df[c].to_numpy() for c in ("O", "H", "L", "C", "share", "atr"))
    T = len(C)
    rets, trades, days = np.zeros(T), [], []
    pos, entry, stop, tgt, t_in = 0, np.nan, np.nan, np.nan, 0
    for t in range(1, T):
        if pos:
            if O[t] <= stop:
                px = O[t]
            elif O[t] >= tgt:
                px = O[t]
            elif L[t] <= stop:
                px = stop
            elif H[t] >= tgt:
                px = tgt
            else:
                px = None
            if px is not None:
                rets[t] = px / C[t - 1] - 1 - cost
                trades.append(px / entry - 1 - 2 * cost)
                days.append(t - t_in)
                pos = 0
            else:
                rets[t] = C[t] / C[t - 1] - 1
        if not pos and share[t] > thresh and np.isfinite(atr[t]) and atr[t] > 0:
            entry, dist = C[t], k * atr[t]
            stop, tgt, t_in = entry - dist, entry + R * dist, t
            rets[t] -= cost
            pos = 1
    return pd.Series(rets, index=df.index), np.array(trades), np.array(days)


def us_bracket(d, inp, R, stop_k=1.0):
    """Daily returns and trade returns of set-and-forget intraday brackets (stop, target or the close)."""
    sigma, tw, top, bot = inp
    n = d.C.shape[1]
    checks = list(range(29, n - 30, 30))
    daily, trades = np.zeros(len(d)), []
    for i in range(len(d)):
        if np.isnan(sigma[i]).any():
            continue
        O, H, L, C = d.O[i], d.H[i], d.L[i], d.C[i]
        pos, entry, stop, tgt, last, ret = 0, 0.0, np.nan, np.nan, 0, 0.0

        def scan(b0, b1):
            if b1 < b0:
                return None
            lo, hi, op = L[b0:b1 + 1], H[b0:b1 + 1], O[b0:b1 + 1]
            s_hit = lo <= stop if pos > 0 else hi >= stop
            t_hit = hi >= tgt if pos > 0 else lo <= tgt
            js = int(np.argmax(s_hit)) if s_hit.any() else None
            jt = int(np.argmax(t_hit)) if t_hit.any() else None
            if js is not None and (jt is None or js <= jt):
                px = min(op[js], stop) if pos > 0 else max(op[js], stop)
                return px * ((1 - E.A_SLIP) if pos > 0 else (1 + E.A_SLIP))
            if jt is not None:
                return max(op[jt], tgt) if pos > 0 else min(op[jt], tgt)
            return None

        for k in checks:
            if pos != 0:
                px = scan(last, k)
                if px is not None:
                    r = pos * (px / entry - 1) - E.A_COST
                    ret += r
                    trades.append(r - E.A_COST)
                    pos = 0
            if pos == 0:
                c = C[k]
                ub, lb = top[i] * (1 + sigma[i, k]), bot[i] * (1 - sigma[i, k])
                want = 1 if c > ub else (-1 if c < lb else 0)
                if want:
                    pos, entry = want, O[k + 1]
                    dist = stop_k * sigma[i, k]
                    stop, tgt = entry * (1 - pos * dist), entry * (1 + pos * R * dist)
                    ret -= E.A_COST
            last = k + 1
        if pos != 0:
            px = scan(last, n - 1)
            px = C[-1] if px is None else px
            r = pos * (px / entry - 1) - E.A_COST
            ret += r
            trades.append(r - E.A_COST)
        daily[i] = ret
    return pd.Series(daily, index=d.dates), np.array(trades)


def trade_profile(trades, days_span):
    t = trades[np.isfinite(trades)]
    w, l = t[t > 0], t[t < 0]
    return {"trades_per_year": len(t) / days_span, "win_rate": float(len(w) / len(t)) if len(t) else None,
            "avg_win": float(w.mean()) if len(w) else None, "avg_loss": float(l.mean()) if len(l) else None}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    df, b_ref = E.b_inputs()
    base_b = E.b_run(df)
    sel = df.index >= "2015-05-01"
    years_b = (df.index[-1] - pd.Timestamp("2015-05-01")).days / 365.25
    vb, prof_b = {}, {}
    for k in (1.5, 2, 3):
        for R in (3, 4, 5):
            s, t, dd = btc_bracket(df, k, R)
            key = f"ATR{k:g} stop + {R}R target"
            vb[key] = (s[sel], t)
            prof_b[key] = {**trade_profile(t, years_b), "median_days_held": float(np.median(dd)) if len(dd) else None}
    prof_b["base"] = trade_profile(base_b[1], years_b)
    ev_b = E.evaluate("A. Bitcoin set-and-forget brackets (10 bp per side)", (base_b[0][sel], base_b[1]), vb,
                      E.B_SPLIT, 365)
    E.show(ev_b)

    d, _ = I.quality_filter(I.load_histdata("NSXUSD"))
    inp = E.a_inputs(d)
    base_a = E.a_run(d, inp, stop_k=1.0)
    years_a = (d.dates[-1] - d.dates[0]).days / 365.25
    va, prof_a = {}, {}
    for R in (2, 3, 4):
        s, t = us_bracket(d, inp, R)
        key = f"1-sigma stop + {R}R target, no rule exits"
        va[key] = (s, t)
        prof_a[key] = trade_profile(t, years_a)
    prof_a["base"] = trade_profile(base_a[1], years_a)
    ev_a = E.evaluate("B. US Tech 100 set-and-forget brackets (1 bp per side)", base_a, va, E.A_SPLIT, 252)
    E.show(ev_a)

    for name, prof in (("bitcoin", prof_b), ("US Tech 100", prof_a)):
        print(f"\ntrade profile, {name}:")
        for key, p in prof.items():
            print(f"  {key:42s} {p['trades_per_year']:6.1f} trades/yr, win {p['win_rate'] or 0:.0%}, "
                  f"avg win {p['avg_win'] or 0:+.2%}, avg loss {p['avg_loss'] or 0:+.2%}"
                  + (f", median {p['median_days_held']:.0f} days held" if p.get("median_days_held") else ""))
    json.dump({"A_bitcoin": {**ev_b, "trade_profile": prof_b}, "B_us100": {**ev_a, "trade_profile": prof_a}},
              open(OUT / "it25_results.json", "w"), indent=2, default=float)
    for ev, fam, data in ((ev_b, "brackets-crypto", "Yahoo BTC-USD daily; train 2015-20, valid 2021-22, OOS 2023-26"),
                          (ev_a, "brackets-intraday", "HistData NSXUSD 1-minute; train 2010-18, valid 2019-22, OOS 2023-26")):
        for key, r in ev["results"].items():
            if key == "base":
                continue
            decision = ("candidate" if ev["verdict"] != "REJECT" else "rejected") if key == ev["chosen"] else "rejected"
            REG.log_experiment("it25-brackets", fam, f"{ev['name'][:40]} + {key}", {"variant": key}, data,
                               {"is_sharpe": r["train"]["sharpe"], "validation_sharpe": r["validation"]["sharpe"],
                                "oos_sharpe": r["oos"]["sharpe"] if key == ev["chosen"] else float("nan")}, decision)


if __name__ == "__main__":
    main()
