"""Bitcoin at 1:1 vs 2:1, side by side on paper (2026-12-07, user request). Paper only: nothing here trades, and this
command never changes the live configuration. Since 2026-12-07, your decision, live runs balanced with bitcoin at
1:1 ("btc_leverage": 1 in config/bot.json); the 2:1 copy continues here on paper.

WHY. The CFD research campaign (quant-trend-research iteration 28, CFD_RESEARCH_REPORT.md) priced bitcoin with
Capital.com's published overnight fee instead of the backtest's (13-week T-bill + 4%) / 360:
  - leveraged crypto pays 0.06164% of the position's value a night, about 22.5% a year;
  - 1:1 positions pay no overnight fee.
Under that fee, 2023-26: 1:1 made +19.9% a year with a worst drop of -21%; 2:1 made +18.2% with -46%. The reviews
below say whether 1:1 stays.

THE TWO PAPER ACCOUNTS: copies of the balanced profile that differ only in bitcoin's leverage.
  - 2:1 (the balanced profile as the backtest chose it): 60% bitcoin trend at 2:1 + 40% US Tech 100 brackets at 5:1.
  - 1:1 (config/experimental/btc_trend_1x.json, live since 2026-12-07): the same with bitcoin at 1:1.
They use the same signals, fills and saved data as `BestBot paper` (bestbot_core/engines.py, portfolio.py). The costs
are Capital.com's (international pages, read 2026-12-07; quant-trend-research/qtr/cfd.py):
  - bitcoin trading: 7.21 bp a side (half the $50 spread at $48,000, plus 2 bp slippage) on every change of position;
  - bitcoin overnight: 0.06164% of the position's value every night, weekends included, except at 1:1;
  - US Tech 100: the engine's 1 bp a side plus 1 bp on stop fills (Capital.com model: 0.99 bp). It is the same in
    both accounts.
`BestBot paper` keeps the backtest's fee, so its frozen results stay comparable with the backtest.

WHAT IT RECORDS (logs/paper/btc_leverage.json, rewritten each run):
  - net return after all costs, the value at your account size, the worst drop from the start;
  - overnight fees and bitcoin trading costs, in dollars at your account size;
  - exposure: the bitcoin position's value as a share of the account (average while held, highest), and days held;
  - margin: bitcoin's margin as a share of the account. Capital.com takes the full value at 1:1 and half at 2:1, so
    the same 60% weight ties up the same margin, and 2:1 doubles the exposure. While a US Tech 100 trade is open it
    adds 5% of that position (the EU retail maximum, 20:1; a lower leverage setting takes more);
  - margin close-outs (a 50% margin level on the bitcoin sleeve);
  - bitcoin trades (from the first day with a position until it is back to 0): each one's result at 1:1 and 2:1, and
    its giveback from its best point to the exit, which is where trend reversals show;
  - position sizes now at your account size, in Capital.com's 0.0001 BTC steps (rounded down, never up);
  - your account's actual overnight charges on bitcoin, from the last `BestBot performance` run. That command reads
    Capital.com's history with your own connection; this one never connects.

THE DECISION RULE (frozen in config/experimental/btc_trend_1x.json on 2026-12-07; reviews 2027-06-07 and
2027-12-07): 1:1 is preferred unless 2:1's extra return since 2026-12-07 is larger than its extra worst drop (both in
percentage points). Before the first review the verdict is provisional.

The live leverage is your decision ("btc_leverage" in config/bot.json), and nothing here changes it. On Capital.com,
the leverage setting for cryptocurrencies must also be 1:1 for positions to be exempt from the overnight fee. You
change it yourself: the bot never changes account settings, and 'BestBot capital' warns when it isn't 1:1.

  BestBot leverage            # paper since 2026-12-07 (updates the data first)
  BestBot leverage --offline  # with the data already saved
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from bestbot_core import engines as EN

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "logs" / "paper" / "btc_leverage.json"
PERF_LOG = ROOT / "logs" / "capital" / "performance.json"
START = pd.Timestamp("2026-12-07")
REVIEWS = (pd.Timestamp("2027-06-07"), pd.Timestamp("2027-12-07"))
PROFILE = "balanced"
LEVERAGES = (2.0, 1.0)                          # the balanced profile as it runs, then the candidate
BTC_SPREAD_USD, BTC_REF_PRICE, BTC_SLIP_BP = 50.0, 48000.0, 2.0
BTC_COST = BTC_SPREAD_USD / BTC_REF_PRICE / 2 + BTC_SLIP_BP / 1e4       # 7.21 bp a side
BTC_FEE_NIGHT = 0.0006164                       # long, a night, on leveraged crypto; 1:1 is exempt
US_MARGIN_RATE = 0.05                           # US Tech 100 margin at the EU retail maximum of 20:1
REFERENCE_FROM = ("2023-01-01", "2015-06-01")   # backtest windows, both ending the day before START


def label(lev: float, live_lev: float | None = None) -> str:
    return f"{lev:g}:1 (live)" if live_lev is not None and lev == live_lev else f"{lev:g}:1 (paper only)"


# =============================================================================== the bitcoin sleeve
def btc_sleeve(df: pd.DataFrame, lev: float) -> pd.DataFrame:
    """The bitcoin sleeve at a leverage with Capital.com's costs (engines.btc_daily with a flat crypto fee). Per day:
    the return; the share held (decided at the previous close); the overnight fee and the trading cost, both as
    fractions of the sleeve; whether a margin close-out happened."""
    d = df.copy()
    d["rf"] = 0.0                                   # the crypto fee is a flat rate, not the T-bill + 4%
    net, held = EN.btc_daily(d, lev, cost=BTC_COST, fee_spread=BTC_FEE_NIGHT * 360.0, with_held=True)
    gross = EN.btc_daily(d, lev, cost=0.0, fee_spread=0.0)
    h = held.to_numpy()
    nights = np.r_[1.0, np.diff(d.index.values).astype("timedelta64[D]").astype(float)]
    fee = np.where((h > 0) & (lev > 1), lev * h * BTC_FEE_NIGHT * nights, 0.0)
    out = pd.DataFrame({"ret": net.to_numpy(), "held": h, "fee": fee}, index=d.index)
    out["trading"] = (gross - net).to_numpy() - fee
    out["closeout"] = False
    if lev > 1:                                     # engines.btc_daily's close-out test, day by day
        C, O, Lo = d["C"].to_numpy(float), d["O"].to_numpy(float), d["L"].to_numpy(float)
        with np.errstate(divide="ignore", invalid="ignore"):
            lvl = np.r_[np.nan, C[:-1]] * (1 - (1 - 0.5 * h) / (lev * h))
        out["closeout"] = (h > 0) & ((O <= lvl) | (Lo <= lvl))
    return out


# =============================================================================== the account
def account(sleeve: pd.DataFrame, r_us: pd.Series, us_traded: pd.Series, w: float, lev: float,
            lev_us: float) -> pd.DataFrame:
    """portfolio.combine's account (two sub-accounts reset to the weights on each month's first day; moving money into
    or out of the bitcoin position costs its trading cost). Each day also keeps the sleeves at its start, so fees,
    exposure and margin can be stated in dollars and as shares of the account. Amounts are multiples of the start."""
    idx = sleeve.index.union(r_us.index)
    col = lambda name: sleeve[name].reindex(idx).fillna(0.0).to_numpy(float)
    rb, h, fee, trd = col("ret"), col("held"), col("fee"), col("trading")
    ru = r_us.reindex(idx).fillna(0.0).to_numpy(float)
    traded = us_traded.reindex(idx, fill_value=False).to_numpy(bool)
    month = idx.to_period("M")
    first = np.r_[True, np.asarray(month[1:] != month[:-1])]
    eb, eu, prev = float(w), 1.0 - float(w), 1.0
    rows = []
    for t in range(len(idx)):
        rebalance = 0.0
        if first[t] and t > 0 and prev > 0:
            moved = abs(w * prev - eb)
            rebalance = BTC_COST * lev * h[t] * moved
            tot = prev - rebalance
            eb, eu = w * tot, (1.0 - w) * tot
        b0, u0 = eb, eu
        eb *= 1.0 + rb[t]
        eu *= 1.0 + ru[t]
        cur = eb + eu
        rows.append((cur / prev - 1.0 if prev > 0 else 0.0, cur, h[t], b0 + u0, fee[t] * b0, trd[t] * b0 + rebalance,
                     lev * h[t] * b0, h[t] * b0, u0 * lev_us * US_MARGIN_RATE if traded[t] else 0.0))
        prev = cur
    return pd.DataFrame(rows, index=idx, columns=["ret", "equity", "held", "start_value", "fee", "trading",
                                                  "btc_value", "btc_margin", "us_margin"])


def worst_drop(equity: pd.Series) -> float:
    """Largest fall from a peak, counting the starting value (1.0) as the first peak."""
    if len(equity) == 0:
        return 0.0
    eq = np.r_[1.0, equity.to_numpy(float)]
    return float((eq / np.maximum.accumulate(eq) - 1.0).min())


def summary(acc: pd.DataFrame, account_usd: float, lev: float, closeouts: int) -> dict:
    held = acc["held"] > 0
    base = acc["start_value"].where(acc["start_value"] > 0)
    expo, margin = acc["btc_value"] / base, acc["btc_margin"] / base
    peak = (acc["btc_margin"] + acc["us_margin"]) / base
    last = float(acc["equity"].iloc[-1]) if len(acc) else 1.0
    return {"leverage": lev, "days": int(len(acc)), "return": last - 1.0, "value_usd": account_usd * last,
            "worst_drop": worst_drop(acc["equity"]), "overnight_fees_usd": account_usd * float(acc["fee"].sum()),
            "btc_trading_costs_usd": account_usd * float(acc["trading"].sum()), "btc_days": int(held.sum()),
            "exposure_avg_held": float(expo[held].mean()) if held.any() else 0.0,
            "exposure_max": float(expo.max()) if len(acc) else 0.0,
            "margin_avg_held": float(margin[held].mean()) if held.any() else 0.0,
            "margin_max": float(margin.max()) if len(acc) else 0.0,
            "margin_max_with_us": float(peak.max()) if len(acc) else 0.0, "closeouts": int(closeouts)}


# =============================================================================== bitcoin trades
def episodes(sleeves: dict[float, pd.DataFrame]) -> tuple[list[dict], dict | None]:
    """Bitcoin trades, from the first day with a position until the day it is back to 0 (whose exit cost counts), at
    each leverage: the result and the giveback from the trade's best point to its exit. (closed, open or None)."""
    levs = list(sleeves)
    base = sleeves[levs[0]]
    out, cur = [], None
    for t in range(len(base)):
        h = float(base["held"].iloc[t])
        if cur is None and h > 0:
            cur = {"start": base.index[t], "g": {L: 1.0 for L in levs}, "peak": {L: 1.0 for L in levs}}
        if cur is None:
            continue
        for L in levs:
            cur["g"][L] *= 1.0 + float(sleeves[L]["ret"].iloc[t])
            cur["peak"][L] = max(cur["peak"][L], cur["g"][L])
        if h == 0:
            out.append(_episode(cur, base.index[t], levs))
            cur = None
    return out, (_episode(cur, None, levs) if cur else None)


