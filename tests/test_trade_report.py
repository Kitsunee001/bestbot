"""Who opened each real trade (bestbot_core/trade_report.py): BestBot's log, an alert, a program, or a person."""
import pytest

from bestbot_core import trade_report as R

ALERT = {"utc": "2026-12-22T17:36:09+00:00", "kind": "us100", "new": -1, "price": 663.5, "sigma": 0.009}


def fill(deal, t, epic="US100", way="SELL", size=0.001, level=27000.0, source="USER", opened=None):
    return {"dateUTC": t, "epic": epic, "dealId": deal, "source": source, "type": "POSITION", "status": "ACCEPTED",
            "details": {"direction": way, "size": size, "level": level, **({"openPrice": opened} if opened else {})}}


def tx(deal, amount, t, kind="TRADE", status="PROCESSED"):
    return {"dealId": deal, "size": str(amount), "dateUtc": t, "transactionType": kind, "status": status}


def account(*fills, txs=(), server="live"):
    return {"server": server, "balances": [{"balance": 10.0}], "activity": list(fills), "transactions": list(txs)}


def who(acc, log=()):
    return {r["deal"]: r["who"] for r in R.trades(acc, log, [ALERT])}


def test_each_kind_of_trade_is_told_apart():
    acc = account(fill("own", "2026-12-22T17:40:17"), fill("size", "2026-12-22T17:41:00"),
                  fill("big", "2026-12-22T17:41:29", size=0.015), fill("late", "2026-12-22T18:41:00"),
                  fill("other way", "2026-12-22T17:42:00", way="BUY"),
                  fill("b", "2026-12-05T15:26:22.066", "BTCUSD"), fill("e", "2026-12-05T15:26:22.538", "ETHUSD"),
                  fill("gold", "2026-12-22T17:43:00", "GOLD"))
    log = [{"server": "live", "epic": "US100", "action": "OPEN", "dealStatus": "ACCEPTED", "position_id": "own",
            "size": 0.001, "level": 27000.0, "slippage_bp": 0.3, "spread_bp": 0.6}]
    assert who(acc, log) == {"own": "bestbot", "size": "uncertain", "big": "after alert", "late": "manual",
                             "other way": "manual", "b": "uncertain", "e": "uncertain", "gold": "manual"}
    assert who(acc)["own"] == "uncertain"                            # without the log it is not called BestBot's
    demo = [{**log[0], "server": "demo"}]
    assert who(acc, demo)["own"] == "uncertain"                      # a demo row never confirms a real trade


def test_result_overnight_account_size_and_rules():
    acc = account(fill("a", "2026-12-22T17:40:17", size=0.015),
                  fill("a", "2026-12-23T10:00:00", way="BUY", size=0.015, level=26900.0, opened=27000.0),
                  fill("a", "2026-12-23T10:00:00", way="BUY", size=0.015, level=26900.0, opened=27000.0),   # sent twice
                  fill("old", "2026-12-22T10:00:00", way="BUY", level=26900.0, opened=27000.0),             # opened before the read
                  *[{"dateUTC": "2026-12-22T22:00:07", "epic": "US100", "dealId": "a", "source": "SYSTEM", "type": "SWAP",
                     "status": "ACCEPTED", "details": {"swap": -0.09}}] * 2,                                  # sent twice too
                  txs=[tx("a", 1.5, "2026-12-23T10:00:00"), tx(None, -0.09, "2026-12-22T22:00:33", "SWAP"),   # names no deal
                       tx("d", 34, "2026-12-23T11:00:00", "DEPOSIT", "DECLINED"), tx("d", 5, "2026-12-01T11:00:00", "DEPOSIT")])
    (r,) = R.trades(acc, [], [ALERT])
    assert (r["pnl"], r["overnight"], r["account_usd"], r["signal_utc"]) == (1.5, -0.09, 8.59, "2026-12-22T17:30:00+00:00")
    assert r["followed_rules"] == "no" and "15 times" in r["broken"] and "overnight" in r["broken"]
    assert r["submitted_utc"] is None and r["slippage_bp"] is None   # nobody recorded them, so they stay empty
    text = R.report([r])
    assert "no trade can be confirmed as BestBot's" in text and "too few" in text and "| under $10, by hand" in text
    assert r["return_bp"] == 37.0 and "0 confirmed BestBot trades and 0 of unknown origin" in text


def test_kinds_never_mix_and_nothing_is_written_into_the_repository(tmp_path):
    live = R.trades(account(fill("x", "2026-12-22T17:40:17")))
    demo = R.trades(account(fill("y", "2026-12-22T17:40:17"), server="demo"))
    assert R.report(demo).startswith("# DEMO MONEY")
    with pytest.raises(ValueError):
        R.report(live + demo)
    with pytest.raises(SystemExit, match="outside the repository"):
        R.main([str(tmp_path / "account.json"), "--out", str(R.ROOT / "results")])
