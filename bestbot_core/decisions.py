"""Decision audit log (2026-12-20; the user: "every trading decision should save" its inputs, so that why BestBot acted
or didn't act can be reconstructed). Iteration 42 said that 17 of 120 US Tech 100 decisions can't be reproduced because
Yahoo revises its bars. Iteration 47 found the cause: it recomputed them with another exit rule. With the live rule
all 156 checks of 7-23 December 2026 reproduce, from Yahoo's later data too (research/iteration_47/).

Every decision is appended to logs/decisions/YYYY-MM-DD.jsonl (UTC date), which the hosted workflow commits with the
rest of logs/. Rows are never rewritten: each carries the SHA-256 of the previous row of its file ("prev"), so an
edit or a deleted row breaks the chain (verify()). A later correction is a new row whose "corrects" names the
decision id. The exact inputs travel with the row: for US Tech 100 the day's minute bars up to the decision bar as
the feed served them (gzip + base64), so replay() recomputes the decision from the row alone. For bitcoin the input
is the daily price file the hosted workflow commits on the same run; the row keeps its SHA-256.

Writing the log never stops a pass: a failure is printed and the pass goes on.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "logs" / "decisions"


def strategy_version() -> str:
    """The code that decided: the commit checked out here (GITHUB_SHA is the run's, and the job checks out main)."""
    try:
        sha = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                             timeout=10).stdout.strip()
    except Exception:                                           # noqa: BLE001
        sha = ""
    return sha or os.environ.get("GITHUB_SHA") or "unknown"


def pack(a: np.ndarray) -> str:
    """Exact float64 values, compressed: base64(gzip(raw bytes)), shape kept by the reader from the row."""
    return base64.b64encode(gzip.compress(np.ascontiguousarray(a, dtype="<f8").tobytes(), mtime=0)).decode()


def unpack(s: str, shape) -> np.ndarray:
    return np.frombuffer(gzip.decompress(base64.b64decode(s)), dtype="<f8").reshape(shape)


def _last_hash(f: Path) -> str | None:
    if not f.exists():
        return None
    lines = [x for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    return hashlib.sha256(lines[-1].encode()).hexdigest() if lines else None


def append(row: dict, now: datetime | None = None, folder: Path | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    f = (folder or DIR) / f"{now.date().isoformat()}.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    full = {"logged_utc": now.isoformat(timespec="milliseconds"), "strategy_version": strategy_version(), **row,
            "prev": _last_hash(f)}
    with open(f, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(full, sort_keys=True, default=str) + "\n")
    return full


def safely(fn, *a, **k) -> None:
    try:
        fn(*a, **k)
    except Exception as e:                                      # noqa: BLE001 (the log must never stop trading)
        print(f"  decision log not written ({type(e).__name__}: {e})", flush=True)


def verify(f: Path) -> bool:
    """True if no row of the file was edited, removed or reordered since it was written."""
    prev = None
    for line in [x for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]:
        if json.loads(line).get("prev") != prev:
            return False
        prev = hashlib.sha256(line.encode()).hexdigest()
    return True


# ------------------------------------------------------------------------------------------------- the two markets
def data_time(feed, day) -> str | None:
    """When the feed asked for the day's minutes (UTC), or None for a feed that doesn't download."""
    hit = (getattr(feed, "_cache", None) or {}).get(("QQQ", str(getattr(day, "date", lambda: day)())))
    return hit[0].tz_convert("UTC").isoformat(timespec="milliseconds") if hit else None


def stages(feed) -> dict:
    """Which run decided and when each stage ran (UTC): the order's own stages are in the phone's order log.
    GitHub's page of the run has the time it was created and queued."""
    return {"run_id": os.environ.get("GITHUB_RUN_ID"), "process_start_utc": os.environ.get("BESTBOT_STARTED_UTC"),
            "requests": list(getattr(feed, "requests", None) or []),        # [symbol, interval, start, seconds]
            "computed_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds")}


