"""Execution telemetry (bestbot_core/telemetry.py): every order of the real Executor becomes one complete record, and
results of different kinds are never added together."""
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from bestbot_core import telemetry as T
from test_phone import NOW, Account, follower, intent, restore_halt_path  # noqa: F401 (fixture)


def test_a_trade_from_signal_to_close(tmp_path):
    it = intent(data_utc=(NOW - timedelta(minutes=5, seconds=53)).isoformat(), leverage=5, signal_price=664.65,
                signal_symbol="QQQ")
    f, broker, _ = follower(tmp_path, [it], broker=Account(slip=0.5, tp_back="echo"))
    f.step()
    broker.held = [("US100", "D1", "BUY", 0.001)]
    f.http.intents, f.etag = [it, intent(target=0, minutes_ago=0)], None
    f.step()
    rows = T.read_log(tmp_path / "home" / "orders.jsonl")
    txs = [{"dealId": "D1", "transactionType": "TRADE", "size": "-0.12"},
           {"dealId": "D1", "transactionType": "SWAP", "size": "-0.01"}, {"dealId": "X", "transactionType": "TRADE", "size": "9"}]
    (r,) = T.records(rows, txs)
    assert r["result_type"] == "broker-demo" and r["signal_id"] == it["id"] and r["leverage"] == 5
    assert (r["execution_price"], r["submission_price"], r["slippage_bp"]) == (25001.5, 25001.0, 0.2)
    assert r["stop_loss"] == 24876.5 and r["take_profit"] == 25376.5 and r["notional"] == pytest.approx(25.0015)
    assert r["realized_pnl"] == -0.12 and r["overnight_financing"] == -0.01 and r["fees"] is None
    assert r["exit_price"] == 24999.0 and "10:30 New York check" in r["exit_reason"]
    s = T.steps(r)
    assert s["bar end -> prices received"] == 7 and s["prices received -> published"] == pytest.approx(293)
    text = T.report(rows, txs)
    assert "BROKER-DEMO US100: 1 trades, 1 with a result, P/L -0.12" in text and "p95" in text


def test_kinds_are_never_combined():
    with pytest.raises(ValueError, match="never combined"):
        T.summary([{"result_type": "simulated"}, {"result_type": "broker-live"}])
    with pytest.raises(ValueError):
        T.summary([{"result_type": None}])


def test_old_rows_damaged_lines_and_failures(tmp_path):
    f = tmp_path / "o.jsonl"
    f.write_text(json.dumps({"server": "live", "epic": "US100", "action": "OPEN", "dealStatus": "ACCEPTED", "dealId": "A",
                             "size": 0.001, "level": 25000.0}) + "\n" +
                 json.dumps({"server": "live", "epic": "US100", "action": "OPEN", "dealStatus": "REJECTED"}) + "\n" +
                 json.dumps({"server": "live", "epic": "US100", "skipped": ["x"]}) + "\n" +
                 json.dumps({"server": "live", "epic": "US100", "error": "TimeoutError"}) + '\n{"cut')
    rows = T.read_log(f)
    (r,) = T.records(rows)
    assert r["result_type"] == "broker-live" and r["realized_pnl"] is None and r["exit_reason"] is None
    assert T.outcomes(rows) == {"accepted": 1, "rejected": 1, "no answer": 1, "settled later": 0, "not sent": 1}
    assert "not recorded" in T.report(rows) and "nothing about execution" in T.report([])
