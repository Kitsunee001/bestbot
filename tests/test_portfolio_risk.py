"""Portfolio risk and the portfolio halt (bestbot_core/portfolio_risk.py, 2026-12-14)."""
import json

import pandas as pd

from bestbot_core import portfolio_risk as R

S = {"w_btc": 0.45, "lev_btc": 1, "alt_coins": {"ETH-USD": 0.075, "XRP-USD": 0.075}, "w_us": 0.4, "lev_us": 5,
     "btc_usd": 9.0, "alt_usd": {"ETH-USD": 1.5, "XRP-USD": 1.5}, "us100_usd": 40.0, "us_stop_sigma": 1.0,
     "account_usd": 20.0}


class Out:
    def __init__(self):
        self.sent = []

    def send(self, title, body, kind, extra=None, push=True):
        self.sent.append((title, kind))


def series(vals, start="2026-12-07"):
    return pd.Series(vals, index=pd.date_range(start, periods=len(vals)))


def test_model_returns_weights_the_sleeves():
    rows = {"btc": ("b", "P1", series([0.10, 0.0])), "alts": ("a", "P2", series([0.0, 0.20])),
            "us100": ("u", "Q2", series([0.01], "2026-12-08"))}
    r = R.model_returns(S, rows)
    assert r.round(6).tolist() == [0.045, round(0.15 * 0.20 + 2.0 * 0.01, 6)]


def test_halt_fires_once_per_breach_and_rearms(tmp_path):
    p, st, out = tmp_path / "halt.json", {}, Out()
    calm = series([0.01, -0.02, 0.01])
    assert "HALT" not in R.evaluate(S, st, out, r=calm, path=p) and not p.exists() and out.sent == []
    crash = series([0.0, -0.08])                                     # beyond the -7% worst day
    line = R.evaluate(S, st, out, r=crash, path=p)
    assert p.exists() and "HALT ON" in line and out.sent == [("BestBot: PORTFOLIO HALT, no new positions",
                                                              "portfolio_halt")]
    assert "loss in a day -8.0%" in json.loads(p.read_text())["reason"]
    assert "Portfolio halt removed" in R.reset(p) and not p.exists()
    R.evaluate(S, st, out, r=crash, path=p)                           # same breach after your reset: no new halt
    assert not p.exists() and len(out.sent) == 1
    R.evaluate(S, st, out, r=calm, path=p)                            # recovered: re-armed
    R.evaluate(S, st, out, r=crash, path=p)
    assert p.exists() and len(out.sent) == 2


def test_only_risk_adding_alerts_are_marked(tmp_path):
    p = tmp_path / "halt.json"

    class A:
        class Alerts:
            def send(self, title, body, kind, extra=None, push=True):
                return title

    R.guard_alerts(A, path=p)
    a = A.Alerts()
    assert a.send("US Tech 100: BUY (go long) now", "b", "us100", {"old": 0, "new": 1}) == "US Tech 100: BUY (go long) now"
    p.write_text(json.dumps({"since": "2027-01-05T21:20:00", "reason": "loss in a day -8.0%"}))
    assert a.send("US Tech 100: BUY (go long) now", "b", "us100", {"old": 0, "new": 1}).startswith("HALT, don't take")
    assert a.send("Bitcoin: SELL down to 20%", "b", "btc", {"share": 0.2, "prev": 0.6}) == "Bitcoin: SELL down to 20%"
    assert a.send("Bitcoin: BUY up to 60%", "b", "btc", {"share": 0.6, "prev": 0.2}).startswith("HALT")
    assert a.send("Fed day: SELL", "b", "event", {"step": "exit"}) == "Fed day: SELL"
    R.guard_alerts(A, path=p)                                         # installing twice never stacks
    assert a.send("x", "b", "event", {"step": "entry"}) == "HALT, don't take: x"


def test_exposure_and_risk_shares():
    st = {"btc_share": 0.5, "alt_ETH-USD_share": 1.0, "alt_XRP-USD_share": 0.0,
          "events_sent": {"monthend 2026-12-31": "entry"}, "events_legs": {"monthend 2026-12-31": ["US100"]}}
    rows = {r["market"]: r for r in R.exposure(S, st)}
    assert rows["Bitcoin"]["usd"] == 4.5 and round(rows["Bitcoin"]["worst_usd"], 3) == round(4.5 * 0.39, 3)
    assert rows["Ether"]["usd"] == 1.5 and "XRP" not in rows
    assert rows["US Tech 100"]["usd"] == 20.0 and rows["US Tech 100"]["worst"] == 0.0518
    corr = pd.DataFrame([[1.0, 0.9], [0.9, 1.0]], index=["Bitcoin", "Ether"], columns=["Bitcoin", "Ether"])
    sh = R.risk_shares([rows["Bitcoin"], rows["Ether"]], corr, pd.Series({"Bitcoin": 0.03, "Ether": 0.04}))
    assert abs(sum(sh.values()) - 1) < 1e-9 and sh["Bitcoin"] > sh["Ether"]
