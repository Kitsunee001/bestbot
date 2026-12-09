"""The daily "BestBot is running" message (bestbot_core/daily_summary.py): once a day from 21:15 UTC, hosted copy only.
It only reads the state and the alert log; it changes no signal and places no order."""
import json
import sys
import types
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import daily_summary as DS

COINS = [("btc", "Bitcoin"), ("alt_ETH-USD", "Ether"), ("alt_XRP-USD", "XRP")]
TUE = pd.Timestamp("2026-12-08 21:31", tz="UTC")
STATE = {"btc_share": 0.0, "alt_ETH-USD_share": 0.0, "alt_XRP-USD_share": 0.0, "us_day": "2026-12-08",
         "us_done": [f"c{i}" for i in range(12)]}


def test_quiet_trading_day():
    title, body = DS.compose(STATE, [], TUE, COINS, True, 12)
    assert title == "BestBot is running: no trade today"
    assert "12 of 12 checks done, no trade signal" in body
    assert "Bitcoin 0%, Ether 0%, XRP 0% (no change today)." in body


def test_alerts_listed_and_counted():
    recs = [{"kind": "us100", "title": "US Tech 100: BUY", "pushed": True},
            {"kind": "us100", "title": "US Tech 100: SELL (check of 10:00 NY, sent late)", "pushed": False},
            {"kind": "us100_exit", "title": "US Tech 100: take-profit hit (long closed)"},       # older record: pushed
            {"kind": "btc", "share": 0.0, "prev": 0.0},
            {"kind": "alt", "coin": "ETH-USD", "share": 0.33, "prev": 0.0}]
    st = dict(STATE, **{"alt_ETH-USD_share": 0.33})
    title, body = DS.compose(st, recs, TUE, COINS, True, 12)
    assert title == "BestBot is running: 3 alerts today"
    assert "US Tech 100: BUY; US Tech 100: take-profit hit (long closed)." in body and "sent late" not in body
    assert "Ether 33% (was 0%; alert sent)" in body and "no change today" not in body


def test_weekend_and_missing_checks():
    title, body = DS.compose(dict(STATE, us_day="2026-12-11"), [], pd.Timestamp("2026-12-12 21:30", tz="UTC"),
                             COINS, False, 12)
    assert "no session today" in body and title.endswith("no trade today")
    _, body = DS.compose(dict(STATE, us_done=["a"] * 5), [], TUE, COINS, True, 12)
    assert "5 of 12 checks done" in body


def fake_alerts(tmp_path, records=()):
    log = tmp_path / "alerts.jsonl"
    log.write_text("".join(json.dumps(r) + "\n" for r in records))
    saved = []
    A = types.SimpleNamespace(LOG=log, save_state=lambda st: saved.append(dict(st)), CHECKS=None,
                              P=types.SimpleNamespace(CHECKS=list(range(12)),
                                                      YahooMinuteFeed=types.SimpleNamespace(trading_day=lambda d: True)))
    return A, saved


class Out:
    def __init__(self):
        self.sent = []

    def send(self, title, body, kind, extra=None, push=True):
        self.sent.append((title, kind, push))


def test_sent_once_a_day_from_21_15(tmp_path):
    A, saved = fake_alerts(tmp_path, [{"utc": "2026-12-08T15:35:00+00:00", "kind": "us100", "title": "US Tech 100: BUY"}])
    clock = {"t": pd.Timestamp("2026-12-08 20:35", tz="UTC")}
    out = Out()
    DS.install(A, {"alt_coins": {"ETH-USD": 0.075, "XRP-USD": 0.075}}, now=lambda: clock["t"], out=out,
               checker=lambda s: [])
    st = dict(STATE)
    A.save_state(st)                                   # before 21:15: nothing
    assert out.sent == []
    clock["t"] = pd.Timestamp("2026-12-08 21:31", tz="UTC")
    A.save_state(st)
    assert out.sent == [("BestBot is running: 1 alert today", "daily_summary", True)]
    assert st["summary_day"] == "2026-12-08" and saved[-1]["summary_day"] == "2026-12-08"
    A.save_state(st)                                   # a second run the same evening: not again
    assert len(out.sent) == 1
    clock["t"] = pd.Timestamp("2026-12-09 21:30", tz="UTC")
    A.save_state(st)
    assert len(out.sent) == 2 and out.sent[-1][0] == "BestBot is running: no trade today"


def test_a_failure_never_stops_the_alerts(tmp_path, capsys):
    A, saved = fake_alerts(tmp_path)
    A.P.YahooMinuteFeed.trading_day = lambda d: 1 / 0
    DS.install(A, {}, now=lambda: TUE, out=Out(), checker=lambda s: [])
    A.save_state(dict(STATE))
    assert saved and "daily summary: not sent (ZeroDivisionError" in capsys.readouterr().out


def test_switch(tmp_path):
    f = tmp_path / "bot.json"
    f.write_text(json.dumps({"daily_summary": False}))
    assert DS.enabled(f) is False
    f.write_text(json.dumps({}))
    assert DS.enabled(f) is True
