"""Iteration 24 (2026-12-06): stop-losses and profit targets on the two alert strategies. PRE-REGISTERED.

The user approved the test in chat ("Yes, test them"). Neither strategy has a fixed stop or target; each exits by its
own rules at set checks. The question: does adding a protective stop, with or without a profit target, improve
them? A stop that rests at the broker would protect between checks, which matters with leverage.

A. US TECH 100 INTRADAY MOMENTUM (qtr.intraday.noise_momentum's rule; HistData NSXUSD 1-minute, 2010-11..2026-11)
   - Base: the rule as it stands. Checks every 30 minutes, fills at the next minute's open, flat at the close.
   - Costs: 1 bp per side, plus 1 bp of slippage on stop fills.
   - Variants: stops are monitored on every minute's low/high and filled at the level, or at the open if it gapped.
     A bar touching both the stop and the target counts as a stop.
       S(k):      stop at k x sigma from the entry, k in {0.5, 1, 2}. Sigma is the rule's own noise-band width at
                  the entry check (the 14-day average move from the open at that time of day).
       S(k)+T(m): the same stop, plus a profit target at m x the stop distance, m in {1, 2, 3}.
       RESTING:   the rule's own exit level as a resting stop: max(upper band, day average) for longs, min(lower
                  band, day average) for shorts, at the last check, monitored every minute.
     That is 13 variants. After a stop or target exit the rule is flat and may re-enter at the next check.
   - Split: TRAINING 2010-11..2018, VALIDATION 2019..2022, OUT-OF-SAMPLE 2023..2026-11.
B. BITCOIN LONG-ONLY TREND (the crypto tracker's version B: the share of 9 trend rules long; Yahoo BTC-USD daily,
   research snapshot 2015-05..2026-11)
   - Base: version B as it stands. 10 bp per side, traded at the signal's close.
   - Variants:
       trailing stop at k x ATR(14) below the highest close since entry, k in {2, 3, 4}; the ATR is known at the
       previous close, and the stop is checked on the day's low and filled at the level or the open;
       with or without a profit target at m x the entry stop distance above the entry, m in {2, 4}.
     That is 9 variants. After a stop or target exit the position stays out until the share of rules long rises
     above its level at the exit (a new rule turns long), or falls to 0 and starts again.
   - Split: TRAINING 2015-05..2020, VALIDATION 2021..2022, OUT-OF-SAMPLE 2023..2026-11.
SELECTION AND VERDICT, the same for A and B:
  - The variant with the highest training net Sharpe is chosen.
  - PASS: the chosen variant's validation Sharpe >= the base's, AND its out-of-sample Sharpe > the base's with a paired
    stationary bootstrap p(difference <= 0) < 0.05 (block 10, 3000 draws).
  - PROMISING: validation >= base and out-of-sample > base, but p >= 0.05.
  - REJECT (keep the rule's own exits): otherwise.
REPORTED, NOT CRITERIA: all variants in every window, worst trade, worst day, max drawdown, win rate, profit factor.
ENGINE CHECKS before any result: with no stop and no target, A reproduces noise_momentum's daily returns at 1 bp, and B
  reproduces the tracker's version-B daily returns, both to 1e-12.
COUNTED TRIALS: 22 (13 + 9). Both strategies' data was seen before, so the split protects only the choice of variant.
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
import pandas as pd

from bot import crypto_trend_paper as CT
from qtr import intraday as I
from qtr import registry as REG
from qtr.montecarlo import stationary_bootstrap_idx

OUT = ROOT / "results" / "stops"
A_COST, A_SLIP, B_COST = 1e-4, 1e-4, 10e-4
A_SPLIT = {"train": ("2010-11-01", "2018-12-31"), "validation": ("2019-01-01", "2022-12-31"), "oos": ("2023-01-01", "2026-11-30")}
B_SPLIT = {"train": ("2015-05-01", "2020-12-31"), "validation": ("2021-01-01", "2022-12-31"), "oos": ("2023-01-01", "2026-11-30")}


# =============================================================================== A: intraday engine
def a_inputs(d, lookback=14):
    move = np.abs(d.C / d.O[:, [0]] - 1)
    sigma = pd.DataFrame(move).rolling(lookback, min_periods=lookback).mean().shift(1).values
    tw = I.twap(d)
    top = np.maximum(d.O[:, 0], np.nan_to_num(d.prev_close, nan=d.O[:, 0]))
    bot = np.minimum(d.O[:, 0], np.nan_to_num(d.prev_close, nan=d.O[:, 0]))
    return sigma, tw, top, bot


def a_run(d, inp, stop_k=None, target_m=None, resting=False):
    """Daily returns and trade returns of the intraday rule with optional stop / target / resting exit stop."""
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
            """First stop/target hit in bars b0..b1 while holding: (bar, fill price) or None."""
            if b1 < b0 or (np.isnan(stop) and np.isnan(tgt)):
                return None
            lo, hi, op = L[b0:b1 + 1], H[b0:b1 + 1], O[b0:b1 + 1]
            if pos > 0:
                s_hit = lo <= stop if np.isfinite(stop) else np.zeros(len(lo), bool)
                t_hit = hi >= tgt if np.isfinite(tgt) else np.zeros(len(lo), bool)
            else:
                s_hit = hi >= stop if np.isfinite(stop) else np.zeros(len(lo), bool)
                t_hit = lo <= tgt if np.isfinite(tgt) else np.zeros(len(lo), bool)
            js = int(np.argmax(s_hit)) if s_hit.any() else None
            jt = int(np.argmax(t_hit)) if t_hit.any() else None
            if js is not None and (jt is None or js <= jt):
                px = min(op[js], stop) if pos > 0 else max(op[js], stop)
                px *= (1 - A_SLIP) if pos > 0 else (1 + A_SLIP)
                return b0 + js, px
            if jt is not None:
                return b0 + jt, (max(op[jt], tgt) if pos > 0 else min(op[jt], tgt))
            return None

        for k in checks:
            if pos != 0:
                hit = scan(last, k)
                if hit is not None:
                    r = pos * (hit[1] / entry - 1) - A_COST
                    ret += r
                    trades.append(r - A_COST)
                    pos = 0
            c = C[k]
            ub, lb = top[i] * (1 + sigma[i, k]), bot[i] * (1 - sigma[i, k])
            want = pos
            if pos > 0 and c < max(ub, tw[i, k]):
                want = 0
            elif pos < 0 and c > min(lb, tw[i, k]):
                want = 0
            if want == 0:
                want = 1 if c > ub else (-1 if c < lb else 0)
            if want != pos:
                px = O[k + 1]
                if pos != 0:
                    r = pos * (px / entry - 1) - A_COST
                    ret += r
                    trades.append(r - A_COST)
                if want != 0:
                    entry = px
                    ret -= A_COST
                    dist = stop_k * sigma[i, k] if stop_k else np.nan
                    stop = px * (1 - want * dist) if stop_k else np.nan
                    tgt = px * (1 + want * target_m * dist) if (stop_k and target_m) else np.nan
                pos = want
            if resting and pos != 0:                       # the rule's own exit level, resting until the next check
                stop = max(ub, tw[i, k]) if pos > 0 else min(lb, tw[i, k])
                tgt = np.nan
            last = k + 1
        if pos != 0:
            hit = scan(last, n - 1)
            px = hit[1] if hit is not None else C[-1]
            r = pos * (px / entry - 1) - A_COST
            ret += r
            trades.append(r - A_COST)
        daily[i] = ret
    return pd.Series(daily, index=d.dates), np.array(trades)


# =============================================================================== B: daily engine
def b_inputs():
    x = CT.instrument(CT.prices("BTC-USD", None), "BTC-USD")
    a, b, r_cc, pos, signs = CT.versions(x)
    atr = pd.Series(CT.research().atr(x["H"], x["L"], x["C"], 14), index=x["dates"])
    df = pd.DataFrame({"O": x["O"], "H": x["H"], "L": x["L"], "C": x["C"], "share": pos.to_numpy(), "atr": atr.to_numpy()},
                      index=x["dates"])
    return df, b


def b_run(df, stop_k=None, target_m=None):
    """Version B with an optional ATR trailing stop and profit target. Same timing and costs as the tracker."""
    O, H, L, C, share, atr = (df[c].to_numpy() for c in ("O", "H", "L", "C", "share", "atr"))
    T = len(C)
    rets, trades = np.zeros(T), []
    held_prev, desired = 0.0, 0.0      # position during the previous day (after any exit); decided at the last close
    entry = hc = dist = np.nan
    blocked = None                     # share of rules long when a stop/target exit happened
    for t in range(1, T):
        held = desired
        cost_in = B_COST * abs(held - held_prev)
        if held > 0 and held_prev == 0:                 # a new position, taken at the previous close
            entry = hc = C[t - 1]
            dist = stop_k * atr[t - 1] if stop_k else np.nan
        px = None
        if held > 0 and stop_k:
            lvl = hc - stop_k * atr[t - 1]
            tgt = entry + target_m * dist if target_m else np.inf
            if O[t] <= lvl:
                px = O[t]
            elif L[t] <= lvl:
                px = lvl
            elif O[t] >= tgt:
                px = O[t]
            elif H[t] >= tgt:
                px = tgt
        if px is not None:                              # stop or target hit during day t
            rets[t] = held * (px / C[t - 1] - 1) - cost_in - B_COST * held
            trades.append(px / entry - 1)
            blocked, held_after = share[t - 1], 0.0
        else:
            rets[t] = held * (C[t] / C[t - 1] - 1) - cost_in
            held_after = held
            if held > 0:
                hc = max(hc, C[t])
        s = share[t]                                    # decision at the close of day t
        if blocked is not None:
            if s == 0 or s > blocked:
                blocked = None
            else:
                s = 0.0
        if held_after > 0 and s == 0:                   # the rules' own exit, at the close of day t
            trades.append(C[t] / entry - 1)
        desired, held_prev = s, held_after
    return pd.Series(rets, index=df.index), np.array(trades)


# =============================================================================== statistics and verdict
def window(s, w, split):
    lo, hi = split[w]
    return s[(s.index >= lo) & (s.index <= hi)]


def stats(r, ppy):
    r = r.fillna(0.0)
    sd = r.std()
    w = (1 + r).cumprod()
    return {"sharpe": float(r.mean() / sd * np.sqrt(ppy)) if sd > 0 else 0.0, "ann_return": float(r.mean() * ppy),
            "max_drawdown": float((w / w.cummax() - 1).min()), "worst_day": float(r.min())}


def tstats(t):
    t = t[np.isfinite(t)]
    w, l = t[t > 0], t[t < 0]
    return {"trades": int(len(t)), "win_rate": float(len(w) / len(t)) if len(t) else None,
            "profit_factor": float(w.sum() / -l.sum()) if len(l) else None, "worst_trade": float(t.min()) if len(t) else None}


def paired_p(a, b, ppy, draws=3000, seed=24):
    """p(Sharpe(a) - Sharpe(b) <= 0) under a paired stationary bootstrap (block 10)."""
    a, b = a.to_numpy(), b.to_numpy()
    rng = np.random.default_rng(seed)
    sr = lambda x: x.mean() / x.std() * np.sqrt(ppy) if x.std() > 0 else 0.0
    d = [sr(a[ix]) - sr(b[ix]) for ix in (stationary_bootstrap_idx(len(a), 10, rng) for _ in range(draws))]
    return float(np.mean(np.array(d) <= 0))


def evaluate(name, base, variants, split, ppy):
    res = {"base": {w: stats(window(base[0], w, split), ppy) for w in split}}
    res["base"]["full_trades"] = tstats(base[1])
    for key, (s, t) in variants.items():
        res[key] = {w: stats(window(s, w, split), ppy) for w in split}
        res[key]["full_trades"] = tstats(t)
    chosen = max(variants, key=lambda k: res[k]["train"]["sharpe"])
    v, b = res[chosen], res["base"]
    p = paired_p(window(variants[chosen][0], "oos", split), window(base[0], "oos", split), ppy)
    core = v["validation"]["sharpe"] >= b["validation"]["sharpe"] and v["oos"]["sharpe"] > b["oos"]["sharpe"]
    verdict = "PASS" if core and p < 0.05 else ("PROMISING" if core else "REJECT")
    return {"name": name, "results": res, "chosen": chosen, "p_oos_change_le_0": p, "verdict": verdict}


def show(ev):
    print(f"\n=== {ev['name']}  (net Sharpe: training / validation / out-of-sample; worst trade; win rate; PF)")
    for key, r in ev["results"].items():
        ft = r["full_trades"]
        mark = "  <- chosen on training" if key == ev["chosen"] else ""
        print(f"  {key:22s} {r['train']['sharpe']:+5.2f} / {r['validation']['sharpe']:+5.2f} / {r['oos']['sharpe']:+5.2f} | "
              f"worst trade {ft['worst_trade']:+.1%} | win {ft['win_rate']:.0%} | PF {ft['profit_factor']:.2f} | "
              f"OOS max DD {r['oos']['max_drawdown']:.1%}{mark}")
    print(f"  VERDICT: {ev['verdict']} (chosen {ev['chosen']}; out-of-sample p(change <= 0) = {ev['p_oos_change_le_0']:.3f})")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    # ---- A
    d, _ = I.quality_filter(I.load_histdata("NSXUSD"))
    inp = a_inputs(d)
    base_a = a_run(d, inp)
    ref, _ = I.noise_momentum(d, cost=A_COST)
    dev_a = float(np.abs(base_a[0].to_numpy() - ref.to_numpy()).max())
    assert dev_a < 1e-12, f"A base does not reproduce noise_momentum ({dev_a})"
    # ---- B
    df, b_ref = b_inputs()
    base_b = b_run(df)
    dev_b = float(np.abs(base_b[0].to_numpy()[1:] - b_ref.to_numpy()[1:]).max())
    assert dev_b < 1e-12, f"B base does not reproduce the tracker's version B ({dev_b})"
    print(f"engine checks passed: A {dev_a:.1e}, B {dev_b:.1e}")

    va = {}
    for k in (0.5, 1.0, 2.0):
        for m in (None, 1, 2, 3):
            va[f"S{k:g}" + (f"+T{m}R" if m else "")] = a_run(d, inp, stop_k=k, target_m=m)
    va["RESTING exit stop"] = a_run(d, inp, resting=True)
    ev_a = evaluate("A. US Tech 100 intraday momentum (1 bp per side)", base_a, va, A_SPLIT, 252)
    show(ev_a)

    vb = {}
    sel = df.index >= "2015-05-01"
    for k in (2, 3, 4):
        for m in (None, 2, 4):
            s, t = b_run(df, stop_k=k, target_m=m)
            vb[f"ATR{k}" + (f"+T{m}R" if m else "")] = (s[sel], t)
    ev_b = evaluate("B. Bitcoin long-only trend (10 bp per side)", (base_b[0][sel], base_b[1]), vb, B_SPLIT, 365)
    show(ev_b)

    json.dump({"A": ev_a, "B": ev_b}, open(OUT / "it24_results.json", "w"), indent=2, default=float)
    for ev, fam, data in ((ev_a, "stops-intraday", "HistData NSXUSD 1-minute; train 2010-18, valid 2019-22, OOS 2023-26"),
                          (ev_b, "stops-crypto", "Yahoo BTC-USD daily; train 2015-20, valid 2021-22, OOS 2023-26")):
        for key, r in ev["results"].items():
            if key == "base":
                continue
            decision = ("candidate" if ev["verdict"] != "REJECT" else "rejected") if key == ev["chosen"] else "rejected"
            REG.log_experiment("it24-stops", fam, f"{ev['name'][:40]} + {key}", {"variant": key}, data,
                               {"is_sharpe": r["train"]["sharpe"], "validation_sharpe": r["validation"]["sharpe"],
                                "oos_sharpe": r["oos"]["sharpe"] if key == ev["chosen"] else float("nan")}, decision)


if __name__ == "__main__":
    main()
