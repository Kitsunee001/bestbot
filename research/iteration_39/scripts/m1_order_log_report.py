"""Module 1 (E1.3): execution quality from BestBot's real order log. Read-only. Run it where the log is:
    python research/iteration_39/scripts/m1_order_log_report.py [path/to/orders.jsonl]
Default path: logs/capital/orders.jsonl (written by bot/capital_com.py on the PC). The phone keeps its own
orders.jsonl in the app's home folder; copy it and pass its path.

Fields used (bot/capital_com.py execution_fields): epic, dealStatus, side, decided_utc, sent_utc, wait_s,
latency_ms, bid, offer, spread_bp, requested, level, slippage_bp, slippage_usd, vs_decision_bp, size, action.
Slippage is signed: positive = worse than the requested price (the offer to buy, the bid to sell)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
MIN_FILLS = 30


def load(path: Path) -> pd.DataFrame:
    rows = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["decided"] = pd.to_datetime(df.get("decided_utc"), utc=True, errors="coerce")
    df["sent"] = pd.to_datetime(df.get("sent_utc"), utc=True, errors="coerce")
    ny = df["sent"].dt.tz_convert("America/New_York")
    df["ny_hour"] = ny.dt.hour
    mins = ny.dt.hour * 60 + ny.dt.minute
    df["us_session"] = np.select([mins < 570, mins < 600, mins < 900, mins < 960], ["pre-open", "first 30 min",
                                 "mid-session", "last hour"], "after close")
    df["utc_hour"] = df["sent"].dt.hour
    df["weekend"] = df["sent"].dt.day_of_week >= 5
    for c in ("slippage_bp", "spread_bp", "latency_ms", "wait_s", "vs_decision_bp", "size", "slippage_usd"):
        df[c] = pd.to_numeric(df.get(c), errors="coerce")
    return df


def summary(g: pd.DataFrame) -> dict:
    s = g["slippage_bp"].dropna()
    return {"orders": int(len(g)), "measured": int(len(s)),
            "slippage_bp_mean": float(s.mean()) if len(s) else None,
            "slippage_bp_median": float(s.median()) if len(s) else None,
            "slippage_bp_worst": float(s.max()) if len(s) else None,
            "spread_bp_mean": float(g["spread_bp"].mean()) if g["spread_bp"].notna().any() else None,
            "cost_vs_mid_bp_mean": float((g["slippage_bp"] + g["spread_bp"] / 2).mean())
            if (g["slippage_bp"].notna() & g["spread_bp"].notna()).any() else None,
            "vs_decision_bp_mean": float(g["vs_decision_bp"].mean()) if g["vs_decision_bp"].notna().any() else None,
            "wait_s_median": float(g["wait_s"].median()) if g["wait_s"].notna().any() else None,
            "latency_ms_median": float(g["latency_ms"].median()) if g["latency_ms"].notna().any() else None,
            "enough_to_judge": bool(len(s) >= MIN_FILLS)}


def report(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"orders": 0}
    out = {"orders": int(len(df)), "status_counts": df["dealStatus"].value_counts().to_dict(), "markets": {}}
    ok = df[df["dealStatus"] == "ACCEPTED"].copy()
    for epic, g in ok.groupby("epic"):
        vol_bucket = pd.qcut(g["spread_bp"].rank(method="first"), 3, labels=["tight", "normal", "wide"]) \
            if g["spread_bp"].notna().sum() >= 3 else pd.Series("n/a", index=g.index)
        size_bucket = pd.qcut(g["size"].rank(method="first"), 2, labels=["small", "large"]) \
            if g["size"].notna().sum() >= 2 else pd.Series("n/a", index=g.index)
        out["markets"][epic] = {
            "all": summary(g),
            "by_side": {k: summary(v) for k, v in g.groupby("side")},
            "by_action": {k: summary(v) for k, v in g.groupby("action")} if "action" in g else {},
            "by_us_session": {k: summary(v) for k, v in g.groupby("us_session")},
            "by_utc_hour": {int(k): summary(v) for k, v in g.groupby("utc_hour")},
            "weekend_vs_weekday": {("weekend" if k else "weekday"): summary(v) for k, v in g.groupby("weekend")},
            "by_spread_tercile": {str(k): summary(v) for k, v in g.groupby(vol_bucket, observed=True)},
            "by_size_half": {str(k): summary(v) for k, v in g.groupby(size_bucket, observed=True)},
            "corr_slippage_vs_spread": float(g["slippage_bp"].corr(g["spread_bp"])) if len(g) > 5 else None,
        }
    return out


if __name__ == "__main__":
    p = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "logs" / "capital" / "orders.jsonl"
    if not p.exists():
        sys.exit(f"No order log at {p}. It lives on the PC (logs/capital/orders.jsonl) or the phone.")
    rep = report(load(p))
    out = Path(__file__).resolve().parents[1] / "results" / "m1_order_log_report.json"
    out.write_text(json.dumps(rep, indent=1, default=str))
    print(json.dumps({k: v for k, v in rep.items() if k != "markets"}, indent=1))
    for e, m in rep.get("markets", {}).items():
        print(e, m["all"])
    print(f"Written to {out}")
