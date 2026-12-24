"""Iteration 48: how soon after a minute ends is its bar complete at Yahoo, for a program that is already running?
Every minute of the session counts, not only the half hours, so there are enough samples for percentiles. Reads only.

  python research/iteration_48/01_bar_timing.py <minutes to run> <output.json> [place, for the record]
The live rule (bestbot_core/on_time.py) is timed: read every 2 s, same values twice, at least 3 s after the minute. A
second reading a minute later shows whether the settled bar still changed. Clock: GitHub's, via clock_skew_s."""
import json
import sys
import time
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from bestbot_core import on_time as OT  # noqa: E402

S = requests.Session()
S.headers["User-Agent"] = "research-client"


def bars() -> dict:
    """{minute start, epoch: (open, high, low, close)} of the last hour, and the live price with its time."""
    r = S.get("https://query1.finance.yahoo.com/v8/finance/chart/QQQ", params={"interval": "1m", "range": "1d"}, timeout=10)
    r.raise_for_status()
    x = r.json()["chart"]["result"][0]
    q = x["indicators"]["quote"][0]
    return {t: v for t, *v in zip(x["timestamp"], q["open"], q["high"], q["low"], q["close"])}, x["meta"]


def main(minutes: float, out: Path, place: str) -> None:
    rows, stop, skew = [], time.time() + minutes * 60, OT.clock_skew_s()
    while time.time() < stop:
        end = int(time.time() // 60 + 1) * 60
        time.sleep(max(end - time.time(), 0) + 0.01)
        bar, prev, row = end - 60, None, {"end": end, "reads": 0, "refused": 0}
        while time.time() - end < 45:
            try:
                b, meta = bars()
                v = b.get(bar)
            except Exception as e:                                  # noqa: BLE001
                row["refused"], v = row["refused"] + 1, None
                row["error"] = type(e).__name__ + str(getattr(getattr(e, "response", None), "status_code", ""))
            t = time.time() - end
            row["reads"] += 1
            if v and None not in v:
                row.setdefault("first_seen_s", round(t, 2))
                row.setdefault("first_close", v[3])
                if row["reads"] == 1:
                    row["quote_age_s"] = round(time.time() - meta["regularMarketTime"], 2)
                if v == prev and t >= OT.SETTLE_S:
                    row.update(settled_s=round(t, 2), bar=v)
                    break
            prev = v
            time.sleep(OT.READ_EVERY_S)
        if rows and "bar" in rows[-1]:
            try:
                rows[-1]["later"] = bars()[0].get(rows[-1]["end"] - 60)
            except Exception:                                       # noqa: BLE001
                pass
        rows.append(row)
        out.write_text(json.dumps({"place": place, "clock_off_s": skew, "rows": rows}))


if __name__ == "__main__":
    main(float(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "")
