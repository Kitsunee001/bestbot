"""Decision audit log (bestbot_core/decisions.py, 2026-12-20): every decision is saved with its exact inputs, the
saved row alone reproduces it, rows can't be edited unnoticed, and bitcoin's repeated daily decision is logged once."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import decisions as D
from bot import alerts as A
from bot import p0 as P
from qtr.intraday import IntradayData


def panel(n=30, seed=11):
    rng = np.random.default_rng(seed)
    C = 600 * np.exp(np.cumsum(rng.normal(0, 8e-4, (n, 390)), axis=1)) * np.exp(rng.normal(0, 0.01, (n, 1)))
    O = np.c_[C[:, :1], C[:, :-1]]
    return IntradayData(pd.bdate_range("2026-10-01", periods=n), O, np.maximum(O, C) * 1.0003,
                        np.minimum(O, C) * 0.9997, C, np.ones_like(C), np.r_[np.nan, C[:-1, -1]])


def test_every_us100_decision_replays_from_its_row_alone(tmp_path):
    d = panel()
    feed = P.ReplayFeed({"QQQ": d}, pd.DatetimeIndex(d.dates))
    changes = 0
    for day in d.dates[15:]:
        eng = A.US100(feed, stop_k=1.0)
        for k in P.CHECKS:
            eng.last_inputs = None
            res = eng.check(day, k)
            due = day + pd.Timedelta(minutes=570 + k + 1)
            row = D.append(D.us100(day, k, eng, res, (due + pd.Timedelta(seconds=7)).tz_localize("America/New_York"),
                                   due), folder=tmp_path)
            row = json.loads(json.dumps(row))                          # as read back from the file
            assert D.replay(row, 1.0) == eng.pos
            changes += row["status"] == "changed"
    assert changes > 10
    f = next(tmp_path.glob("*.jsonl"))
    assert D.verify(f)
    lines = f.read_text().splitlines()
    lines[3] = lines[3].replace('"changed"', '"unchanged"') if '"changed"' in lines[3] else lines[3].replace(
        '"unchanged"', '"changed"')
    f.write_text("\n".join(lines) + "\n")
    assert not D.verify(f)                                             # an edited row breaks the chain


def test_bitcoin_logged_once_per_bar_and_target(monkeypatch, tmp_path):
    bars = iter([{"date": "2026-12-19", "share": 0.0}, {"date": "2026-12-19", "share": 0.0},
                 {"date": "2026-12-20", "share": 0.0}, {"date": "2026-12-20", "share": 0.0}])

    def target():
        b = next(bars)
        return {**b, "close": 43000.0, "long": [], "short": [], "data": "cached"}
    monkeypatch.setattr(A, "btc_target", target)

    class Out:
        def send(self, *a, **k):
            pass
    st = {}
    for t in ("2026-12-20 00:30", "2026-12-20 01:00", "2026-12-21 00:30", "2026-12-21 01:00"):
        A.btc_pass(st, Out(), 9.0, pd.Timestamp(t, tz="UTC"), force=True)
    rows = [json.loads(x) for f in sorted(D.DIR.glob("*.jsonl")) for x in f.read_text().splitlines()]
    assert [r["id"] for r in rows] == ["bitcoin 2026-12-19", "bitcoin 2026-12-20"]
    assert all(r["market"] == "bitcoin" and "price_file_sha256" in r["inputs"] for r in rows)


def test_a_failing_log_never_stops_trading(monkeypatch, capsys):
    monkeypatch.setattr(D, "append", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    D.safely(lambda: D.append({}))
    assert "decision log not written (OSError" in capsys.readouterr().out


def test_ether_and_xrp_logged_once_per_bar_and_target():
    from bestbot_core import altcoins as AC
    day = {"d": "2026-12-19"}
    target = lambda coin: {"date": day["d"], "share": 1.0 if coin == "ETH-USD" else 0.0, "close": 3000.0,
                           "long": [], "short": [], "data": "cached"}

    class Out:
        def send(self, *a, **k):
            pass
    alt = AC.make_pass({"alt_usd": {"ETH-USD": 1.5, "XRP-USD": 1.5}}, target_fn=target)
    st = {}
    for t, d in (("2026-12-20 00:30", "2026-12-19"), ("2026-12-20 01:00", "2026-12-19"), ("2026-12-21 00:30", "2026-12-20")):
        day["d"] = d
        alt(st, Out(), pd.Timestamp(t, tz="UTC"), force=True)
    rows = [json.loads(x) for f in sorted(D.DIR.glob("*.jsonl")) for x in f.read_text().splitlines()]
    assert [r["id"] for r in rows] == ["ETH-USD 2026-12-19", "XRP-USD 2026-12-19", "ETH-USD 2026-12-20",
                                       "XRP-USD 2026-12-20"]
    assert rows[0]["inputs"]["price_file"].endswith("yahoo_ETH-USD.csv")
