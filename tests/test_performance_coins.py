"""Menu 10 knows the BESTBOT+ alt coins (2026-12-09): ether and XRP trades are grouped, and the alerted trades are
modelled with the same share the live alerts use. Read-only: nothing here trades."""
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import performance as PF


def test_names():
    got = {n: PF.market_of(n, {}) for n in ("Ethereum", "Ethereum/USD", "XRP/USD", "Ripple", "Netherlands 25",
                                             "Bitcoin", "US Tech 100", "Gold")}
    assert got == {"Ethereum": "ETHUSD", "Ethereum/USD": "ETHUSD", "XRP/USD": "XRPUSD", "Ripple": "XRPUSD",
                   "Netherlands 25": "other", "Bitcoin": "BTCUSD", "US Tech 100": "US100", "Gold": "other"}


def test_real_trades_grouped_by_coin():
    tx = lambda name, size, kind="TRADE", t="2026-12-10T10:00:00": {"instrumentName": name, "size": size,
                                                                     "transactionType": kind, "dateUtc": t}
    v = PF.real_view([tx("Ethereum/USD", "0.30"), tx("Ethereum/USD", "-0.10", t="2026-12-11T10:00:00"),
                      tx("XRP/USD", "1.20"), tx("Ethereum/USD", "-0.02", "SWAP"), tx("Netherlands 25", "5")])
    assert v["ETHUSD"]["trades"] == 2 and abs(v["ETHUSD"]["net"] - 0.18) < 1e-9
    assert v["XRPUSD"]["trades"] == 1 and v["other"]["trades"] == 1


def test_alerted_coin_trades_are_modelled():
    m = PF.model_since(date(2024, 1, 1))
    assert m["ETHUSD"]["trades"] > 0 and m["XRPUSD"]["trades"] > 0
    assert 0 < PF.coin_cost("ETH-USD") < PF.coin_cost("XRP-USD")          # XRP's spread is wider


def test_model_column_uses_the_gap_filter_like_the_alerts():
    import pandas as pd
    from bestbot_core import brackets
    from bestbot_core import engines as EN
    from bot import variant_paper as VP
    panel, _ = VP.load_panel()
    inp = EN.us_inputs(panel)
    for gap in (None, brackets.GAP_MIN):
        det = PF.us_bracket_details(panel, inp, 3.0, 1.0, gap_min=gap)
        eng = EN.us_bracket_trades(panel, inp, 3.0, 1.0, gap_min=gap)
        by_day = {}
        for t in det:
            by_day.setdefault(t["date"], []).append(t["ret"])
        assert all(abs(sum(by_day.get(pd.Timestamp(d), [])) - sum(e)) < 1e-12 for d, e in zip(panel.dates, eng))
    filtered = PF.us_bracket_details(panel, inp, 3.0, 1.0, gap_min=brackets.GAP_MIN)
    assert not any(t["date"] == pd.Timestamp("2026-12-03") for t in filtered)   # the live alerts skipped it too


def test_hand_trades_against_the_alerts():
    import pandas as pd
    tx = lambda name, size, t: {"instrumentName": name, "size": size, "transactionType": "TRADE", "dateUtc": t}
    txs = [tx("US Tech 100", "0.30", "2026-12-10T19:10:00"),        # traded the 12-10 alert
           tx("US Tech 100", "1.00", "2026-12-14T15:00:00"),        # a trade without an alert
           tx("Bitcoin", "5.00", "2026-12-11T10:00:00")]            # another market: ignored here
    model = [{"date": pd.Timestamp("2026-12-10"), "usd": 0.42, "kind": "target"},
             {"date": pd.Timestamp("2026-12-11"), "usd": -0.20, "kind": "stop"}]
    hv = PF.hand_vs_alerts(txs, model)
    assert [r["date"] for r in hv["rows"]] == ["2026-12-10", "2026-12-11", "2026-12-14"]
    assert hv["missed"] == ["2026-12-11"] and hv["extra"] == ["2026-12-14"]
    assert hv["both_days"] == 1 and abs(hv["both_alert_usd"] - 0.42) < 1e-12 and abs(hv["both_your_result"] - 0.30) < 1e-12
