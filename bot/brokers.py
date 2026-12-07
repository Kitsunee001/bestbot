"""Broker adapters.

SimBroker     local paper broker (state in a JSON file). Market-on-open orders fill at the
              next bar's open with the research cost model; stop orders fill like the engine.
AlpacaBroker  Alpaca REST API v2. Paper endpoint by default. The live endpoint requires three
              independent switches (config mode 'live', CLI flag, environment variable) and is
              never enabled by this project.
"""
from __future__ import annotations

import json
import math
import os
import time
import uuid
from abc import ABC, abstractmethod
from pathlib import Path

import pandas as pd
import requests

LIVE_ENV_VAR = "QTR_ENABLE_LIVE_TRADING"
LIVE_ENV_VALUE = "I_ACCEPT_REAL_MONEY_RISK"


class LiveTradingNotAuthorized(RuntimeError):
    pass


class BrokerError(RuntimeError):
    pass


def with_retry(fn, attempts: int = 5, base_delay: float = 1.0, on_retry=None):
    """Call fn() with exponential backoff on network errors and HTTP 429/5xx."""
    last = None
    for k in range(attempts):
        try:
            return fn()
        except (requests.ConnectionError, requests.Timeout, ConnectionError, TimeoutError) as exc:
            last = exc
        except requests.HTTPError as exc:
            code = exc.response.status_code if exc.response is not None else 0
            if code != 429 and code < 500:
                raise
            last = exc
        if on_retry:
            on_retry(k + 1, last)
        time.sleep(base_delay * 2 ** k)
    raise BrokerError(f"giving up after {attempts} attempts: {last}")


class Broker(ABC):
    fractional = False

    @abstractmethod
    def account(self) -> dict: ...          # {'equity', 'cash', 'blocked'}

    @abstractmethod
    def positions(self) -> dict[str, float]: ...

    @abstractmethod
    def open_orders(self) -> list[dict]: ...

    @abstractmethod
    def submit_order(self, symbol: str, qty: float, side: str, order_type: str = "market",
                     tif: str = "opg", stop_price: float | None = None, tag: str = "") -> dict: ...

    @abstractmethod
    def cancel_all(self) -> None: ...

    @abstractmethod
    def cancel_order(self, order_id: str) -> None: ...

    def close_all(self) -> None:
        for sym, q in self.positions().items():
            if q:
                self.submit_order(sym, abs(q), "sell" if q > 0 else "buy", tif="opg", tag="flatten")


# --------------------------------------------------------------------------- local paper
class SimBroker(Broker):
    def __init__(self, state_path: str | Path, initial_cash: float = 100_000.0, cost_bps: float = 5.0,
                 stop_slippage_bps: float = 10.0, fractional: bool = True):
        self.path = Path(state_path)
        self.cost = cost_bps / 1e4
        self.stop_slip = stop_slippage_bps / 1e4
        self.fractional = fractional
        if self.path.exists():
            self.s = json.loads(self.path.read_text())
        else:
            self.s = {"cash": initial_cash, "positions": {}, "orders": [], "fills": [],
                      "last_close": {}, "last_bar": None}
            self._save()

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.s, indent=1, default=str))
        tmp.replace(self.path)

    # -- market simulation: called once per new completed bar, in date order
    def on_bar(self, date, bar: dict[str, tuple], rf_daily: float = 0.0) -> list[dict]:
        """bar: symbol -> (open, high, low, close). Fills queued orders; returns fills."""
        d = str(pd.Timestamp(date).date())
        if self.s["last_bar"] is not None and d <= self.s["last_bar"]:
            return []
        cash = self.s["cash"]
        self.s["cash"] = cash + cash * rf_daily if cash >= 0 else cash * (1 + rf_daily + 0.01 / 252)
        fills, keep = [], []
        orders = sorted(self.s["orders"], key=lambda o: (o["type"] != "market", o["side"] != "sell"))
        for o in orders:
            sym = o["symbol"]
            if sym not in bar or any(not math.isfinite(x) for x in bar[sym]):
                keep.append(o)
                continue
            op, hi, lo, cl = bar[sym]
            px = None
            if o["type"] == "market":
                px = op
            elif o["type"] == "stop":
                if o["side"] == "sell" and (op <= o["stop_price"] or lo <= o["stop_price"]):
                    px = min(op, o["stop_price"]) * (1 - self.stop_slip)
                elif o["side"] == "buy" and (op >= o["stop_price"] or hi >= o["stop_price"]):
                    px = max(op, o["stop_price"]) * (1 + self.stop_slip)
            if px is None:
                if o["tif"] in ("gtc",):
                    keep.append(o)
                continue  # opg/day orders that did not fill expire
            q = o["qty"] if o["side"] == "buy" else -o["qty"]
            fee = abs(q) * px * self.cost
            self.s["cash"] -= q * px + fee
            pos = self.s["positions"].get(sym, 0.0) + q
            if abs(pos) < 1e-9:
                self.s["positions"].pop(sym, None)
            else:
                self.s["positions"][sym] = pos
            f = {"date": d, "symbol": sym, "side": o["side"], "qty": o["qty"], "price": px, "fee": fee,
                 "tag": o.get("tag", ""), "order_id": o["id"]}
            fills.append(f)
            self.s["fills"].append(f)
        self.s["orders"] = keep
        for sym, (_, _, _, cl) in bar.items():
            if math.isfinite(cl):
                self.s["last_close"][sym] = cl
        self.s["last_bar"] = d
        self._save()
        return fills

    def account(self):
        eq = self.s["cash"] + sum(q * self.s["last_close"].get(sym, 0.0)
                                  for sym, q in self.s["positions"].items())
        return {"equity": eq, "cash": self.s["cash"], "blocked": False}

    def positions(self):
        return dict(self.s["positions"])

    def open_orders(self):
        return list(self.s["orders"])

    def submit_order(self, symbol, qty, side, order_type="market", tif="opg", stop_price=None, tag=""):
        if qty <= 0:
            raise BrokerError("qty must be positive")
        o = {"id": uuid.uuid4().hex[:12], "symbol": symbol, "qty": float(qty), "side": side,
             "type": order_type, "tif": tif, "stop_price": stop_price, "tag": tag}
        self.s["orders"].append(o)
        self._save()
        return o

    def cancel_all(self):
        self.s["orders"] = []
        self._save()

    def cancel_order(self, order_id):
        self.s["orders"] = [o for o in self.s["orders"] if o["id"] != order_id]
        self._save()


