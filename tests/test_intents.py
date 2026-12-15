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