def _episode(cur: dict, end, levs) -> dict:
    return {"start": str(cur["start"].date()), "end": str(end.date()) if end is not None else None,
            "days": int(((end if end is not None else cur["start"]) - cur["start"]).days),
            "result": {f"{L:g}": cur["g"][L] - 1.0 for L in levs},
            "giveback": {f"{L:g}": 1.0 - cur["g"][L] / cur["peak"][L] for L in levs}}


# =============================================================================== sizes, verdict, actual charges
def sizes(account_usd: float, w: float, share: float, price: float, lev: float) -> dict:
    """Bitcoin position at the planning size, in Capital.com's 0.0001 BTC steps, rounded down (never up)."""
    from bestbot_core.live import LOT_BTC
    target = account_usd * w * lev * share
    n = math.floor(target / (LOT_BTC * price) + 1e-9) if price > 0 else 0
    value = n * LOT_BTC * price
    return {"leverage": lev, "target_usd": target, "btc": round(n * LOT_BTC, 4), "value_usd": value,
            "margin_usd": value / lev, "fee_per_night_usd": value * BTC_FEE_NIGHT if lev > 1 else 0.0}


def verdict(a: dict, b: dict, today: pd.Timestamp) -> dict:
    """The frozen rule: 1:1 (b) is preferred unless 2:1's (a) extra return exceeds its extra worst drop."""
    extra_return = a["return"] - b["return"]
    extra_drop = abs(a["worst_drop"]) - abs(b["worst_drop"])
    if a["days"] == 0:
        status = "no paper days yet"
    elif today < REVIEWS[0]:
        status = f"provisional until the first review on {REVIEWS[0].date()}"
    elif today < REVIEWS[1]:
        status = f"first review date passed; final review on {REVIEWS[1].date()}"
    else:
        status = f"final review date ({REVIEWS[1].date()}) reached"
    return {"extra_return": extra_return, "extra_drop": extra_drop,
            "preferred": f"{b['leverage']:g}:1" if extra_return <= extra_drop + 1e-12 else f"{a['leverage']:g}:1",
            "status": status}


