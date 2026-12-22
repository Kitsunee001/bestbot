"""The hosted copy's would-be orders, published for the phone app (bestbot_core/intents.py, 2026-12-15)."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import brackets, intents

SPREADS = {"max_spread_bp": {"us100": 3.0, "bitcoin": 50.0}}


def hosted(monkeypatch, tmp_path):
    """A stand-in bot.alerts and bracket order, both recording their calls, with intents installed."""
    monkeypatch.setattr(intents, "FILE", tmp_path / "trades.json")
    sent = []
    A = SimpleNamespace(trade=lambda *a, **k: sent.append(a), WORD={1: "BUY", -1: "SELL", 0: "FLAT"})
    monkeypatch.setattr(brackets, "bracket_order", lambda *a: sent.append(a))
    intents.install(A, SPREADS)
    return A, sent


def test_hosted_orders_are_recorded_once_with_their_stop_and_target(tmp_path, monkeypatch):
    A, sent = hosted(monkeypatch, tmp_path)
    A.trade(None, "bitcoin", "Bitcoin trend", 5 / 9, 9.0, "target 56% after the 2026-12-14 close")
    brackets.bracket_order(None, {}, 1, 40.0, {"time": "10:30", "sigma": 0.004}, 1.0, 3.0)
    brackets.bracket_order(None, {}, 1, 40.0, {"time": "10:30", "sigma": 0.004}, 1.0, 3.0)   # the same check again
    A.trade(None, "us100", "US Tech 100 momentum", 0, 40.0, "end of day: nothing is held overnight")
    rows = json.loads((tmp_path / "trades.json").read_text())["intents"]
    assert [r["market"] for r in rows] == ["bitcoin", "us100", "us100"] and len(sent) == 4   # every call still runs
    btc, entry, close = rows
    assert btc["target"] == 5 / 9 and btc["usd"] == 9.0 and btc["max_spread_bp"] == 50.0 and btc["stop_frac"] is None
    assert entry["target"] == 1 and entry["stop_frac"] == 0.004 and abs(entry["profit_frac"] - 0.012) < 1e-12
    ny = pd.Timestamp(entry["due"]).tz_convert("America/New_York")
    assert (ny.hour, ny.minute) == (10, 30) and entry["max_spread_bp"] == 3.0
    assert close["target"] == 0 and close["id"] != entry["id"]


def test_a_failing_write_never_stops_the_pass(tmp_path, monkeypatch, capsys):
    A, sent = hosted(monkeypatch, tmp_path)

    def broken(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(intents, "record", broken)
    A.trade(None, "bitcoin", "Bitcoin trend", 1.0, 9.0, "x")
    brackets.bracket_order(None, {}, 1, 40.0, {"time": "10:30", "sigma": 0.004}, 1.0, 3.0)
    assert len(sent) == 2 and capsys.readouterr().out.count("phone orders file not updated (OSError") == 2


def test_a_connected_copy_records_nothing(tmp_path, monkeypatch):
    A, sent = hosted(monkeypatch, tmp_path)
    A.trade(object(), "bitcoin", "Bitcoin trend", 1.0, 9.0, "x")                # a real executor: no record
    brackets.bracket_order(object(), {}, 1, 40.0, {"time": "10:30", "sigma": 0.004}, 1.0, 3.0)
    assert len(sent) == 2 and not (tmp_path / "trades.json").exists()


def test_bitcoin_is_published_once_per_day_and_target(tmp_path, monkeypatch):
    """Hosted runs repeat bitcoin's decision every 30 minutes: only the first of each UTC day and target is new."""
    A, sent = hosted(monkeypatch, tmp_path)
    clock = {"t": pd.Timestamp("2026-12-20 00:05", tz="UTC")}
    monkeypatch.setattr(intents.pd.Timestamp, "now", staticmethod(lambda tz=None: clock["t"]))
    targets = [0.0] * 48 + [0.0] * 2 + [5 / 9] * 46                         # day 1: 0%; day 2: 0% then 56%
    for i, target in enumerate(targets):
        clock["t"] = pd.Timestamp("2026-12-20 00:05", tz="UTC") + pd.Timedelta(minutes=30 * i)
        A.trade(None, "bitcoin", "Bitcoin trend", target, 9.0, f"target {target:.0%}")
    rows = json.loads((tmp_path / "trades.json").read_text())["intents"]
    assert len(sent) == len(targets)                                            # every call still runs
    assert [(r["due"][:10], r["target"]) for r in rows] == [("2026-12-20", 0.0), ("2026-12-21", 0.0),
                                                            ("2026-12-21", 5 / 9)]
    assert all(r["due"].endswith("T00:00:00+00:00") for r in rows)
    assert len({r["id"] for r in rows}) == 3


def test_ether_and_xrp_are_published_once_per_day_too(tmp_path, monkeypatch):
    A, sent = hosted(monkeypatch, tmp_path)
    for i in range(48):                                                         # one day of hosted runs
        now = pd.Timestamp("2026-12-20 00:05", tz="UTC") + pd.Timedelta(minutes=30 * i)
        monkeypatch.setattr(intents.pd.Timestamp, "now", staticmethod(lambda tz=None, t=now: t))
        for coin, share in (("ETH-USD", 1.0), ("XRP-USD", 0.0 if i < 30 else 0.5)):
            A.trade(None, coin, f"{coin} trend", share, 1.5, f"target {share:.0%}")
    rows = json.loads((tmp_path / "trades.json").read_text())["intents"]
    assert [(r["market"], r["target"]) for r in rows] == [("ETH-USD", 1.0), ("XRP-USD", 0.0), ("XRP-USD", 0.5)]
    assert len(sent) == 96 and all(r["due"] == "2026-12-20T00:00:00+00:00" for r in rows)
