"""Paper test: 60% volatility-managed index basket + 40% bitcoin trend, both at 1:1 (2026-12-07, user request).
Paper only: nothing here trades, and it doesn't touch the live configuration.

WHERE IT COMES FROM: quant-trend-research iteration 29 (MULTI_MARKET_REPORT.md) tested 12 strategy families on 36
Capital.com markets at 1:1, because Capital.com charges no overnight fee on unleveraged positions. This mix was the
strongest combination: Sharpe 1.34, +16.5% a year, worst drop -21% (2010-07..2026-11); 2023-26 +16.5%, worst -11%.
It was chosen AFTER seeing those results, so this forward paper test is the real check.

THE RULES (frozen on 2026-12-07; a fingerprint of this file's rule functions is saved on the first run and every
run says if they changed):
  - Index sleeve, 60%: the 8 index CFDs US500, US100, US2000, US30, J225, DE40, UK100, EU50, each held long at
    min(1, 15% / its 20-day realized volatility, annualized with 260 days) / 8, decided at each index's own close
    and held over its next session. Costs: Capital.com's spread a side (half the published spread at the
    2026-12-07 price + 1 bp slippage) on every change.
  - Bitcoin sleeve, 40%: BestBot's bitcoin trend (version B, share of 9 rules long) at 1:1, with Capital.com's
    costs (bestbot_core/btc_leverage.btc_sleeve).
  - The two sleeves are reset to 60/40 on the first day of each month (bestbot_core/portfolio.combine). Moving money
    into or out of bitcoin pays its trading cost; the index side's cost of moving money (about 1.5 bp) is ignored.
DATA: Yahoo daily closes in each index's own currency (^GSPC, ^NDX, ^RUT, ^DJI, ^N225, ^GDAXI, ^FTSE, ^STOXX50E),
  cached in data/raw/forward/. These are price indices except the DAX, so the paper result misses dividends a long
  CFD would receive (about 1-3% a year on the index sleeve): it's conservative. P&L in other currencies isn't
  converted (a CFD's P&L is, at 0.7% when your account currency differs).
REVIEWS: 2027-06-07 and 2027-12-07. Pre-registered: the mix stays a candidate if its paper return since 2026-12-07
  is positive and its worst drop is no deeper than -25%. It never goes live without your decision.
TO TRADE IT FOR REAL (not now): with 60% in the index sleeve, an account needs about $2,000+ before all 8 index CFDs
  reach Capital.com's minimum sizes (the positions below are sized for $2,500). Capital.com's leverage for indices
  must also be 1:1 for the no-fee rule, which would hold BestBot's US Tech 100 trades in that account to 1:1 too.

  BestBot mix            # paper since 2026-12-07 (updates the data first)
  BestBot mix --offline  # with the data already saved
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "state" / "mix_paper" / "config.json"
OUT = ROOT / "logs" / "paper" / "mix.json"
FORWARD = ROOT / "data" / "raw" / "forward"
START = pd.Timestamp("2026-12-07")
REVIEWS = (pd.Timestamp("2027-06-07"), pd.Timestamp("2027-12-07"))
W_BTC = 0.40
TARGET_VOL, VOL_DAYS = 0.15, 20
REFERENCE_ACCOUNT = 2500.0                      # sizing hints only: the 8 index CFDs need about $2,000+ in a 60% sleeve
# CFD: (Yahoo ticker, Capital.com minimum size, cost a side as a fraction, currency) - Capital.com en-int pages 2026-12-07
INDICES = {"US500": ("^GSPC", 0.01, 1.41e-4, "USD"), "US100": ("^NDX", 0.001, 1.33e-4, "USD"),
           "US2000": ("^RUT", 0.01, 1.91e-4, "USD"), "US30": ("^DJI", 0.001, 1.20e-4, "USD"),
           "J225": ("^N225", 0.1, 1.83e-4, "JPY"), "DE40": ("^GDAXI", 0.001, 1.35e-4, "EUR"),
           "UK100": ("^FTSE", 0.01, 1.47e-4, "GBP"), "EU50": ("^STOXX50E", 0.01, 2.23e-4, "EUR")}
FX_USD = {"USD": 1.0, "EUR": 1.0933, "GBP": 1.3096, "JPY": 1 / 159.561}      # 2026-11-30, for sizing hints only


# =============================================================================== the frozen rules
def index_weight(close: pd.Series) -> pd.Series:
    """Target notional of one index, as a share of the index sleeve: min(1, 15% / 20-day vol) / 8."""
    vol = close.pct_change().rolling(VOL_DAYS, min_periods=VOL_DAYS).std() * math.sqrt(260)
    return (np.minimum(1.0, TARGET_VOL / vol) / len(INDICES)).fillna(0.0)


def index_sleeve(closes: dict[str, pd.Series]) -> tuple[pd.Series, pd.DataFrame]:
    """Daily return of the index sleeve on the union calendar, and the weights held each day."""
    cal = pd.DatetimeIndex(sorted(set().union(*[c.index for c in closes.values()])))
    rets, held = {}, {}
    for name, c in closes.items():
        w = index_weight(c)
        h = w.shift(1).fillna(0.0)
        r = c.pct_change().fillna(0.0)
        cost = INDICES[name][2] * (w - w.shift(1).fillna(0.0)).abs()
        rets[name] = (h * r - cost.shift(1).fillna(0.0)).reindex(cal).fillna(0.0)
        held[name] = h.reindex(cal).ffill().fillna(0.0)
    return pd.DataFrame(rets).sum(axis=1), pd.DataFrame(held)


def combine(r_btc: pd.Series, held_btc: pd.Series, r_idx: pd.Series) -> pd.Series:
    from bestbot_core import btc_leverage as BL
    from bestbot_core import portfolio as PF
    return PF.combine(r_btc, r_idx, W_BTC, held_btc, 1.0, cost=BL.BTC_COST)


RULES = (index_weight, index_sleeve, combine)


# =============================================================================== data, fingerprint
def fetch(ticker: str, refresh: bool) -> pd.Series:
    from qtr.data import download_yahoo
    path = FORWARD / f"yahoo_{ticker.replace('^', 'IDX_')}.csv"
    try:
        df = download_yahoo(ticker, start="2025-06-01", refresh=refresh, cache_dir=FORWARD)
    except Exception:                                   # offline: the last download
        if not path.exists():
            raise
        df = pd.read_csv(path, index_col=0, parse_dates=True)
    col = "raw_close" if "raw_close" in df else "close"
    s = df[col].astype(float)
    return s[s > 0].dropna()


def fingerprint() -> str:
    from bot import crypto_trend_paper as CT
    import sys
    return CT.fingerprint(list(RULES), sys.modules[__name__])


def config() -> dict:
    fp = fingerprint()
    if STATE.exists():
        cfg = json.loads(STATE.read_text())
    else:
        cfg = {"frozen": str(START.date()), "rules_sha256": fp, "w_btc": W_BTC, "target_vol": TARGET_VOL,
               "reviews": [str(r.date()) for r in REVIEWS], "created_utc": datetime.now(timezone.utc).isoformat()}
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(cfg, indent=1))
    cfg["rules_unchanged"] = cfg["rules_sha256"] == fp
    return cfg


def worst_drop(eq: pd.Series) -> float:
    if len(eq) == 0:
        return 0.0
    e = np.r_[1.0, eq.to_numpy(float)]
    return float((e / np.maximum.accumulate(e) - 1.0).min())


# =============================================================================== the paper result
def compute(refresh: bool = True, now: pd.Timestamp | None = None, start: pd.Timestamp = START) -> dict:
    from bestbot_core import btc_leverage as BL
    from bestbot_core import engines as EN
    from bot import crypto_trend_paper as CT
    today = (now if now is not None else pd.Timestamp(datetime.now(timezone.utc).date())).normalize()
    closes, notes = {}, {}
    for name, (tk, *_rest) in INDICES.items():
        try:
            s = fetch(tk, refresh)
            closes[name] = s[s.index < today]
        except Exception as e:
            notes[name] = f"no data ({type(e).__name__})"
    r_idx, held_idx = index_sleeve(closes)
    fwd, btc_note = CT.fetch_forward("BTC-USD", refresh)
    df, _ = EN.btc_inputs(fwd)
    sl = BL.btc_sleeve(df, 1.0)
    win = lambda x: x[(x.index >= start) & (x.index < today)]
    r_btc, h_btc = win(sl["ret"]), win(sl["held"])
    r_i = win(r_idx)
    mix = combine(r_btc, h_btc, r_i)
    mix = mix[mix.index >= start]
    eq = (1 + mix).cumprod()
    last = float(eq.iloc[-1]) if len(eq) else 1.0
    sleeve = lambda r: {"return": float((1 + r).prod() - 1) if len(r) else 0.0,
                        "worst_drop": worst_drop((1 + r).cumprod())}
    weights_now = held_idx.iloc[-1] if len(held_idx) else pd.Series(dtype=float)
    pos = {}
    for name, (tk, mn, cost, ccy) in INDICES.items():
        if name not in closes or not len(closes[name]):
            continue
        w = float(index_weight(closes[name]).iloc[-1])            # decided at the last close, held next session
        price = float(closes[name].iloc[-1])
        usd = REFERENCE_ACCOUNT * (1 - W_BTC) * w
        step_usd = mn * price * FX_USD[ccy]
        n = math.floor(usd / step_usd + 1e-9) if step_usd > 0 else 0
        pos[name] = {"weight_of_sleeve": w, "usd_target": usd, "units": round(n * mn, 6), "usd_held": n * step_usd,
                     "price": price, "currency": ccy}
    share = float(df["share"].iloc[-1])
    out = {"run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "start": str(start.date()),
           "config": config(), "days": int(len(mix)), "return": last - 1.0, "worst_drop": worst_drop(eq),
           "value_reference": REFERENCE_ACCOUNT * last, "reference_account": REFERENCE_ACCOUNT,
           "index_sleeve": sleeve(r_i), "bitcoin_sleeve": sleeve(r_btc),
           "data_through": {n: str(c.index[-1].date()) for n, c in closes.items()} | {"BTC": str(df.index[-1].date())},
           "data_notes": notes | {"BTC": btc_note},
           "positions_now": {"indices": pos, "bitcoin_share": share, "bitcoin_price": float(df["C"].iloc[-1]),
                             "bitcoin_usd": REFERENCE_ACCOUNT * W_BTC * share},
           "review": verdict(last - 1.0, worst_drop(eq), len(mix), today)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, default=float))
    return out


def verdict(ret: float, dd: float, days: int, today: pd.Timestamp) -> dict:
    keep = (ret > 0 and dd >= -0.25) if days else None      # no judgement before the first paper day
    if days == 0:
        status = "no paper days yet"
    elif today < REVIEWS[0]:
        status = f"provisional until the first review on {REVIEWS[0].date()}"
    elif today < REVIEWS[1]:
        status = f"first review passed; final review on {REVIEWS[1].date()}"
    else:
        status = f"final review date ({REVIEWS[1].date()}) reached"
    return {"stays_candidate": keep, "status": status, "rule": "paper return > 0 and worst drop no deeper than -25%"}


def show(out: dict) -> None:
    c = out["config"]
    print(f"Paper test since {out['start']}: 60% volatility-managed index basket + 40% bitcoin trend, both at 1:1 "
          "(paper only; nothing is traded).")
    if not c.get("rules_unchanged", True):
        print("  WARNING: the rule code changed since it was frozen; the paper result is no longer the frozen test.")
    print(f"  {out['days']} days | return {out['return']:+.2%} | ${out['reference_account']:,.0f} would be "
          f"${out['value_reference']:,.2f} | worst drop {out['worst_drop']:+.1%}")
    print(f"  index sleeve {out['index_sleeve']['return']:+.2%} (worst {out['index_sleeve']['worst_drop']:+.1%}); "
          f"bitcoin sleeve {out['bitcoin_sleeve']['return']:+.2%} (worst {out['bitcoin_sleeve']['worst_drop']:+.1%})")
    p = out["positions_now"]
    print(f"\nPositions for the next session, at a ${out['reference_account']:,.0f} reference account "
          "(Capital.com units, rounded down):")
    for name, v in p["indices"].items():
        held = f"{v['units']:g} units (${v['usd_held']:,.0f})" if v["units"] else "below the minimum size"
        print(f"  {name:6s} {v['weight_of_sleeve'] * 8:4.0%} of its slot -> ${v['usd_target']:,.0f} wanted, {held}")
    print(f"  bitcoin share {p['bitcoin_share']:.0%} -> ${p['bitcoin_usd']:,.0f} at ${p['bitcoin_price']:,.0f}")
    r = out["review"]
    now = (r["status"] if r["stays_candidate"] is None else
           f"{'stays a candidate' if r['stays_candidate'] else 'would not stay'} ({r['status']})")
    print(f"\nReview rule (frozen 2026-12-07): {r['rule']}. Now: {now}.")
    print("Data: " + ", ".join(f"{k} {v}" for k, v in out["data_through"].items()) + ".")
    if any(v for v in out["data_notes"].values() if v and "updated" not in v and "cached" not in v):
        print("Data notes: " + "; ".join(f"{k}: {v}" for k, v in out["data_notes"].items() if v))
    print("Index returns exclude dividends (conservative). These are paper results. This is research, not investment "
          "advice.")


def main(argv=None) -> None:
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    show(compute(refresh="--offline" not in argv))


if __name__ == "__main__":
    main()
