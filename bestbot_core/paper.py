"""BestBot paper results (2026-12-07). Paper only: nothing is traded.

Every profile in config/profiles.json is recomputed from saved data with the backtest's own engines, so paper and
backtest use the same arithmetic. Results count from 2026-12-07.
  - US Tech 100 uses the QQQ minute sessions saved in data/raw/forward/qqq_1m/. The alerts save them every day, and
    so does this command. Yahoo keeps 1-minute bars for only about 30 days.
  - Bitcoin uses Yahoo daily bars (data/raw/forward/yahoo_BTC-USD.csv).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from bestbot_core import engines as EN
from bestbot_core import portfolio as PF
from bot import crypto_trend_paper as CT
from bot import nyse

ROOT = Path(__file__).resolve().parents[1]
PROFILE_FILE = ROOT / "config" / "profiles.json"
LOG = ROOT / "logs" / "paper" / "runs.jsonl"
START = pd.Timestamp("2026-12-07")


def profiles() -> dict:
    return json.loads(PROFILE_FILE.read_text())["profiles"]


def compute(account_usd: float, refresh: bool = True, now: pd.Timestamp | None = None) -> dict:
    from bot import variant_paper as VP
    now = now if now is not None else pd.Timestamp.now(tz="America/New_York")
    saved = None
    if refresh:
        try:
            saved = VP.save_minutes()
        except Exception as e:                              # offline or Yahoo down: use what is saved
            saved = {"saved": [], "note": f"not updated ({type(e).__name__}: {e})"}
    panel, bad = VP.load_panel()
    inp = EN.us_inputs(panel) if panel is not None else None
    band = pd.Series(~np.isnan(inp[0]).any(axis=1), index=pd.DatetimeIndex(panel.dates)) if panel is not None \
        else pd.Series(dtype=bool)
    fwd, note = CT.fetch_forward("BTC-USD", refresh)
    df, _ = EN.btc_inputs(fwd)
    out = {"run_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "account_usd": account_usd,
           "minutes": saved, "btc_data": note, "btc_through": str(df.index[-1].date()),
           "us_saved_through": str(panel.dates[-1].date()) if panel is not None else None,
           "us_incomplete": bad, "profiles": {}}
    us_days = band[(band.index >= START) & band].index
    try:
        expected = [d for d in nyse.sessions(START, now.tz_localize(None).normalize() - pd.Timedelta(days=1))
                    if not nyse.is_early_close(d)] if now.tz_localize(None) > START else []
    except ValueError:                                       # the holiday table ends
        expected = []
    out["us_missing"] = [str(d.date()) for d in expected if d not in us_days]
    bot_cfg = json.loads((ROOT / "config" / "bot.json").read_text())
    target_r = float(bot_cfg.get("us100_target_r", 3.0)) if bot_cfg.get("us100_exits") == "bracket" else None
    out["us100_exits"] = "bracket" if target_r else "rule"
    for name, p in profiles().items():
        r_us = EN.us_daily(panel, inp, p["lev_us"], p["us_stop_sigma"] or None, target_r).reindex(us_days) \
            if panel is not None else pd.Series(dtype=float)
        r_b, held = EN.btc_daily(df, p["lev_btc"], with_held=True)
        r_b, held = CT.forward_window(r_b), CT.forward_window(held)
        r = PF.combine(r_b, r_us, p["w_btc"], held, p["lev_btc"])
        r = r[r.index >= START]
        eq = (1 + r).cumprod()
        out["profiles"][name] = {**p, "days": int(len(r)), "return": float(eq.iloc[-1] - 1) if len(r) else 0.0,
                                 "value_usd": account_usd * (float(eq.iloc[-1]) if len(r) else 1.0),
                                 "max_drawdown": float((eq / eq.cummax().clip(lower=1.0) - 1).clip(upper=0.0).min())
                                 if len(r) else 0.0}          # from the starting value (1.0), not the first close
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a") as f:
        f.write(json.dumps(out, default=float) + "\n")
    return out


def describe(p: dict) -> str:
    stop = ", stop" if p["us_stop_sigma"] else ""
    return f"{p['w_btc']:.0%} BTC {p['lev_btc']}:1, {1 - p['w_btc']:.0%} US100 {p['lev_us']}:1{stop}"


def show(out: dict) -> None:
    print(f"BestBot paper results since {START.date()} (paper only; nothing is traded). "
          f"Each profile starts with ${out['account_usd']:,.0f}.")
    if out["minutes"] is not None:
        m = out["minutes"]
        print(f"QQQ minute bars: {m['note']}{' (' + ', '.join(m['saved']) + ')' if m['saved'] else ''}.")
    print(f"  {'profile':14s} {'mix':40s} {'days':>5s} {'return':>8s} {'value':>10s} {'worst drop':>11s}")
    for name, s in out["profiles"].items():
        print(f"  {name:14s} {describe(s):40s} {s['days']:5d} {s['return']:+8.1%} ${s['value_usd']:>9,.2f} "
              f"{s['max_drawdown']:+11.1%}")
    print(f"US Tech 100 minute bars saved through {out['us_saved_through']}; sessions missing: "
          f"{', '.join(out['us_missing']) or 'none'}. Bitcoin data through {out['btc_through']}.")
    print("These are paper results. This is research, not investment advice.")
