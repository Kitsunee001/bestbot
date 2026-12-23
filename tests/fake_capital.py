"""A stand-in for Capital.com's server, on a real local socket, for whole-path tests. It answers like the documented API
(https://open-api.capital.com, read 2026-12-23) and can fail on purpose: `faults` is a list of (method, part of the path,
what), used once each: "drop" does the work and cuts the line before answering, "lost" cuts it before doing anything,
a number answers that HTTP status without doing anything. It proves BestBot's side only, never Capital.com's."""
import json
import socket
import threading
import time
from datetime import datetime, timezone
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from bot import capital_com as CC

PRICES = {"US100": (27359.1, 27360.9), "BTCUSD": (45300.0, 45330.0), "ETHUSD": (1470.0, 1471.5), "XRPUSD": (0.739, 0.741)}
SMALLEST = {"US100": 0.001, "BTCUSD": 0.0001, "ETHUSD": 0.001, "XRPUSD": 1}


class Fake:
    def __init__(self, equity=25.0):
        self.equity, self.positions, self.confirms, self.activity = equity, {}, {}, []
        self.faults, self.logins, self.token, self.calls, self.n = [], 0, None, [], 0
        self.reject, self.closed_markets, self.halve, self.halve_close, self.late, self.issued = set(), set(), False, False, 0, set()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            log_message = lambda *a: None

            def cut(self):
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)

            def work(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                path = self.path.split("?")[0]
                fault = next((f for f in fake.faults if f[0] == self.command and f[1] in path), None)
                if fault:
                    fake.faults.remove(fault)
                fake.calls.append((self.command, path))
                if fault and fault[2] == "lost":
                    return self.cut()
                code, out = (fault[2], {"errorCode": "error.on.purpose"}) if fault and isinstance(fault[2], int) else \
                    fake.answer(self.command, path, json.loads(body or b"{}"), self.headers)
                if fault and fault[2] == "drop":
                    return self.cut()
                raw = json.dumps(out).encode()
                self.send_response_only(code)
                self.send_header("Date", formatdate(usegmt=True))
                self.send_header("Content-Length", str(len(raw)))
                if path.endswith("/session") and code == 200:
                    self.send_header("CST", out["token"])
                    self.send_header("X-SECURITY-TOKEN", out["token"])
                self.end_headers()
                self.wfile.write(raw)
            do_GET = do_POST = do_DELETE = work
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def client(self) -> CC.CapitalCom:
        api = CC.CapitalCom("demo", env=dict.fromkeys(CC.CRED_ENV, "x"))
        api.base, api.MIN_GAP = self.url, 0
        return api

    def orders(self):
        return [c for c in self.calls if c[0] in ("POST", "DELETE") and "/positions" in c[1]]

    def market(self, epic):
        bid, offer = PRICES[epic]
        now = datetime.now(timezone.utc).isoformat()[:19]
        pct = lambda v: {"unit": "PERCENTAGE", "value": v}
        return {"instrument": {"epic": epic, "name": epic, "lotSize": 1, "currency": "USD", "marginFactorUnit": "PERCENTAGE",
                               "marginFactor": 5 if epic == "US100" else 100},
                "dealingRules": {"minDealSize": {"unit": "POINTS", "value": SMALLEST[epic]}, "minSizeIncrement":
                                 {"unit": "POINTS", "value": SMALLEST[epic]}, "minStopOrProfitDistance": pct(0.01),
                                 "maxStopOrProfitDistance": pct(80)},
                "snapshot": {"bid": bid, "offer": offer, "updateTimeUTC": now, "decimalPlacesFactor": 1, "delayTime": 0,
                             "marketStatus": "CLOSED" if epic in self.closed_markets else "TRADEABLE"}}

    def open(self, b):
        self.n += 1
        ref, epic, bid_offer = f"o_{self.n}", b["epic"], PRICES[b["epic"]]
        if b["size"] < SMALLEST[epic]:
            return 400, {"errorCode": "error.invalid.size.minvalue: " + str(SMALLEST[epic])}
        if epic in self.reject:
            self.confirms[ref] = {"dealStatus": "REJECTED", "dealReference": ref, "rejectReason": "RISK_CHECK"}
            return 200, {"dealReference": ref}
        level, sign = (bid_offer[1], 1) if b["direction"] == "BUY" else (bid_offer[0], -1)
        size, deal = b["size"] / (2 if self.halve else 1), f"D{self.n}"
        self.positions[deal] = {"epic": epic, "position": {
            "dealId": deal, "size": size, "direction": b["direction"], "level": level,
            "createdDateUTC": datetime.now(timezone.utc).isoformat()[:23],
            "stopLevel": level - sign * b["stopDistance"] if b.get("stopDistance") else None,
            "profitLevel": level + sign * b["profitDistance"] if b.get("profitDistance") else None}}
        self.confirms[ref] = {"dealStatus": "ACCEPTED", "status": "OPEN", "dealReference": ref, "dealId": f"x{self.n}",
                              "level": level, "size": size, "affectedDeals": [{"dealId": deal, "status": "OPENED"}]}
        self.act(epic, deal)
        return 200, {"dealReference": ref}

    def act(self, epic, deal):
        self.activity.append({"epic": epic, "dealId": deal, "type": "POSITION", "status": "ACCEPTED",
                              "dateUTC": datetime.now(timezone.utc).isoformat()[:19]})

    def answer(self, method, path, body, headers):
        path = path.removeprefix("/api/v1")
        if path == "/session":
            old = self.issued if self.token else set()              # two devices can be logged in; token = None ends both
            self.logins, self.token = self.logins + 1, f"t{self.logins + 1}"
            self.issued = old | {self.token}
            return 200, {"token": self.token}
        if not self.token or headers.get("CST") not in self.issued:
            return 401, {"errorCode": "error.invalid.session.token"}
        listed = lambda d: {"position": self.positions[d]["position"], "market": {
            "epic": self.positions[d]["epic"], "lotSize": 1, **dict(zip(("bid", "offer"), PRICES[self.positions[d]["epic"]]))}}
        deal = path.split("/")[-1]
        if path == "/accounts":
            return 200, {"accounts": [{"accountId": "1", "preferred": True, "currency": "USD", "status": "ENABLED", "balance":
                                       {"balance": self.equity, "available": self.equity, "profitLoss": 0.0}}]}
        if path == "/accounts/preferences":
            return 200, {"hedgingMode": False, "leverages": {"INDICES": {"current": 20}, "CRYPTOCURRENCIES": {"current": 1}}}
        if path.startswith("/markets/"):
            return (200, self.market(deal)) if deal in PRICES else (404, {"errorCode": "error.not-found.epic"})
        if path == "/positions" and method == "POST":
            return self.open(body)
        if path == "/positions":
            shown = datetime.fromtimestamp(time.time() - self.late, timezone.utc).isoformat()[:23]
            return 200, {"positions": [listed(d) for d, p in self.positions.items() if p["position"]["createdDateUTC"] <= shown]}
        if path.startswith("/positions/") and deal in self.positions:
            if method == "GET":
                return 200, listed(deal)
            self.n += 1
            p, ref = self.positions[deal], f"c_{self.n}"
            if self.halve_close:
                self.halve_close, p["position"]["size"] = False, p["position"]["size"] / 2
            else:
                del self.positions[deal]
            level = PRICES[p["epic"]][0 if p["position"]["direction"] == "BUY" else 1]
            self.confirms[ref] = {"dealStatus": "ACCEPTED", "status": "CLOSED", "dealReference": ref, "dealId": deal, "level": level,
                                  "size": p["position"]["size"], "affectedDeals": [{"dealId": deal, "status": "FULLY_CLOSED"}]}
            self.act(p["epic"], deal)
            return 200, {"dealReference": ref}
        if path.startswith("/confirms/") and deal in self.confirms:
            return 200, self.confirms[deal]
        if path == "/history/activity":
            return 200, {"activities": self.activity}
        if path == "/history/transactions":
            return 200, {"transactions": []}
        return 404, {"errorCode": "error.not-found"}