def us100(day, k: int, eng, res, now_ny, due, source: str = "Yahoo QQQ 1m/5m/1d (yfinance)") -> dict:
    """One US Tech 100 check, from the engine's own inputs (bot/alerts.py US100.last_inputs)."""
    inp = getattr(eng, "last_inputs", None) or {}
    row = {"id": f"us100 {str(getattr(day, 'date', lambda: day)())} {k}", "market": "us100", "check_bar": k,
           "decision_due_ny": str(due), "decided_ny": str(now_ny), "source": source,
           "data_utc": data_time(eng.feed, day), **stages(eng.feed), "engine": type(eng).__name__,
           **{x: getattr(eng, x, None) for x in ("stop_k", "target_r", "gap_min")},
           "freshness_s": round((now_ny.tz_localize(None) - due).total_seconds(), 1) if hasattr(now_ny, "tz_localize")
           else None}
    if res is None:
        return {**row, "status": "no decision (data not ready or missing)", **({"inputs": inp} if inp else {})}
    old, new, info = res
    row.update({"previous": int(old), "intended": int(new), "signal": {1: "long", -1: "short", 0: "flat"}[int(new)],
                "status": "changed" if new != old else "unchanged",
                "values": {x: info.get(x) for x in ("price", "upper", "lower", "average", "sigma")},
                "stopped": info.get("stopped"), "exit": info.get("exit"), "inputs": inp})
    return row


def bitcoin(b: dict, prev, price_file: Path | None = None, market: str = "bitcoin") -> dict:
    """A daily coin decision (bot/alerts.py btc_target, bestbot_core/altcoins.py coin_target) and its price file."""
    sha = hashlib.sha256(price_file.read_bytes()).hexdigest() if price_file and price_file.exists() else None
    read = datetime.fromtimestamp(price_file.stat().st_mtime, timezone.utc).isoformat(timespec="milliseconds") if sha else None
    return {"id": f"{market} {b['date']}", "market": market, "bar": b["date"], "data_utc": read, **stages(None), "previous": prev,
            "intended": b["share"], "signal": f"{len(b['long'])} of 9 trend rules long",
            "status": "changed" if prev is None or abs(prev - b["share"]) > 1e-9 else "unchanged",
            "values": {"close": b["close"], "long": b["long"], "short": b["short"]},
            "source": f"Yahoo {'BTC-USD' if market == 'bitcoin' else market} daily ({b.get('data')})",
            "inputs": {"price_file": str(price_file.relative_to(ROOT)) if price_file else None, "price_file_sha256": sha}}


def replay(row: dict, stop_k: float | None = None) -> int:
    """Recompute a US Tech 100 decision from its row alone: the position the engine reaches. Uses the engine the row
    names (US100Bracket is the live one; the log missed it until 2026-12-23)."""
    from bestbot_core.brackets import US100Bracket
    from bot import alerts as A
    from bot import p0 as P
    inp = row["inputs"]
    n = inp["bars"]
    O, H, L, C = (unpack(inp[x], (n,)) for x in ("O", "H", "L", "C"))
    pad = lambda a: np.r_[a, np.full(P.N - n, np.nan)]

    class Snapshot:
        def has(self, s, d):
            return True

        def today(self, s, d):
            return pad(O), pad(H), pad(L), pad(C)

        def band_history(self, s, d, n=14):
            return unpack(inp["hist_closes"], tuple(inp["hist_shape"])), unpack(inp["hist_opens"], (inp["hist_shape"][0],))

        def prev_close(self, s, d):
            return float("nan") if inp["prev_close"] is None else inp["prev_close"]

    st = inp["state_before"]
    kw = dict(pos=st["pos"], stop_k=row.get("stop_k") if stop_k is None else stop_k, entry_bar=st["entry_bar"],
              entry_sigma=st["entry_sigma"], last_bar=st["last_bar"])
    eng = (US100Bracket(Snapshot(), target_r=row["target_r"], gap_min=row["gap_min"], **kw)
           if row.get("engine") == "US100Bracket" else A.US100(Snapshot(), **kw))
    eng.check(None, row["check_bar"])
    return eng.pos