def actual_overnight(path: Path = PERF_LOG) -> dict:
    """Your account's overnight charges on bitcoin, as the last `BestBot performance` run read them."""
    try:
        res = json.loads(path.read_text())
    except (OSError, ValueError):
        return {"note": "not read yet: run 'BestBot performance' (it reads Capital.com's history with your own "
                        "connection)"}
    btc = (res.get("real") or {}).get("BTCUSD")
    if not btc:
        return {"note": f"not available from the last 'BestBot performance' run ({res.get('run_utc', '?')[:16]} UTC): "
                        f"{res.get('real_note') or 'no bitcoin transactions'}"}
    if "overnight" not in btc:
        return {"note": "the last 'BestBot performance' run predates this count: run it again"}
    return {"amount": btc["overnight"], "charges": btc.get("overnight_charges", 0), "currency": btc.get("currency", ""),
            "since": res.get("since"), "read_utc": res.get("run_utc")}


def reference(df: pd.DataFrame) -> list[dict]:
    """The bitcoin sleeve alone over past data with the same costs (a backtest: these years were seen before)."""
    from bestbot_core import portfolio as PF
    out = []
    sl = {L: btc_sleeve(df, L)["ret"] for L in LEVERAGES}
    for lo in REFERENCE_FROM:
        row = {"from": lo, "to": str((START - pd.Timedelta(days=1)).date())}
        for L, r in sl.items():
            st = PF.stats(r[(r.index >= pd.Timestamp(lo)) & (r.index < START)])
            row[f"{L:g}"] = {"cagr": st["cagr"], "worst_drop": st["max_drawdown"]}
        out.append(row)
    return out


