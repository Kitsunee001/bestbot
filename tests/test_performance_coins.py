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
