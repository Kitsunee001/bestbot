"""Central strategy catalog (config/strategy_catalog.yaml): load, validate, summarise."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "config" / "strategy_catalog.yaml"
STATUSES = ["proposed", "blocked-data", "implemented", "researching", "is-promising", "oos-promising",
            "independently-validated", "paper-trading", "rejected", "archived"]
REQUIRED = ["id", "family", "hypothesis", "rules", "data", "markets", "timeframe", "costs_bps_side",
            "failure_conditions", "status", "evidence"]


def load(path: Path = CATALOG) -> pd.DataFrame:
    items = yaml.safe_load(path.read_text(encoding="utf-8"))["strategies"]
    for it in items:
        missing = [k for k in REQUIRED if k not in it]
        if missing:
            raise ValueError(f"{it.get('id')}: missing fields {missing}")
        if it["status"] not in STATUSES:
            raise ValueError(f"{it['id']}: unknown status {it['status']!r}")
    ids = [it["id"] for it in items]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate strategy ids")
    return pd.DataFrame(items).set_index("id")


def summary(path: Path = CATALOG) -> pd.DataFrame:
    df = load(path)
    return df.groupby("status").size().reindex(STATUSES).dropna().astype(int).to_frame("strategies")