# =============================================================================== the comparison
def compute(refresh: bool = True, now: pd.Timestamp | None = None, start: pd.Timestamp = START) -> dict:
    from bestbot_core import live
    from bot import crypto_trend_paper as CT
    from bot import variant_paper as VP
    s = live.settings(PROFILE)
    acct = s["account_usd"]
    today = (now if now is not None else pd.Timestamp(datetime.now(timezone.utc).date())).normalize()
    saved = None
    if refresh:
        try:
            saved = VP.save_minutes()
        except Exception as e:                      # offline or Yahoo down: use what is saved
            saved = {"saved": [], "note": f"not updated ({type(e).__name__}: {e})"}
    panel, _bad = VP.load_panel()
    target_r = s["us100_target_r"] if s["us100_exits"] == "bracket" else None
    stop_k = s["us_stop_sigma"] or None
    r_us, traded = pd.Series(dtype=float), pd.Series(dtype=bool)
    if panel is not None:
        inp = EN.us_inputs(panel)
        dates = pd.DatetimeIndex(panel.dates)
        band = pd.Series(~np.isnan(inp[0]).any(axis=1), index=dates)
        us_days = band[(band.index >= start) & (band.index < today) & band].index
        r_us = EN.us_daily(panel, inp, s["lev_us"], stop_k, target_r).reindex(us_days)
        margin = 0.5 / s["lev_us"] if s["lev_us"] > 1 else np.inf
        trades = (EN.us_bracket_trades(panel, inp, target_r, stop_k or 1.0, margin) if target_r
                  else EN.us_trades(panel, inp, stop_k, margin))
        traded = pd.Series([len(t) > 0 for t in trades], index=dates).reindex(us_days, fill_value=False)
    fwd, note = CT.fetch_forward("BTC-USD", refresh)
    df, _ = EN.btc_inputs(fwd)
    sleeves, window, accounts = {}, {}, {}
    for L in LEVERAGES:
        sleeves[L] = btc_sleeve(df, L)
        w = sleeves[L][(sleeves[L].index >= start) & (sleeves[L].index < today)]
        window[L] = w
        acc = account(w, r_us, traded, s["w_btc"], L, s["lev_us"])
        acc = acc[acc.index >= start]
        accounts[f"{L:g}"] = summary(acc, acct, L, int(w["closeout"].sum()))
    a, b = (accounts[f"{L:g}"] for L in LEVERAGES)
    closed, open_ = episodes(window)
    live_s = live.settings()
    out = {"run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "start": str(start.date()),
           "account_usd": acct, "live": {"profile": live_s["profile"], "lev_btc": live_s["lev_btc"]},
           "profile": {k: s[k] for k in ("w_btc", "lev_us", "us_stop_sigma", "us100_exits", "us100_target_r")},
           "costs": {"btc_cost_per_side_bp": BTC_COST * 1e4, "btc_fee_per_night_pct": BTC_FEE_NIGHT * 100,
                     "source": "Capital.com international pages, read 2026-12-07 (quant-trend-research/qtr/cfd.py)"},
           "minutes": saved, "btc_data": note, "btc_through": str(df.index[-1].date()),
           "us_saved_through": str(panel.dates[-1].date()) if panel is not None else None,
           "us_sessions": int(len(r_us)), "accounts": accounts, "verdict": verdict(a, b, today),
           "break_even_btc_gain_per_day": 2 * BTC_FEE_NIGHT, "trades": closed, "open_trade": open_,
           "sizes": {"price": float(df["C"].iloc[-1]), "share_now": float(df["share"].iloc[-1]),
                     "date": str(df.index[-1].date()),
                     "full": {f"{L:g}": sizes(acct, s["w_btc"], 1.0, float(df["C"].iloc[-1]), L) for L in LEVERAGES},
                     "now": {f"{L:g}": sizes(acct, s["w_btc"], float(df["share"].iloc[-1]), float(df["C"].iloc[-1]), L)
                             for L in LEVERAGES}},
           "actual_overnight": actual_overnight(), "reference": reference(df)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, default=float))
    return out


