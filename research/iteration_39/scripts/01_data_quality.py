"""Stage 3: data-quality checks on every cached dataset -> results/data_quality.json."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import data as D  # noqa: E402

YAHOO = ["QQQ", "SPY", "^NDX", "^GSPC", "NQ=F", "ES=F", "^VIX", "^GDAXI", "^STOXX50E", "^FTSE", "^N225", "^IRX", "^FVX",
         "^TNX", "^TYX", "SHY", "IEF", "TLT", "ZN=F", "ZT=F", "ZB=F", "RSP", "QQQE", "SMH", "SOXX", "BTC-USD"]


def yahoo_checks(sym: str) -> dict:
    df = D.yahoo_daily(sym)
    c, o = df["close"], df["open"]
    r = c.pct_change()
    stale_open = float(((o - c.shift()).abs() < 1e-9 * c).mean())
    gaps = df.index.to_series().diff().dt.days
    return {"rows": len(df), "first": str(df.index[0].date()), "last": str(df.index[-1].date()),
            "duplicates": int(df.index.duplicated().sum()), "nan_open": int(o.isna().sum()),
            "open_equals_prev_close_share": round(stale_open, 4),
            "first_year_open_reliable": next((int(y) for y, g in ((o - c.shift()).abs() > 1e-9 * c)
                                              .groupby(df.index.year) if g.mean() > 0.9), None),
            "abs_return_gt_15pct_days": [str(d.date()) for d in r[r.abs() > 0.15].index][:20],
            "calendar_gaps_gt_5d": int((gaps > 5).sum()),
            "nonpositive_prices": int((df[["open", "high", "low", "close"]] <= 0).sum().sum())}


def hourly_checks() -> dict:
    h = D.binance_klines("spot", "BTCUSDT", "1h", "2017-08", "2026-11")
    full = pd.date_range(h.index[0], h.index[-1], freq="h")
    miss = full.difference(h.index)
    return {"rows": len(h), "first": str(h.index[0]), "last": str(h.index[-1]), "missing_hours": len(miss),
            "missing_by_year": {int(k): int(v) for k, v in pd.Series(1, index=miss).groupby(miss.year).sum().items()},
            "zero_volume_hours": int((h["volume"] == 0).sum()), "duplicates": int(h.index.duplicated().sum())}


def funding_checks() -> dict:
    f = D.binance_funding("BTCUSDT", "2019-09", "2026-11")
    step = f.index.to_series().diff().dt.total_seconds().div(3600).round()
    return {"rows": len(f), "first": str(f.index[0]), "last": str(f.index[-1]),
            "interval_hours_counts": {str(k): int(v) for k, v in step.value_counts().head(5).items()},
            "abs_gt_0.3pct": int((f["funding"].abs() > 0.003).sum()), "min": float(f["funding"].min()),
            "max": float(f["funding"].max())}


def metrics_checks() -> dict:
    m = D.binance_metrics("BTCUSDT", "2020-09-01", "2026-12-16")
    per_day = m.groupby(m.index.floor("D")).size()
    oi = m["sum_open_interest_value"]
    return {"rows": len(m), "first": str(m.index[0]), "last": str(m.index[-1]),
            "columns": list(m.columns), "days": len(per_day), "days_lt_250_snapshots": int((per_day < 250).sum()),
            "nan_share": {c: round(float(m[c].isna().mean()), 4) for c in m.columns},
            "oi_zero_or_nan": int((oi.fillna(0) <= 0).sum()),
            "missing_days": json.loads((D.DATA / "manifest.json").read_text())
            .get("binance:metrics:BTCUSDT", {}).get("missing_days", [])[:50]}


if __name__ == "__main__":
    out = {"yahoo": {}}
    for s in YAHOO:
        out["yahoo"][s] = yahoo_checks(s)
    out["btc_spot_1h"] = hourly_checks()
    out["btc_funding"] = funding_checks()
    out["btc_metrics"] = metrics_checks()
    p = Path(__file__).resolve().parents[1] / "results" / "data_quality.json"
    p.write_text(json.dumps(out, indent=1))
    for k, v in out["yahoo"].items():
        print(f"{k:10s} {v['first']}..{v['last']} dup={v['duplicates']} stale_open={v['open_equals_prev_close_share']}"
              f" open_ok_from={v['first_year_open_reliable']} big={len(v['abs_return_gt_15pct_days'])} gaps={v['calendar_gaps_gt_5d']}")
    for k in ("btc_spot_1h", "btc_funding", "btc_metrics"):
        print(k, {a: b for a, b in out[k].items() if a not in ("nan_share", "columns")})
    print(out["btc_metrics"]["columns"], out["btc_metrics"]["nan_share"])
