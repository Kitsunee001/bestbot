"""Experiment registry: an append-only JSONL database of every strategy trial ever run.

Why: selection bias grows with the number of things tried. The deflated Sharpe ratio needs the
real trial count and the dispersion of trial Sharpe ratios, and a research log is useless if
failed experiments can quietly disappear. Rows are never edited or deleted; corrections are new rows.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "results" / "experiments.jsonl"


def _hash(spec: dict) -> str:
    return hashlib.sha1(json.dumps(spec, sort_keys=True, default=str).encode()).hexdigest()[:12]


def log_experiment(iteration: str, family: str, name: str, spec: dict, data: str, metrics: dict,
                   decision: str, notes: str = "", counts_as_trial: bool = True, db: Path = DB) -> dict:
    """decision: 'selected' | 'rejected' | 'benchmark' | 'diagnostic' | 'retained' | 'candidate'.

    Environment QTR_RERUN_TAG (e.g. "repaired-panels"): the row is a rerun of an existing pre-registered test on
    corrected data, not a new hypothesis. The tag is appended to the iteration, the row does not count as a
    trial, and the notes say so."""
    tag = os.environ.get("QTR_RERUN_TAG")
    if tag:
        iteration = f"{iteration}+{tag}"
        counts_as_trial = False
        notes = (notes + "; " if notes else "") + f"rerun on corrected data ({tag}); not a new trial"
    row = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "iteration": iteration,
           "family": family, "name": name, "spec_hash": _hash({"family": family, "name": name, **spec}),
           "spec": spec, "data": data, "metrics": {k: (None if v != v else v) for k, v in metrics.items()},
           "decision": decision, "counts_as_trial": counts_as_trial, "notes": notes}
    db.parent.mkdir(parents=True, exist_ok=True)
    with open(db, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, default=float) + "\n")
    return row


def void(entries: list[dict], reason: str, db: Path = DB) -> dict:
    """Neutralise rows logged by mistake (e.g. an accidental re-run) without deleting them: appends a
    correction row listing their (ts, spec_hash). load() then skips them; the originals stay in the file."""
    keys = [{"ts": e["ts"], "spec_hash": e["spec_hash"]} for e in entries]
    row = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "iteration": "correction", "family": "registry",
           "name": "void", "spec_hash": _hash({"voids": keys}), "spec": {}, "data": "", "metrics": {},
           "decision": "correction", "counts_as_trial": False, "notes": reason, "voids": keys}
    with open(db, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return row


def load(db: Path = DB, include_voided: bool = False) -> pd.DataFrame:
    if not db.exists():
        return pd.DataFrame()
    rows = [json.loads(l) for l in db.read_text(encoding="utf-8").splitlines() if l.strip()]
    voided = {(v["ts"], v["spec_hash"]) for r in rows for v in r.get("voids", [])}
    if not include_voided:
        rows = [r for r in rows if (r.get("ts"), r.get("spec_hash")) not in voided]
    df = pd.json_normalize(rows)
    return df


def trial_sharpes(db: Path = DB, key: str = "metrics.is_sharpe") -> pd.Series:
    """Sharpe ratios of every counted trial (for the deflated Sharpe ratio)."""
    df = load(db)
    if df.empty:
        return pd.Series(dtype=float)
    df = df[df["counts_as_trial"]]
    return pd.to_numeric(df[key], errors="coerce").dropna()


def n_trials(db: Path = DB) -> int:
    df = load(db)
    return 0 if df.empty else int(df["counts_as_trial"].sum())