def show(out: dict) -> None:
    a, b = (out["accounts"][f"{L:g}"] for L in LEVERAGES)
    lv = out["live"]
    print(f"Bitcoin 1:1 vs 2:1 on paper since {out['start']} (paper only; nothing is traded). Live: "
          f"{lv['profile']} with bitcoin at {lv['lev_btc']:g}:1 (config/bot.json; this command never changes it).")
    print(f"Both accounts start with ${out['account_usd']:,.2f}: {out['profile']['w_btc']:.0%} bitcoin trend, "
          f"{1 - out['profile']['w_btc']:.0%} US Tech 100 brackets at {out['profile']['lev_us']:g}:1. Capital.com's "
          f"costs: bitcoin {out['costs']['btc_cost_per_side_bp']:.1f} bp a side; overnight fee "
          f"{out['costs']['btc_fee_per_night_pct']:.5f}% a night at 2:1, none at 1:1.")
    rows = [("days", lambda x: f"{x['days']}"),
            ("net return after all costs", lambda x: f"{x['return']:+.1%}"),
            ("value", lambda x: f"${x['value_usd']:,.2f}"),
            ("worst drop", lambda x: f"{x['worst_drop']:+.1%}"),
            ("overnight fees paid", lambda x: f"${x['overnight_fees_usd']:,.2f}"),
            ("bitcoin trading costs", lambda x: f"${x['btc_trading_costs_usd']:,.2f}"),
            ("days holding bitcoin", lambda x: f"{x['btc_days']}"),
            ("bitcoin position / account", lambda x: f"{x['exposure_avg_held']:.0%} avg, {x['exposure_max']:.0%} max"),
            ("margin used overnight", lambda x: f"{x['margin_avg_held']:.0%} avg, {x['margin_max']:.0%} max"),
            ("margin with a US Tech 100 trade", lambda x: f"{x['margin_max_with_us']:.0%} max"),
            ("margin close-outs", lambda x: f"{x['closeouts']}")]
    print(f"\n  {'':34s} {label(a['leverage'], lv['lev_btc']):>20s} {label(b['leverage'], lv['lev_btc']):>20s}")
    for name, f in rows:
        print(f"  {name:34s} {f(a):>20s} {f(b):>20s}")
    print(f"  (US Tech 100 sessions included: {out['us_sessions']}, saved through {out['us_saved_through']}; bitcoin "
          f"data through {out['btc_through']}.)")
    tr, op = out["trades"], out["open_trade"]
    if tr:
        print("\nBitcoin trades (first day held to the day back to 0), result and giveback from the trade's best point:")
        for e in tr:
            print(f"  {e['start']} to {e['end']} ({e['days']} days): 1:1 {e['result']['1']:+.1%} (gave back "
                  f"{e['giveback']['1']:.0%}), 2:1 {e['result']['2']:+.1%} (gave back {e['giveback']['2']:.0%})")
    else:
        print(f"\nBitcoin trades: none completed since {out['start']} yet.")
    if op:
        print(f"  Open since {op['start']}: 1:1 {op['result']['1']:+.1%}, 2:1 {op['result']['2']:+.1%}.")
    sz = out["sizes"]
    print(f"\nPosition sizes (${out['account_usd']:,.2f} account, bitcoin at ${sz['price']:,.0f} on the {sz['date']} "
          f"close, in 0.0001 BTC steps rounded down):")

    def size_text(z):
        if not z["btc"]:
            return f"below the 0.0001 BTC minimum (${z['target_usd']:,.2f} wanted): no position"
        fee = f"overnight fee about ${z['fee_per_night_usd']:,.4f} a night" if z["fee_per_night_usd"] else \
            "no overnight fee"
        return f"{z['btc']:.4f} BTC (${z['value_usd']:,.2f}), margin ${z['margin_usd']:,.2f}, {fee}"
    for k, z in sz["full"].items():
        print(f"  full position at {k}:1  {size_text(z)}")
    if sz["share_now"] > 0:
        for k, z in sz["now"].items():
            print(f"  now ({sz['share_now']:.0%} of full) at {k}:1  {size_text(z)}")
    else:
        print("  now: no position at either leverage (the trend rule holds no bitcoin after the last close)")
    act = out["actual_overnight"]
    if "amount" in act:
        print(f"\nYour account's overnight charges on bitcoin since {act['since']}: {act['amount']:+,.2f} "
              f"{act['currency']} ({act['charges']} charges; read {act['read_utc'][:16]} UTC by 'BestBot performance'). "
              f"The 2:1 paper account paid ${a['overnight_fees_usd']:,.2f}.")
    else:
        print(f"\nYour account's overnight charges on bitcoin: {act['note']}.")
    v = out["verdict"]
    print(f"\nDecision rule (frozen 2026-12-07): 1:1 is preferred unless 2:1's extra return is larger than its extra "
          f"worst drop.")
    if a["days"]:
        print(f"  So far: 2:1 extra return {v['extra_return'] * 100:+.1f} points, extra worst drop "
              f"{v['extra_drop'] * 100:+.1f} points -> {v['preferred']} ({v['status']}).")
    else:
        print("  So far: no paper days yet; each complete day counts from the next run.")
    be = out["break_even_btc_gain_per_day"]
    print(f"  2:1 pays the fee on twice the position, so it only out-earns 1:1 while bitcoin rises more than "
          f"{be:.3%} a day ({be * 365:.0%} a year) while held, before its deeper drops.")
    print("\nBacktest reference (past data, seen before; not paper), bitcoin sleeve alone with these costs:")
    for r in out["reference"]:
        print(f"  {r['from']} to {r['to']}: 1:1 {r['1']['cagr']:+.1%} a year, worst {r['1']['worst_drop']:.0%}; "
              f"2:1 {r['2']['cagr']:+.1%} a year, worst {r['2']['worst_drop']:.0%}")
    print("\nThe live leverage is your decision (btc_leverage in config/bot.json). For the fee exemption, Capital.com's "
          "leverage setting for cryptocurrencies must also be 1:1; you change it yourself (the bot never changes "
          "account settings), and the deal ticket shows the overnight fee before you trade.")
    print("These are paper results. This is research, not investment advice.")


def main(argv=None) -> None:
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    show(compute(refresh="--offline" not in argv))


if __name__ == "__main__":
    main()