# --------------------------------------------------------------------------- Alpaca
class AlpacaBroker(Broker):
    PAPER_URL = "https://paper-api.alpaca.markets"
    LIVE_URL = "https://api.alpaca.markets"

    def __init__(self, mode: str = "paper", key_env: str = "ALPACA_API_KEY_ID",
                 secret_env: str = "ALPACA_API_SECRET_KEY", live_confirmed: bool = False,
                 timeout: float = 15.0, retries: int = 5, session: requests.Session | None = None):
        if mode not in ("paper", "live"):
            raise ValueError("mode must be 'paper' or 'live'")
        if mode == "live":
            if not live_confirmed or os.environ.get(LIVE_ENV_VAR) != LIVE_ENV_VALUE:
                raise LiveTradingNotAuthorized(
                    "Live trading is disabled. It requires broker.mode=live, the CLI flag "
                    f"--i-understand-live-risk AND {LIVE_ENV_VAR}={LIVE_ENV_VALUE}.")
        key, secret = os.environ.get(key_env), os.environ.get(secret_env)
        if not key or not secret:
            raise BrokerError(f"missing API credentials in env vars {key_env} / {secret_env}")
        self.base = self.LIVE_URL if mode == "live" else self.PAPER_URL
        self.mode = mode
        self.timeout, self.retries = timeout, retries
        self.http = session or requests.Session()
        self.http.headers.update({"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})

    def _req(self, method, path, **kw):
        def call():
            r = self.http.request(method, self.base + path, timeout=self.timeout, **kw)
            r.raise_for_status()
            return r.json() if r.content else None
        return with_retry(call, self.retries)

    def account(self):
        a = self._req("GET", "/v2/account")
        return {"equity": float(a["equity"]), "cash": float(a["cash"]),
                "blocked": bool(a.get("trading_blocked") or a.get("account_blocked"))}

    def positions(self):
        return {p["symbol"]: float(p["qty"]) for p in self._req("GET", "/v2/positions")}

    def open_orders(self):
        return self._req("GET", "/v2/orders", params={"status": "open", "limit": 500})

    def submit_order(self, symbol, qty, side, order_type="market", tif="opg", stop_price=None, tag=""):
        body = {"symbol": symbol, "qty": str(int(qty)) if float(qty).is_integer() else str(qty),
                "side": side, "type": order_type, "time_in_force": tif,
                "client_order_id": f"qtr-{tag}-{uuid.uuid4().hex[:10]}"[:48]}
        if stop_price is not None:
            body["stop_price"] = f"{stop_price:.2f}"
        return self._req("POST", "/v2/orders", json=body)

    def cancel_all(self):
        self._req("DELETE", "/v2/orders")

    def cancel_order(self, order_id):
        self._req("DELETE", f"/v2/orders/{order_id}")

    def close_all(self):
        self._req("DELETE", "/v2/positions", params={"cancel_orders": "true"})

    def clock(self) -> dict:
        return self._req("GET", "/v2/clock")

    def calendar(self, start, end) -> list[dict]:
        return self._req("GET", "/v2/calendar", params={"start": str(start), "end": str(end)})
