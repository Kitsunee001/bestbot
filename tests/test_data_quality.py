"""Data quality gate (bestbot_core/data_quality.py, 2026-12-14)."""
import numpy as np
import pandas as pd
import pytest

from bestbot_core import data_quality as Q


def bars(n=60, start=100.0, step=0.01):
    C = start + step * np.arange(n) + 0.002 * np.sin(np.arange(n))
    O = np.r_[start, C[:-1]]
    return O, np.maximum(O, C) + 0.01, np.minimum(O, C) - 0.01, C


def test_clean_minutes_pass_and_each_fault_is_named():
    O, H, L, C = bars()
    assert Q.minute_problems(O, H, L, C, 59, 99.9) == []
    C2 = C.copy(); C2[30] *= 1.05                                    # a bad tick
    assert any("in one minute" in p for p in Q.minute_problems(O, np.maximum(H, C2), L, C2, 59, 99.9))
    C3 = C.copy(); C3[20:45] = C3[20]                                 # 24 carried-forward minutes
    assert any("without a price change" in p for p in Q.minute_problems(O, H, L, C3, 59, 99.9))
    H4 = H.copy(); H4[10] = L[10] - 1
    assert "a bar with its high below its low" in Q.minute_problems(O, H4, L, C, 59, 99.9)
    assert any("opening gap" in p for p in Q.minute_problems(O, H, L, C, 59, 80.0))
    C5 = C.copy(); C5[5] = 0.0
    assert "zero or negative prices" in Q.minute_problems(O, H, np.minimum(L, C5), C5, 59)
    assert Q.minute_problems(O, H, L, C3, 19, 99.9) == []            # only bars up to the check count


def test_daily_checks_and_the_second_source():
    s = pd.Series([100.0, 101.0, 102.0], index=pd.date_range("2026-12-11", periods=3))
    assert Q.daily_problems(s, 102.1) == []
    assert any("Coinbase" in p for p in Q.daily_problems(s, 105.0))
    assert any("daily move" in p for p in Q.daily_problems(pd.Series([100.0, 300.0], index=s.index[:2])))
    assert Q.daily_problems(s, None) == []                           # Coinbase down: the other checks still run
    assert Q.daily_problems(pd.Series([100.0, float("nan")], index=s.index[:2])) == ["no price for the last day"]


class Out:
    def __init__(self):
        self.sent = []

    def send(self, title, body, kind, extra=None, push=True):
        self.sent.append((title, kind))


class Feed:
    def __init__(self, C):
        self.C = C

    @staticmethod
    def trading_day(date):
        return True

    def ready(self, s, date, bar):
        return bar < len(self.C)

    def today(self, s, date):
        O = np.r_[self.C[0], self.C[:-1]]
        return O, np.maximum(O, self.C), np.minimum(O, self.C), self.C

    def prev_close(self, s, date):
        return float(self.C[0])

    def band_history(self, s, date):
        return "passed through"


def test_guarded_feed_blocks_bad_data_and_warns_once_a_day():
    C = bars()[3].copy()
    C[40] *= 1.06
    st, out = {}, Out()
    g = Q.GuardedFeed(Feed(C), out, st)
    assert g.ready("QQQ", "2027-01-05", 29) is True                  # the fault comes later
    assert g.ready("QQQ", "2027-01-05", 59) is False
    assert g.ready("QQQ", "2027-01-05", 59) is False
    assert [k for _, k in out.sent] == ["data_warning"]               # one warning, then the console only
    assert g.band_history("QQQ", "2027-01-05") == "passed through"


def test_checked_crypto_raises_so_the_pass_retries():
    s = pd.Series([100.0, 101.0], index=pd.date_range("2026-12-12", periods=2))
    t = {"date": "2026-12-13", "share": 0.5, "close": 101.0}
    ok = Q.checked_crypto(lambda: t, "Bitcoin", lambda: s, lambda d: 101.2, {})
    assert ok()["share"] == 0.5
    out, st = Out(), {}
    bad = Q.checked_crypto(lambda: t, "Bitcoin", lambda: s, lambda d: 95.0, {"out": out, "st": st})
    with pytest.raises(ValueError, match="Coinbase"):
        bad()
    assert out.sent[0][1] == "data_warning" and st["dq_warned"]["Bitcoin"] == "2026-12-13"
    # 2026-12-15: Yahoo's file lacked the day (the backup filled it from Coinbase) and held today's partial bar
    cached = pd.Series([47602.06, 47585.77, 45682.08], index=pd.to_datetime(["2026-12-12", "2026-12-13", "2026-12-15"]))
    filled = {"date": "2026-12-14", "share": 1.0, "close": 45697.2}
    assert Q.checked_crypto(lambda: filled, "Bitcoin", lambda: cached, lambda d: 45697.2, {})() is filled
