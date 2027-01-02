"""Capital.com connector (2026-12-06, user request: trade the alert strategies with real money on their own account).

API reference: https://open-api.capital.com/ (sessions, positions, confirms, markets, accounts; limits of 10 requests
per second, 1 position request per 0.1 s, 1 session request per second; sessions last 10 minutes after the last use).

SAFETY: nothing here trades on its own unless you turn on "auto_trade" (below).
  - Credentials come only from environment variables the user sets:
      CAPITAL_API_KEY (Settings > API integrations; requires 2FA);
      CAPITAL_IDENTIFIER (the login);
      CAPITAL_API_PASSWORD (the API key's custom password).
    They are never printed, logged or written to a file.
  - Real money needs ALL THREE live switches, the same as the Alpaca broker:
      - config/capital.json "mode": "live";
      - the CLI flag --i-understand-live-risk;
      - QTR_ENABLE_LIVE_TRADING=I_ACCEPT_REAL_MONEY_RISK.
    "mode": "demo" uses the demo server instead. A missing switch with "mode": "live" refuses to connect.
  - Every order is shown first and needs a typed YES at that moment; an unanswered prompt expires and nothing is sent.
    The one exception is closing positions, and only if the user turns on "auto_exit" in config/capital.json.
    "auto_trade": true (2026-12-15, the user: "it places trades alone and sends me an alert when it does") sends
    every order without asking and reports each one to the phone; every limit below still applies. Off unless set.
  - Hard limits come from config/capital.json:
      - order and total size;
      - a daily loss stop (no new risk after it is hit);
      - a minimum rebalance size.
    A kill-switch file, state/capital/KILL, blocks every order.
  - The bot never changes account settings (leverage, hedging); it only reads them and warns.
  - Optional protective stop for US Tech 100, off by default ("us100_stop_sigma" in config/capital.json; 1 = the
    1-sigma stop of iteration 24). Each US Tech 100 position the bot opens then carries a stop-loss resting at
    Capital.com (stopDistance), shown in the confirmation; it is widened to the market's minimum stop distance if needed.
  - Reductions close whole deals and reopen the remainder; it never relies on netting opposite orders. One order at a
    time is allowed, and every decision first reconciles the positions held, read from the account.

LIVE-TRADING SAFEGUARDS (2026-12-07, user request), all settings in config/capital.json:
  - Execution records. Each order row in logs/capital/orders.jsonl records:
      - the decision time;
      - the bid and offer read just before sending, and the requested price (the offer to buy, the bid to sell);
      - the spread;
      - the fill price, and the slippage in points, basis points and dollars (positive = worse than requested);
      - the time sent, the broker's deal time, and the execution time in milliseconds.
  - Worst-case loss per trade.
      - A position with a stop-loss may lose at most "max_trade_risk_usd" at its stop. The worst case counts the stop
        distance, plus the spread (the API docs don't say whether stopDistance counts from the fill or from the current
        price, so it's added as a cushion), plus "stop_slippage_bp", plus "fx_fee_pct".
      - An order above the limit is cut to fit, or skipped if even the minimum size doesn't fit.
      - After the fill, the stop actually resting on the position is read back and checked again. A missing stop, or a
        loss over the limit, is reported and the position offered for closing.
      - Bitcoin has no stop-loss in this strategy. Its worst case is the loss if it repeated its worst day
        ("btc_stress_drop_pct": 39, i.e. 12 March 2020, low vs the previous close) plus the spread and one night's
        fee. It must stay under "max_btc_stress_loss_usd" for the whole bitcoin position after the order.
      - Ether and XRP (2026-12-18, the user's go-ahead) follow bitcoin's trend rule, also without a stop-loss: the same
        cap, with their own worst days (COIN_WORST_DAY_PCT).
      - Any other position without a stop-loss isn't opened.
  - Daily loss stop.
      - Today's result (since 00:00 UTC, in the account's currency) is the equity change since the bot's first look
        today. That start value is saved in state/capital/day.json, so restarts don't reset it.
      - It is corrected with Capital.com's transaction history: P/L booked earlier today counts; deposits and
        withdrawals don't.
      - Once the loss reaches "daily_loss_stop", nothing adds risk until 00:00 UTC. Closing positions, and reopening
        the smaller remainder of a reduction, still go through. It is announced once. 0 turns it off.

  python -m bot.capital_com --status                 # connect, show accounts, settings, open positions and their
                                                     # worst-case losses (no orders)
  python -m bot.capital_com --ready                  # is everything in place for orders? (no orders)
  python -m bot.capital_com --test-order us100       # opens the smallest position after your YES, measures, closes it
  python -m bot.capital_com --find "US Tech 100"     # find the epic of a market and its dealing rules
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import requests
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError

from bot import shared_config
from bot.brokers import LIVE_ENV_VALUE, LIVE_ENV_VAR

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "capital.json"
SHARED = ROOT / "config" / "bot.json"                  # sizes, limits and market codes, the same everywhere
LIVE_CONFIG = ROOT / "config" / "live_execution.json"     # the separate real-money settings: only with --live-config
STATE = ROOT / "state" / "capital"
PORTFOLIO_HALT = ROOT / "state" / "portfolio_halt.json"   # BestBot's portfolio halt (bestbot_core/portfolio_risk.py)
ORDER_LOG = ROOT / "logs" / "capital" / "orders.jsonl"
URLS = {"live": "https://api-capital.backend-capital.com", "demo": "https://demo-api-capital.backend-capital.com"}
CRED_ENV = ("CAPITAL_API_KEY", "CAPITAL_IDENTIFIER", "CAPITAL_API_PASSWORD")
DEFAULTS = {"mode": "demo", "epics": {"bitcoin": "", "us100": ""}, "max_order_usd": 25.0, "max_total_usd": 50.0,
            "daily_loss_stop": 5.0, "rebalance_min_usd": 5.0, "confirm_timeout_s": 300, "auto_exit": False,
            "auto_trade": False,
            "us100_stop_sigma": 0, "max_trade_risk_usd": 0.5, "stop_slippage_bp": 5.0, "fx_fee_pct": 0.0,
            "btc_stress_drop_pct": 39.0, "max_btc_stress_loss_usd": 10.0}
COIN_WORST_DAY_PCT = {"ETH-USD": 43.0, "XRP-USD": 55.0,   # as bestbot_core/altcoins.py: 12 Mar 2020, 23 Dec 2020
                      "QQQ": 12.0}                        # the slow holding (bestbot_core/slow_us.py): 16 Mar 2020
MAX_MOVE = {"us100": 0.002}     # an opening order isn't sent when the price moved more than this since it was sized: half
MAX_MOVE_COIN = 0.01            # of a usual US Tech 100 stop, and 1% for the coins
DOUBLE_WATCH_S = 600            # how long after a fill to look for another device's same order
BALANCE_GAP = 0.2               # an account this much smaller than BestBot plans with trades smaller sizes (Executor.fitted)
ACCOUNT_SHARE = {"daily_loss_stop": 0.25, "max_trade_risk_usd": 0.05, "max_btc_stress_loss_usd": 0.5}   # the most of the
                                # account each limit may be (2026-12-25, your decision: "risk less" on a small account)
MAX_QUOTE_AGE_S = 120.0         # an older price opens nothing (closing still goes through)
FRESH_S = 2.0                   # one order doesn't read the account and its positions twice within this time
SETTLE_UNKNOWN_S = 60.0         # an order without an answer is looked up on the account after this long
GIVE_UP_S = 25 * 60.0           # an opening one that the account doesn't show blocks other orders this long. It is never
                                # sent again for the same signal: time alone doesn't prove it was refused (2027-01-02)
LOST_S = 24 * 3600.0            # and it is still looked for this long, in case it shows up late
MATCH_S = (-5.0, 60.0)          # a position is that order's only if it was created this close to the sending
OVERNIGHT_RATE = 0.10           # a year: a cautious ceiling for one night's fee in bitcoin's worst-day loss
TRADING_TX = {"TRADE", "SWAP", "TRADE_COMMISSION", "TRADE_COMMISSION_GSL", "FX_COMMISSION", "TRADE_CORRECTION",
              "TRADE_SLIPPAGE_PROTECTION", "CORPORATE_ACTION", "REBATE", "INACTIVITY_FEE", "NEGATIVE_BALANCE_PROTECTION"}
MONEY_TX = {"DEPOSIT", "WITHDRAWAL", "TRANSFER", "WITHDRAWAL_MONEY_BACK", "REFUND", "CHARGEBACK", "BONUS",
            "CREDIT_FACILITY", "WRITE_OFF_OR_CREDIT", "COMPLAINT_SETTLEMENT", "ADJUSTMENT", "CONVERSION"}


class CapitalError(RuntimeError):
    pass


class LoginRefused(CapitalError):
    pass


class NotTradeable(CapitalError):
    """The market is closed: an order would only be rejected."""


class OrderRefused(CapitalError):
    """Capital.com answered the order itself with an error: it never became an order, so nothing is unknown.
    `again`: a refused login or too many requests, so the same order can be sent on the next look."""
    again = False


class LiveNotAuthorized(RuntimeError):
    pass


def swap_in(f: Path, data: dict) -> None:
    """Write then swap: an app killed here never leaves half a record, which would block every later order."""
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(f)


def opened_deal(c: dict) -> str | None:
    """The position an opening order's confirmation names."""
    return next((a.get("dealId") for a in (c.get("affectedDeals") or []) if a.get("status") == "OPENED"),
                None) or c.get("dealId")


def order_state(c: dict, size: float | None = None) -> str:
    """What Capital.com's confirmation proves about an order: "rejected", "filled", "partly filled", or "accepted" when
    it gives no fill price. An order it never took is "refused"; one without an answer is "unknown" (_send)."""
    if c.get("dealStatus") != "ACCEPTED":
        return "rejected"
    if c.get("level") is None:
        return "accepted"
    got = c.get("size")
    return "partly filled" if size and got is not None and float(got) < size - 1e-9 else "filled"


def load_config(path: Path | None = None) -> dict:
    path = path or CONFIG
    cfg = json.loads(json.dumps(DEFAULTS))
    if path.exists():
        user = json.loads(path.read_text())
        cfg.update({k: v for k, v in user.items() if k != "epics"})
        cfg["epics"].update(user.get("epics", {}))
        shared = json.loads(SHARED.read_text()) if SHARED.exists() else {}
        cfg.update(shared_config.limits(shared, user))
        if shared.get("epics"):
            cfg["epics"] = {k: shared["epics"][k] for k in ("bitcoin", "us100")}    # this computer trades these two
        if shared.get("account_usd"):
            cfg["account_usd"] = shared["account_usd"]
    return cfg


def environment(cfg: dict, cli_live_flag: bool, env=os.environ) -> str:
    """'demo', or 'live' only when all three switches are on (and "enabled", in the separate real-money settings)."""
    mode = cfg.get("mode", "demo")
    if mode == "demo":
        return "demo"
    if mode != "live":
        raise LiveNotAuthorized(f'config mode must be "demo" or "live", not {mode!r}')
    if cfg.get("enabled", True) is not True:
        raise LiveNotAuthorized('these real-money settings are off: "enabled" isn\'t true in config/live_execution.json')
    missing = [name for name, ok in (("the CLI flag --i-understand-live-risk", cli_live_flag),
                                     (f"{LIVE_ENV_VAR}={LIVE_ENV_VALUE}", env.get(LIVE_ENV_VAR) == LIVE_ENV_VALUE)) if not ok]
    if missing:
        raise LiveNotAuthorized("Real-money mode needs all three switches; missing: " + " and ".join(missing))
    return "live"


def http_date(r) -> datetime | None:
    """The server's clock when it sent this answer, or None."""
    try:
        return parsedate_to_datetime(r.headers["Date"]).astimezone(timezone.utc)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def quote_age(snap: dict, server: datetime | None) -> float | None:
    """Seconds since the market's price last changed, or None if the answer doesn't say. The docs show updateTime
    without its time zone (2026-12-23), so for that field whole hours are ignored: 2 to 58 minutes are caught, an exact
    number of hours is not."""
    if float(snap.get("delayTime") or 0) > 0:               # a delayed price feed, in minutes
        return float(snap["delayTime"]) * 60
    try:
        utc = "updateTimeUTC" in snap
        t = datetime.fromisoformat(str(snap["updateTimeUTC" if utc else "updateTime"]).replace("Z", ""))
        age = (server - t.replace(tzinfo=timezone.utc)).total_seconds()
    except (KeyError, TypeError, ValueError):
        return None
    age = age if utc else (age + 60) % 3600 - 60            # the server's Date has whole seconds: allow a little ahead
    return max(age, 0.0)


# =============================================================================== API client
class FreshSession(requests.Session):
    """Never sends on a connection that was quiet for a while. Mobile networks and routers forget those without a word, and
    the next request then waits for its whole timeout: the phone's log of 2026-12-29 has 20 s lost that way on the first
    request after 35 minutes. A new connection costs two or three round trips."""

    QUIET_S = 20.0
    _used = 0.0

    def request(self, *a, **k):
        if time.time() - self._used > self.QUIET_S:     # not monotonic: that clock stops while an Android phone sleeps
            self.close()                                # only its connections; the next request opens new ones
        try:
            return super().request(*a, **k)
        finally:
            self._used = time.time()


class CapitalCom:
    """Thin REST client. Credentials are read from the environment at login and kept only in memory."""

    MIN_GAP = 0.11                      # seconds between requests (limits: 10/s overall, 1 position request / 0.1 s)
    IDLE = 540                          # re-login after 9 minutes without a request (sessions last 10)

    def __init__(self, env_name: str, env=os.environ, session: requests.Session | None = None):
        if env_name not in URLS:
            raise ValueError("env_name must be 'demo' or 'live'")
        self.env_name, self.base = env_name, URLS[env_name]
        self._env = env
        self.http = session or FreshSession()
        self._tokens: dict | None = None
        self._last = self._begun = 0.0
        self.server_time: datetime | None = None     # the Date of Capital.com's last answer: quotes are aged against it

    def __repr__(self):                 # never show tokens or credentials
        return f"CapitalCom({self.env_name}, logged_in={self._tokens is not None})"

    def _creds(self):
        vals = [self._env.get(k, "").strip() for k in CRED_ENV]
        missing = [k for k, v in zip(CRED_ENV, vals) if not v]
        if missing:
            raise CapitalError("Missing environment variable(s): " + ", ".join(missing) +
                               ". Set them yourself in Windows (user environment variables); never share them.")
        return vals

    def _wait(self):
        gap = time.time() - self._begun
        if gap < self.MIN_GAP:
            time.sleep(self.MIN_GAP - gap)

    def login(self):
        key, ident, pwd = self._creds()
        self._wait()
        self._begun = time.time()
        r = self.http.post(self.base + "/api/v1/session", headers={"X-CAP-API-KEY": key, "Content-Type": "application/json"},
                           json={"identifier": ident, "password": pwd, "encryptedPassword": False}, timeout=20)
        self._last = time.time()
        if r.status_code != 200:                     # Capital.com's reason, e.g. {"errorCode":"error.invalid.api.key"}
            raise LoginRefused(f"Capital.com refused the login ({self.env_name} server, HTTP {r.status_code} "
                               f"{r.text[:100]}). Check: the API key is on and made for this account type; the password "
                               "is the key's own password, not your account password; the login is your email.")
        cst, sec = r.headers.get("CST"), r.headers.get("X-SECURITY-TOKEN")
        if not cst or not sec:
            raise CapitalError("Login answer had no session tokens.")
        self._tokens = {"CST": cst, "X-SECURITY-TOKEN": sec}
        return r.json()

    def request(self, method: str, path: str, retry: bool = True, **kw):
        if self._tokens is None or time.time() - self._last > self.IDLE:
            self.login()
        self._wait()
        self._begun = time.time()                     # the limit counts requests, so the gap runs from start to start
        headers = {**self._tokens, "Content-Type": "application/json"}
        r = self.http.request(method, self.base + path, headers=headers, timeout=20, **kw)
        self._last = time.time()
        self.server_time = http_date(r)
        if r.status_code == 401 and retry:            # session expired: log in again once
            self._tokens = None
            return self.request(method, path, retry=False, **kw)
        if r.status_code >= 400:
            raise CapitalError(f"{method} {path} failed: HTTP {r.status_code} {r.text[:300]}")
        return r.json() if r.content else {}

    # -- reads
    def accounts(self):
        return self.request("GET", "/api/v1/accounts").get("accounts", [])

    def preferences(self):
        return self.request("GET", "/api/v1/accounts/preferences")

    def market(self, epic: str):
        return self.request("GET", f"/api/v1/markets/{epic}")

    def search(self, term: str):
        return self.request("GET", "/api/v1/markets", params={"searchTerm": term}).get("markets", [])

    def positions(self):
        return self.request("GET", "/api/v1/positions").get("positions", [])

    def position(self, deal_id: str) -> dict:
        """One open position: {"position": {...}, "market": {...}}."""
        return self.request("GET", f"/api/v1/positions/{deal_id}")

    def transactions(self, start: str, end: str, kind: str | None = None) -> list:
        """Transaction history between two UTC times "YYYY-MM-DDTHH:MM:SS" (the API filters on dateUtc). The docs give
        no field descriptions: "size" reads as the transaction's money amount, in the account's currency."""
        params = {"from": start, "to": end, **({"type": kind} if kind else {})}
        return self.request("GET", "/api/v1/history/transactions", params=params).get("transactions", [])

    # -- orders (called only by Executor after the user's confirmation)
    def open_position(self, epic: str, direction: str, size: float, stop_distance: float | None = None,
                      profit_distance: float | None = None) -> dict:
        """Market position; stop_distance / profit_distance (price points from the fill) attach a resting stop-loss /
        take-profit at the broker."""
        if direction not in ("BUY", "SELL"):
            raise ValueError("direction must be BUY or SELL")
        body = {"epic": epic, "direction": direction, "size": size}
        if stop_distance:
            body["stopDistance"] = stop_distance
        if profit_distance:
            body["profitDistance"] = profit_distance
        ref = self._order("POST", "/api/v1/positions", json=body).get("dealReference", "")
        try:
            return self.confirm(ref)
        except Exception as e:
            e.reference = ref                           # the outcome can still be looked up by it
            raise

    def _order(self, method: str, path: str, **kw) -> dict:
        try:
            return self.request(method, path, **kw)
        except requests.ConnectionError as e:
            cause = getattr(e.args[0] if e.args else None, "reason", None)
            if not isinstance(cause, (NewConnectionError, ConnectTimeoutError)):
                raise                                   # cut later: the order may have arrived
            no = OrderRefused(f"no connection to Capital.com, so the order never left ({type(cause).__name__})")
            no.again = True
            raise no from e
        except LoginRefused as e:
            no = OrderRefused(str(e))                   # the login failed, so the order was never sent
            no.again = True
            raise no from e
        except CapitalError as e:                       # a 4xx is a definite no; a 5xx or a timeout proves nothing
            if re.search(r"failed: HTTP 4(?!08)\d\d ", str(e)):
                no = OrderRefused(str(e))
                no.again = "HTTP 429" in str(e)
                raise no from e
            raise

    def close_position(self, deal_id: str) -> dict:
        ref = self._order("DELETE", f"/api/v1/positions/{deal_id}")
        return self.confirm(ref.get("dealReference", ""))

    def look_up(self, deal_ref: str) -> dict | None:
        """What became of an order, by its reference; None when Capital.com doesn't know it (yet)."""
        try:
            c = self.request("GET", f"/api/v1/confirms/{deal_ref}")
        except CapitalError as e:
            if "HTTP 404" in str(e):
                return None
            raise
        return c if c.get("dealStatus") else None

    def confirm(self, deal_ref: str, tries: int = 10) -> dict:
        if not deal_ref:
            raise CapitalError("The order answer had no deal reference: check your positions on Capital.com.")
        for _ in range(tries):
            try:
                c = self.request("GET", f"/api/v1/confirms/{deal_ref}")
                if c.get("dealStatus"):
                    return c
            except CapitalError as e:
                if "HTTP 404" not in str(e):
                    raise
            time.sleep(0.5)
        raise CapitalError(f"No confirmation for {deal_ref}: check your positions on Capital.com before anything else.")


# =============================================================================== confirmation prompt
def ask_yes(prompt: str, timeout_s: float = 300.0) -> bool:
    """True only if the user types YES within the time limit (Windows console: the loop keeps running meanwhile)."""
    print(prompt, end="", flush=True)
    if sys.platform != "win32" or not sys.stdin.isatty():
        try:
            return input().strip().upper() == "YES"
        except EOFError:
            print()
            return False
    import msvcrt
    buf, end = "", time.time() + timeout_s
    while time.time() < end:
        if msvcrt.kbhit():
            ch = msvcrt.getwche()
            if ch in ("\r", "\n"):
                print()
                return buf.strip().upper() == "YES"
            buf = buf[:-1] if ch == "\b" else buf + ch
        else:
            time.sleep(0.05)
    print("\n  No answer in time: nothing was sent.")
    return False


# =============================================================================== execution with limits
def round_size(units: float, rules: dict) -> float:
    """Round down to the minimum size increment; 0 if below the minimum deal size."""
    step = float(((rules.get("minSizeIncrement") or {}).get("value")) or 0) or 1e-8
    minimum = float(((rules.get("minDealSize") or {}).get("value")) or 0)
    size = math.floor(units / step + 1e-9) * step
    size = float(f"{size:.10f}")
    return size if size >= minimum and size > 0 else 0.0


def stop_distance(frac: float, price: float, rules: dict) -> tuple[float, bool]:
    """Stop-loss distance in price points for a stop `frac` (e.g. 0.012) of the price away from the fill.

    It is widened to the market's minimum stop distance when needed (POINTS, or PERCENTAGE of the price), capped at the
    maximum, and rounded up to the price's decimals. Returns (distance, widened to the minimum)."""
    def rule(name):
        r = rules.get(name) or {}
        v = float(r.get("value") or 0.0)
        return v / 100.0 * price if r.get("unit") == "PERCENTAGE" else v
    want, lo, hi = frac * price, rule("minStopOrProfitDistance"), rule("maxStopOrProfitDistance")
    dist = max(want, lo)
    if hi > 0:
        dist = min(dist, hi)
    dp = rules.get("_decimals")
    f = 10 ** int(dp if dp is not None else 2)
    dist = math.ceil(dist * f - 1e-9) / f
    return dist, lo > want


# =============================================================================== risk arithmetic
def stop_risk_usd(units: float, lot: float, stop_pts: float, spread_pts: float, price: float, cfg: dict) -> float:
    """Most a position can lose at its stop-loss, in the market's currency (dollars for both markets). It counts:
      - the stop distance;
      - the spread, as a cushion (the API docs don't say whether stopDistance counts from the fill or from the current
        price);
      - the slippage allowance (stop_slippage_bp of the price; stops can fill beyond their level in fast markets);
      - the currency-conversion fee (fx_fee_pct)."""
    slip = float(cfg.get("stop_slippage_bp", 0.0)) / 1e4 * price
    return units * lot * (stop_pts + spread_pts + slip) * (1 + float(cfg.get("fx_fee_pct", 0.0)) / 100)


def stress_loss_usd(units: float, lot: float, price: float, spread_pts: float, cfg: dict,
                    drop_pct: float | None = None) -> float:
    """A coin's worst case without a stop-loss: the loss if it repeated its worst day (btc_stress_drop_pct for
    bitcoin, drop_pct for the others), plus the spread and one night's fee, plus the conversion fee."""
    notional = units * lot * price
    worst = notional * float(cfg.get("btc_stress_drop_pct", 39.0) if drop_pct is None else drop_pct) / 100
    return (worst + units * lot * spread_pts + notional * OVERNIGHT_RATE / 360) * (1 + float(cfg.get("fx_fee_pct", 0.0)) / 100)


def no_stop_coin(cfg: dict, epic: str | None) -> tuple[str, float] | None:
    """(name, worst-day drop in %) for the coins traded without a stop-loss, else None."""
    keys = [k for k, e in (cfg.get("epics") or {}).items() if epic and e == epic]
    if "bitcoin" in keys:
        return "bitcoin", float(cfg.get("btc_stress_drop_pct", 39.0))
    return next(((k.split("-")[0], COIN_WORST_DAY_PCT[k]) for k in keys if k in COIN_WORST_DAY_PCT), None)


def execution_fields(side: str, quote: dict | None, level, size: float, lot: float, decision_mid: float | None,
                     decided: float, sent: float, ms: float) -> dict:
    """Execution quality of one fill. Slippage is signed so that positive means worse than the requested price: the
    offer to buy, the bid to sell, both read just before sending."""
    sign = 1.0 if side == "BUY" else -1.0
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="milliseconds")
    out = {"side": side, "decided_utc": iso(decided), "sent_utc": iso(sent), "wait_s": round(sent - decided, 1),
           "latency_ms": int(round(ms))}
    fill = float(level) if level is not None else None
    if quote:
        bid, offer = quote["bid"], quote["offer"]
        req = offer if side == "BUY" else bid
        out.update({"bid": bid, "offer": offer, "quote_time": quote.get("time"), "spread_pts": round(offer - bid, 8),
                    "spread_bp": round((offer - bid) / ((offer + bid) / 2) * 1e4, 3), "requested": req})
        if fill is not None and req:
            slip = (fill - req) * sign
            out.update({"slippage_pts": round(slip, 8), "slippage_bp": round(slip / req * 1e4, 3),
                        "slippage_usd": round(slip * size * lot, 6)})
    if fill is not None and decision_mid:
        out["vs_decision_bp"] = round((fill - decision_mid) * sign / decision_mid * 1e4, 3)
    return out


def outcome(row: dict) -> str:
    """One order row in words, e.g. "filled at 24999.5" or "rejected (RISK_CHECK)"."""
    if row["state"] in ("filled", "partly filled"):
        part = f" ({row['filled_size']:g} of {row['size']:g})" if row["state"] == "partly filled" else ""
        return f"{row['state']}{part} at {row['level']}"
    why = f" ({row['reject_reason']})" if row.get("reject_reason") else ""
    return f"{row['state']}{why}" + (", no fill price given: check your positions" if row["state"] == "accepted" else "")


def tx_time(t: dict) -> datetime | None:
    """UTC time of a transaction (dateUtc; date as a fallback)."""
    s = t.get("dateUtc") or t.get("dateUTC") or t.get("date")
    try:
        d = datetime.fromisoformat(str(s).replace("Z", ""))
    except (TypeError, ValueError):
        return None
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)


def tx_amount(t: dict) -> float:
    try:
        return float(t.get("size") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def money_move(t: dict) -> float:
    """Deposits add to the equity and withdrawals take from it, whatever sign the history gives them."""
    amt, kind = tx_amount(t), t.get("transactionType")
    if kind == "DEPOSIT":
        return abs(amt)
    if kind == "WITHDRAWAL":
        return -abs(amt)
    return amt


class Executor:
    """Turns strategy targets into confirmed orders on the user's account, inside the configured limits."""

    def __init__(self, api: CapitalCom, cfg: dict, ask=ask_yes, notify=None, state_dir: Path = STATE,
                 order_log: Path = ORDER_LOG, alert=None):
        self.api, self.cfg, self.ask, self.notify = api, cfg, ask, notify or (lambda t, b: None)
        self.alert = alert or self.notify           # important warnings (daily stop, stop-loss checks)
        self.state_dir, self.order_log = state_dir, order_log
        self.context: dict = {}                     # what caused the orders (the phone: the signal's id and times)
        self.guard = lambda: None                   # why nothing may be opened now (the shared configuration), or None
        self.account: dict = {}                     # the account as last read
        self._leverages: tuple = (None, {})         # (day, the account's leverage settings)
        self.on_settled = lambda epic, deal_id: None    # told the deal an unanswered opening order turned out to be
        self.own = None                             # the deals it may close and count: a function giving their ids (the phone),
                                                    # or None for every position on its markets
        self.on_gone = lambda signal_id: None       # told a signal whose unanswered order is settled: never sent again
        self._gone: set = set()                     # those signals
        self._recent: dict = {}                     # this device's last opening fill on each market (recheck_doubles)
        self._deals: dict = {}                      # the last look at each market's deals, for an unanswered order
        self._book: tuple = (-math.inf, [])         # (when, the open positions): see FRESH_S
        self._account_at = -math.inf

    # -- guards
    def killed(self) -> bool:
        return (self.state_dir / "KILL").exists()

    def equity(self) -> float:
        accs = self.api.accounts()
        acc = next((a for a in accs if a.get("preferred")), accs[0] if accs else None)
        if acc is None:
            raise CapitalError("No account found.")
        bal = acc.get("balance", {})
        eq = float(bal.get("balance", 0.0)) + float(bal.get("profitLoss", 0.0))
        self.account = {"equity": eq, "available": bal.get("available"), "currency": acc.get("currency")}
        self._account_at = time.monotonic()
        return eq

    def limit(self, key: str) -> float:
        """A loss limit of the configuration, or its share of the account when that is less. 0: no limit."""
        lim = float(self.cfg.get(key) or 0.0)
        if lim <= 0:
            return 0.0
        if not self.account:
            self.equity()
        return min(lim, max(ACCOUNT_SHARE[key] * self.account["equity"], 0.01))

    def fitted(self, units: float, rules: dict) -> float:
        """The planned size, in proportion on an account over 20% smaller than planned, but not below the market's
        smallest order. A plan below that order still opens nothing, and the plan is never exceeded."""
        plan = float(self.cfg.get("account_usd") or 0.0)
        if not units or not plan or round_size(abs(units), rules) <= 0:
            return units
        part = self.equity() / plan
        if part >= 1 - BALANCE_GAP:
            return units
        least = float((rules.get("minDealSize") or {}).get("value") or 0.0)
        return math.copysign(max(round_size(abs(units) * part, rules), least), units)

    def daily_result(self, now: datetime | None = None, eq: float | None = None) -> dict:
        """Today's result since 00:00 UTC in the account's currency, and whether the daily loss stop is reached.

        It is the equity change since the bot's first look today, saved in state/capital/day.json so restarts keep it.
        Capital.com's transaction history then corrects it: P/L and fees booked earlier today are added, and deposits
        or withdrawals since the first look are taken out. Moves of open positions before the first look aren't
        counted."""
        now = now or datetime.now(timezone.utc)
        today = now.date().isoformat()
        eq = self.equity() if eq is None else eq
        f = self.state_dir / "day.json"
        try:
            st = json.loads(f.read_text())
        except (OSError, ValueError):
            st = {}
        if st.get("day") != today:
            st = {"day": today, "start_equity": eq, "first_seen_utc": now.isoformat(timespec="seconds"), "notified": False}
            self.state_dir.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(st))
        pnl, note = eq - float(st["start_equity"]), ""
        try:
            first = datetime.fromisoformat(st["first_seen_utc"])
            for t in self.api.transactions(f"{today}T00:00:00", now.strftime("%Y-%m-%dT%H:%M:%S")):
                when, kind = tx_time(t), t.get("transactionType")
                if when is None:
                    continue
                if kind in MONEY_TX and when >= first:
                    pnl -= money_move(t)
                elif kind in TRADING_TX and when < first:
                    pnl += tx_amount(t)
        except Exception as e:                       # the history is a correction; the equity change still counts
            note = f"today's earlier P/L and transfers couldn't be read from Capital.com ({type(e).__name__})"
        # of the day's start (or more, after a deposit): a loss doesn't shrink the limit it is measured against
        limit = float(self.cfg.get("daily_loss_stop") or 0.0)
        limit = min(limit, max(ACCOUNT_SHARE["daily_loss_stop"] * max(eq, float(st["start_equity"])), 0.01))
        hit = limit > 0 and -pnl >= limit - 1e-9
        if hit and not st.get("notified"):
            st["notified"] = True
            f.write_text(json.dumps(st))
            self.alert("Capital.com: daily loss limit reached",
                       f"Today's result is {pnl:+,.2f} (limit -{limit:,.2f}: daily_loss_stop, at most a quarter of the account). "
                       "BestBot opens nothing new until 00:00 UTC; closing positions still goes through.")
        return {"pnl": pnl, "limit": limit, "hit": hit, "equity": eq, "start_equity": float(st["start_equity"]),
                "note": note}

    def loss_stop_hit(self) -> bool:
        return self.daily_result()["hit"]

    def holdings(self, epic: str):
        """(net units, [(dealId, direction, size)]) for one market, read from the account: only BestBot's own (self.own)."""
        deals, net, own = [], 0.0, self.own() if self.own else None
        self._deals[epic], self._yours = [], []
        self._book = (time.monotonic(), self.api.positions())
        for p in self._book[1]:
            if (p.get("market") or {}).get("epic") != epic:
                continue
            pos = p.get("position") or {}
            size, d = float(pos.get("size", 0.0)), pos.get("direction")
            self._deals[epic].append(pos.get("dealId"))
            if own is not None and pos.get("dealId") not in own:
                self._yours.append(d)
                continue
            net += size if d == "BUY" else -size
            deals.append((pos.get("dealId"), d, size))
        return net, deals

    def _log(self, row: dict):
        self.order_log.parent.mkdir(parents=True, exist_ok=True)
        with open(self.order_log, "a") as f:
            f.write(json.dumps({"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "server": self.api.env_name, "result_type": f"broker-{self.api.env_name}", **self.context,
                                **row}) + "\n")

    def _confirm(self, text: str, exit_only: bool) -> bool:
        if self.cfg.get("auto_trade") or (exit_only and self.cfg.get("auto_exit")):
            kind = "order" if self.cfg.get("auto_trade") else "exit"
            print(f"  {text} (automatic {kind}, as set in config/capital.json)")
            return True
        self.notify("Capital.com: your confirmation is needed", text)
        server = "REAL-MONEY" if self.api.env_name == "live" else "DEMO"
        return self.ask(f"\n  {text}\n  Type YES to send this {server} order (anything else skips): ",
                        float(self.cfg.get("confirm_timeout_s", 300)))

    def _report(self, kind: str, direction: str, size: float, epic: str, state: str, text: str) -> None:
        """With auto_trade on, each order's result goes to your phone: nobody is watching the console. "Bought" and
        "closed" are only said of a confirmed fill, and a demo order always says so."""
        if not self.cfg.get("auto_trade"):
            return
        if state != "filled":
            title = f"BestBot order {state.upper()}: {kind} {direction} {size:g} {epic}"
        elif kind == "OPEN":
            title = f"BestBot {'bought' if direction == 'BUY' else 'sold short'} {size:g} {epic}"
        else:
            title = f"BestBot closed your {'long' if direction == 'BUY' else 'short'} {size:g} {epic}"
        self.alert(f"{title} ({self.account_kind()})", text)

    def account_kind(self) -> str:
        return "real money" if self.api.env_name == "live" else "demo, not real money"

    def unsettled(self, epic: str | None = None) -> bool:
        """An order without an answer (on this market) that the account doesn't explain yet."""
        flag = self.state_dir / "UNCONFIRMED"
        if not flag.exists() or self._settle_unknown(flag):
            return False
        try:
            return epic is None or json.loads(flag.read_text())["epic"] == epic
        except (OSError, ValueError, KeyError, TypeError):
            return True

    def _open_unknown(self) -> bool:
        """The unanswered order is an opening one. It doesn't block closing: a close names one deal, so it can't double
        anything (2026-12-23)."""
        try:
            return json.loads((self.state_dir / "UNCONFIRMED").read_text())["action"] == "OPEN"
        except (ValueError, KeyError, TypeError):
            return True                                     # a damaged record, which nobody can delete on a phone
        except OSError:
            return False

    def _check(self, closing: bool = False) -> str | None:
        """Reasons that block every order, exits included; closing: those that block even an exit."""
        if self.killed():
            return "the kill switch (state/capital/KILL) is on"
        flag = self.state_dir / "UNCONFIRMED"
        if self.unsettled() and not (closing and self._open_unknown()):
            return (f"an earlier order's outcome is unknown ({flag}). Check your positions on Capital.com, then delete "
                    "that file")
        return None

    def _settle_unknown(self, flag: Path) -> bool:
        """An order without an answer (a timeout, or the app killed while sending): read the account to learn whether
        it went through, and lift the block only when that is certain (2026-12-23). It used to need a file deleted by
        hand, which nobody can do on Android, and it blocks exits too. The order itself is never sent again here."""
        try:
            st = json.loads(flag.read_text())
            epic, sent = st["epic"], datetime.fromisoformat(st["utc"])
            set(st["deals"])
        except (OSError, ValueError, KeyError, TypeError):
            return False                                    # an older file or a damaged one: the user checks
        age = (datetime.now(timezone.utc) - sent).total_seconds()
        if age < SETTLE_UNKNOWN_S:
            return False
        _, deals = self.holdings(epic)
        if st["action"] == "CLOSE":
            placed = all(d[0] != st["deal_id"] for d in deals)
        else:
            placed, deal = self._became(st)
            if placed is None and age < GIVE_UP_S:
                return False
            if placed:
                self._adopt(st, deal)
            if st.get("signal_id"):                         # placed too: this may run after target() read the positions
                self._gone.add(st["signal_id"])
                self.on_gone(st["signal_id"])
            if placed is None:                              # shortcut: the last one only, two in a day were never seen
                swap_in(self.state_dir / "LOST", st)
        what = f"{st['action']} {st['direction']} {st['size']:g} {epic}"
        if not (placed and st["action"] == "OPEN"):
            self._log({"epic": epic, "action": "RECONCILE", "order": what, "placed": placed, "order_utc": st["utc"]})
        flag.unlink(missing_ok=True)
        self.alert("BestBot: the unanswered order is settled", f"{what} " + (
            "was placed, according to your account. BestBot trades again." if placed else
            "was refused by Capital.com. BestBot trades again." if placed is False and st["action"] == "OPEN" else
            "was not placed, according to your open positions. BestBot trades again." if placed is False else
            "can't be found on your account. BestBot doesn't send it again and goes on with the next signal. Check your "
            "positions on Capital.com."))
        return True

    def _became(self, st: dict) -> tuple[bool | None, str | None]:
        """What an opening order without an answer became: (True, its deal), (False, None) when Capital.com says it was
        refused, (None, None) when unknown. By its reference when one came back. Otherwise by a position that is new,
        was created when the order was sent, and has its side, its size (or a part) and its stop-loss and take-profit
        distances: the same side and size alone could be a trade of yours (2027-01-02)."""
        if st.get("dealReference"):
            c = self.api.look_up(st["dealReference"])
            if c:
                return (True, opened_deal(c)) if c["dealStatus"] == "ACCEPTED" else (False, None)
        sent = datetime.fromisoformat(st.get("server_utc") or st["utc"])
        found = []
        for p in self._book[1]:
            pos = p.get("position") or {}
            if (p.get("market") or {}).get("epic") != st["epic"] or pos.get("dealId") in st["deals"] or \
                    pos.get("direction") != st["direction"] or float(pos.get("size", 0.0)) > st["size"] + 1e-9:
                continue
            try:
                made = datetime.fromisoformat(str(pos["createdDateUTC"]).replace("Z", "")).replace(tzinfo=timezone.utc)
                away = [(abs(float(pos["level"]) - float(pos[k])), st[d]) for k, d in
                        (("stopLevel", "stop_pts"), ("profitLevel", "tp_pts")) if st.get(d)]
            except (KeyError, TypeError, ValueError):
                continue                                    # no time, or no stop-loss where the order had one
            if MATCH_S[0] <= (made - sent).total_seconds() <= MATCH_S[1] and all(abs(a - w) <= 0.05 * w for a, w in away):
                found.append(pos["dealId"])
        return (True, found[0]) if len(found) == 1 else (None, None)

    def _adopt(self, st: dict, deal: str) -> None:
        self._log({"epic": st["epic"], "action": "RECONCILE", "order": f"OPEN {st['direction']} {st['size']:g} {st['epic']}",
                   "placed": True, "order_utc": st["utc"], "position_id": deal, "strategy": st.get("strategy"),
                   "direction": st["direction"], "size": next((d[2] for d in self.holdings(st["epic"])[1] if d[0] == deal),
                                                              st["size"])})
        self.on_settled(st["epic"], deal)

    def find_lost(self) -> None:
        """An order given up on that shows up late is BestBot's all the same: recorded, and told to you."""
        f = self.state_dir / "LOST"
        try:
            st = json.loads(f.read_text())
        except (OSError, ValueError):
            return
        if (datetime.now(timezone.utc) - datetime.fromisoformat(st["utc"])).total_seconds() > LOST_S:
            return f.unlink(missing_ok=True)
        self.holdings(st["epic"])
        placed, deal = self._became(st)
        if placed is None:
            return
        f.unlink(missing_ok=True)
        if placed:
            self._adopt(st, deal)
            self.alert("BestBot: a lost order was placed after all", f"OPEN {st['direction']} {st['size']:g} {st['epic']} is on "
                       "your account. Check it on Capital.com.")

    def close_deal(self, name: str, epic: str, deal_id: str, reason: str) -> bool:
        """Close one deal if it is still open. True when it is no longer held."""
        deal = next((d for d in self.holdings(epic)[1] if d[0] == deal_id), None)
        if deal is None:
            return True
        blocked = self._check(closing=True)
        if blocked:
            raise CapitalError(f"{epic}: can't close because {blocked}")
        try:
            rules, mid = self.rules(epic)
        except (NotTradeable, LoginRefused):
            raise
        except Exception:                                   # noqa: BLE001 (only for the record: closing needs no price)
            rules, mid = {}, None
        got = self._send(name, epic, "CLOSE", deal[1], deal[2], deal_id, float(rules.get("_lotSize") or 1.0), mid,
                         time.time(), reason)
        if got is None:
            return False
        row, c = got
        self._log(row)
        self._report("CLOSE", deal[1], deal[2], epic, row["state"], f"{outcome(row)}. Reason: {reason}")
        return c.get("dealStatus") == "ACCEPTED" and all(d[0] != deal_id for d in self.holdings(epic)[1])   # maybe a part

    def _price_wrong(self, epic: str, q: dict | None, mid: float) -> str | None:
        """The last look at Capital.com's price before an opening order: why it isn't sent, or None. Closing never
        depends on it. A price that can't be used raises: nothing was sent, so the next look may try again."""
        why = ("couldn't be read just before sending" if q is None
               else f"can't be used: the market is {q['status']}" if q["status"] not in (None, "TRADEABLE")
               else f"is {q['age_s']:.0f} s old" if q["age_s"] is not None and q["age_s"] > MAX_QUOTE_AGE_S else None)
        if why:
            raise CapitalError(f"Capital.com's {epic} price {why}: nothing is opened.")
        most = MAX_MOVE["us100"] if epic == (self.cfg.get("epics") or {}).get("us100") else MAX_MOVE_COIN
        moved = (q["bid"] + q["offer"]) / 2 / mid - 1
        if abs(moved) > most:
            return f"the price moved {moved:+.2%} since the order was sized (limit {most:.1%})"
        return None

    def quote(self, epic: str) -> dict | None:
        """Bid and offer read just before an order (None if unreadable: nothing is opened then, closing still goes)."""
        try:
            snap = self.api.market(epic).get("snapshot") or {}
            return {"bid": float(snap["bid"]), "offer": float(snap["offer"]),
                    "time": snap.get("updateTimeUTC") or snap.get("updateTime"), "status": snap.get("marketStatus"),
                    "age_s": quote_age(snap, getattr(self.api, "server_time", None))}
        except Exception:
            return None

    def _fit_risk(self, epic: str, size: float, held: float, price: float, lot: float, spread_pts: float,
                  stop_pts: float | None, rules: dict) -> tuple[float, float, str]:
        """(size within the worst-case limits, its worst-case loss, a sentence) for one opening order. The size is cut
        to fit, and is 0 when even the minimum deal doesn't fit or the worst case can't be bounded. `held` is the
        position this order adds to (0 after closing everything)."""
        cfg = self.cfg
        if stop_pts:
            limit = self.limit("max_trade_risk_usd")
            per = stop_risk_usd(1.0, lot, stop_pts, spread_pts, price, cfg)
            risk, cut = per * size, ""
            if limit > 0 and risk > limit + 1e-12:
                fit = round_size(limit / per, rules) if per > 0 else 0.0
                if fit <= 0:
                    return 0.0, risk, (f"its worst case at the stop-loss, about ${risk:,.2f} with the spread, the slippage "
                                       f"allowance and fees, is above your limit of ${limit:,.2f} (max_trade_risk_usd, "
                                       "at most 5% of the account), even at the minimum size")
                cut = f" Size cut from {size:g} to {fit:g} to stay within it."
                size, risk = fit, per * fit
            lim = f"your limit ${limit:,.2f}" if limit > 0 else "no limit set"
            return size, risk, (f"Worst case at the stop-loss: about ${risk:,.2f}, including the spread, a slippage "
                                f"allowance and fees ({lim}).{cut}")
        coin = no_stop_coin(cfg, epic)
        if coin:
            cap = self.limit("max_btc_stress_loss_usd")
            name, drop = coin
            per = stress_loss_usd(1.0, lot, price, spread_pts, cfg, drop)
            total, cut = per * (held + size), ""
            if cap > 0 and total > cap + 1e-12:
                room = cap / per - held
                fit = round_size(room, rules) if room > 0 else 0.0
                if fit <= 0:
                    return 0.0, total, (f"{name} has no stop-loss in this strategy, and a repeat of its worst day "
                                        f"(-{drop:g}%) would cost your position about ${total:,.2f}, above your limit of "
                                        f"${cap:,.2f} (max_btc_stress_loss_usd, at most half of the account)")
                cut = f" Size cut from {size:g} to {fit:g} to stay within it."
                size, total = fit, per * (held + fit)
            lim = f"your limit ${cap:,.2f}" if cap > 0 else "no limit set"
            return size, total, (f"{name[0].upper() + name[1:]} has no stop-loss in this strategy: a repeat of its worst "
                                 f"day (-{drop:g}%) would cost your {name} position about ${total:,.2f} ({lim}).{cut}")
        return 0.0, math.inf, "it has no stop-loss, so its worst case can't be checked against your limit"

    def hedging(self) -> bool:
        """Capital.com keeps opposite positions side by side. Unknown counts as no."""
        try:
            return bool(self.api.preferences().get("hedgingMode"))
        except Exception:                               # noqa: BLE001
            return False

    def leverages(self) -> dict:
        """The leverage set on the account per kind of market, read once a day."""
        day = datetime.now(timezone.utc).date()
        if self._leverages[0] != day:
            try:
                lev = self.api.preferences().get("leverages") or {}
                self._leverages = (day, {k: (v or {}).get("current") for k, v in lev.items()})
            except Exception:                           # noqa: BLE001 (shown as unknown; the margin below still counts)
                return {}
        return self._leverages[1]

    def before_order(self, epic: str, size: float, held: float, price: float, lot: float, risk: float,
                     rules: dict, closing: float = 0.0) -> tuple[dict, str | None]:
        """(everything an opening order commits, why it isn't sent or None). Uses what was already read, except the
        account when no loss limit read it. closing: units this same order closes first; their margin is free by then
        (without it, making a position smaller on a full account closed all of it and opened nothing, 2026-12-24).
        An account smaller than planned trades on its leverage while the margin fits (2026-12-25, your decision; until
        then nothing opened below 80% of account_usd)."""
        if not self.account:
            self.equity()
        eq, usd = self.account["equity"], size * lot * price
        key = next((k for k, e in (self.cfg.get("epics") or {}).items() if e == epic), None)
        kind = {"us100": "INDICES", "QQQ": "SHARES"}.get(key, "CRYPTOCURRENCIES")
        lev = self.leverages().get(kind)                # the account's own; the market's margin is only a default
        pct = 100 / lev if lev else rules.get("_margin_pct")
        out = {"market": epic, "balance": round(eq, 2), "currency": self.account.get("currency"),
               "configured_balance": self.cfg.get("account_usd"), "leverage_on_account": lev,
               "notional": round(usd, 2), "margin": round(usd * pct / 100, 2) if pct else None,
               "available": self.account.get("available"), "max_loss": round(risk, 2),
               "exposure_after": round(self._other_usd(epic) + held * lot * price + usd, 2)}
        free = out["available"]
        room = float(free or 0.0) + closing * lot * price * (pct or 0.0) / 100
        if out["margin"] is not None and free is not None and out["margin"] > room:
            return out, f"the margin, {out['margin']:,.2f}, is more than the {room:,.2f} available"
        return out, None

    @staticmethod
    def before_text(b: dict) -> str:
        show = lambda v: "unknown" if v is None else f"{v:,.2f}"
        plan = b["configured_balance"]
        off = f", BestBot plans with {show(plan)}" if plan and abs(b["balance"] - plan) > BALANCE_GAP * plan else ""
        return (f"Account {show(b['balance'])} {b['currency'] or ''}{off}; {b['market']} at "
                f"{b['leverage_on_account'] or 'unknown'}:1, position {show(b['notional'])}, margin {show(b['margin'])}, "
                f"largest planned loss {show(b['max_loss'])}, all positions together {show(b['exposure_after'])}.")

    # -- actions
    def target(self, name: str, epic: str, target_units: float, price: float, rules: dict, reason: str,
               stop_frac: float | None = None, profit_frac: float | None = None) -> list:
        """Move one market to target_units (signed: + long, - short). Increases on the same side buy only the
        difference; reductions, flips and exits close whole deals, then open the target. stop_frac (a fraction of
        the price, e.g. 0.012 for 1.2%) attaches a stop-loss, resting at the broker, to each position it opens.

        Before asking: the daily loss stop removes orders that add risk, and the worst-case limits cut or remove
        opening orders. After each fill: the execution record, and the stop-loss read back from the position."""
        decided = time.time()
        net, deals = self.holdings(epic)
        yours, before = self._yours, self._deals[epic]
        mid = price
        lot = float(rules.get("_lotSize") or 1.0)
        unit_usd = price * lot
        cap_units = float(self.cfg["max_order_usd"]) / unit_usd
        want = math.copysign(min(abs(target_units), cap_units), target_units) if target_units else 0.0
        want = self.fitted(want, rules)
        if want and net and round_size(abs(want), rules) <= 0:
            want = 0.0      # below one step: no position. The $5 band alone kept a $4.57 step forever (2026-12-15)
        same_side = (want > 0 and net > 0) or (want < 0 and net < 0)
        # two opposite deals of one size are 0 together, and both must be closed (2027-01-02: they stayed open)
        if (same_side or (want == 0 and not deals)) and \
                abs(abs(want) - abs(net)) * unit_usd < float(self.cfg["rebalance_min_usd"]):
            return []
        if same_side and abs(round_size(abs(want), rules) - abs(net)) < 1e-9:
            return []       # already held: with a $0 band the same order again closed the deal and opened it anew (2026-12-23)
        room_units = max(float(self.cfg["max_total_usd"]) - self._other_usd(epic), 0.0) / unit_usd
        if same_side and abs(want) > abs(net):
            steps = [("OPEN", "BUY" if want > 0 else "SELL",
                      round_size(min(abs(want) - abs(net), room_units - abs(net)), rules), None)]
        else:
            steps = [("CLOSE", d, s, did) for did, d, s in deals]
            if want != 0:
                steps.append(("OPEN", "BUY" if want > 0 else "SELL", round_size(min(abs(want), room_units), rules), None))
        steps = [s for s in steps if s[0] == "CLOSE" or s[2] > 0]
        if not steps:
            print(f"  {name}: the target is below Capital.com's minimum deal size for {epic} within your limits; no order.")
            return []
        blocked = self._check()
        if blocked:
            if self._check(closing=True) is None:
                steps = [s for s in steps if s[0] == "CLOSE"]
            else:
                steps = []
            print(f"  {name}: no {'new position' if steps else 'order'} because {blocked}.")
            if not steps:
                return []
        elif self.context.get("signal_id") in self._gone:       # settled a moment ago, in the check above
            print(f"  {name}: this signal's order had no answer at first, and it is never sent twice.")
            steps = [s for s in steps if s[0] == "CLOSE"]
            if not steps:
                return []
        if any(s[0] == "OPEN" and any(d != s[1] for d in yours) for s in steps) and not self.hedging():
            print(f"  {name}: no new position: you hold the opposite {epic} trade, and without hedging mode on Capital.com "
                  "this order would close yours.")
            steps = [s for s in steps if s[0] == "CLOSE"]
            if not steps:
                return []
        closes = any(s[0] == "CLOSE" for s in steps)
        held = 0.0 if closes else abs(net)

        def adds_risk(s) -> bool:
            """An opening order adds risk unless it only reopens the smaller remainder of a position it just closed."""
            remainder = closes and net != 0 and (s[1] == "BUY") == (net > 0) and s[2] <= abs(net) + 1e-12
            return s[0] == "OPEN" and not remainder

        notes = []
        if any(adds_risk(s) for s in steps) and PORTFOLIO_HALT.exists():
            print(f"  {name}: no new position: the portfolio halt is on ({PORTFOLIO_HALT}). Exits still go through; "
                  "delete that file to resume.")
            steps = [s for s in steps if not adds_risk(s)]
        age = rules.get("_quote_age_s")
        if any(s[0] == "OPEN" for s in steps) and age is not None and age > MAX_QUOTE_AGE_S:
            why = f"Capital.com's {epic} price is {age:.0f} s old (limit {MAX_QUOTE_AGE_S:g} s)"
            steps = [s for s in steps if s[0] == "CLOSE"]
            if not steps:
                raise CapitalError(f"{why}: nothing is opened on it.")      # the phone looks again
            print(f"  {name}: no new position: {why}. Exits still go through.")
        if any(adds_risk(s) for s in steps):
            day = self.daily_result(eq=self.account["equity"] if time.monotonic() - self._account_at < FRESH_S else None)
            if day["hit"]:
                print(f"  {name}: no new position: the daily loss limit is reached (today {day['pnl']:+,.2f}, limit "
                      f"-{day['limit']:,.2f}), so nothing adds risk until 00:00 UTC. Exits still go through.")
                steps = [s for s in steps if not adds_risk(s)]
            elif day["limit"] > 0:
                notes.append(f"Today so far: {day['pnl']:+,.2f} (daily loss limit -{day['limit']:,.2f}).")
        if any(adds_risk(s) for s in steps):
            why = self.guard()
            if why:
                print(f"  {name}: no new position: {why}. Exits still go through.")
                steps = [s for s in steps if not adds_risk(s)]
        opening = any(s[0] == "OPEN" for s in steps)
        spread_pts = max(float(rules.get("_offer") or 0.0) - float(rules.get("_bid") or 0.0), 0.0)
        stop_pts, widened = stop_distance(stop_frac, mid, rules) if stop_frac and opening else (None, False)
        tp_pts, tp_widened = stop_distance(profit_frac, mid, rules) if profit_frac and opening else (None, False)
        risk_of, before_of, checked = {}, {}, []
        for s in steps:
            if s[0] != "OPEN":
                checked.append(s)
                continue
            size, risk, text = self._fit_risk(epic, s[2], held, mid, lot, spread_pts, stop_pts, rules)
            if size <= 0:
                print(f"  {name}: no new position: {text}.")
                continue
            before, why = self.before_order(epic, size, held, mid, lot, risk, rules,
                                            abs(net) if closes else 0.0)
            if why:
                self._log({"strategy": name, "epic": epic, "before_order": before, "skipped": [why]})
                print(f"  {name}: no new position: {why}.")
                continue
            notes.append(self.before_text(before))
            risk_of[len(checked)], before_of[len(checked)] = risk, before
            checked.append((s[0], s[1], size, None))
            notes.append(text)
        steps = checked
        if not steps:
            return []
        adds = any(s[0] == "OPEN" for s in steps)
        stop_txt = (f" with a stop-loss {stop_pts:g} points ({stop_pts / mid:.2%}) from the fill"
                    f"{', widened to the market minimum' if widened else ''}") if stop_pts and adds else ""
        if tp_pts and adds:
            stop_txt += (f"{' and' if stop_txt else ' with'} a take-profit {tp_pts:g} points ({tp_pts / mid:.2%}) from "
                         f"the fill{', widened to the market minimum' if tp_widened else ''}")
        lines = [f"close {d} {s:g} ({did})" for _, d, s, did in steps if _ == "CLOSE"]
        lines += [f"open {d} {s:g} {epic} (about ${s * unit_usd:,.2f}){stop_txt}" for k, d, s, _x in steps
                  if k == "OPEN"]
        text = f"{name} on {epic}: {'; then '.join(lines)}. Reason: {reason}" + (" " + " ".join(notes) if notes else "")
        if not self._confirm(text, exit_only=not adds):
            self._log({"strategy": name, "epic": epic, "skipped": lines, "reason": reason})
            return []
        done = []
        for i, (kind, direction, size, deal_id) in enumerate(steps):
            got = self._send(name, epic, kind, direction, size, deal_id, lot, mid, decided, reason,
                             stop_pts if kind == "OPEN" else None, tp_pts if kind == "OPEN" else None)
            if got is None:
                break
            row, c = got
            if i in risk_of and math.isfinite(risk_of[i]):
                row["risk_usd"] = round(risk_of[i], 4)
            if i in before_of:
                row["before_order"] = before_of[i]
            accepted = c.get("dealStatus") == "ACCEPTED"
            check = self._verify_stop(c, direction, size, lot, stop_pts, mid, tp_pts) if kind == "OPEN" and accepted and stop_pts \
                else None
            if check:
                row.update(check)
            self._log(row)
            done.append(row)
            msg = f"  {kind} {direction} {size:g} {epic}: {outcome(row)}"
            if "slippage_pts" in row:
                msg += f" (slippage {row['slippage_pts']:+g} points, {row['latency_ms']} ms)"
            if check:
                msg += {"ok": f", stop-loss at {check.get('stopLevel')} (worst case about "
                              f"${check.get('risk_usd_actual', 0):,.2f})",
                        "missing": ". Capital.com shows NO stop-loss on it",
                        "over the limit": f", stop-loss at {check.get('stopLevel')}: worst case about "
                                          f"${check.get('risk_usd_actual', 0):,.2f}, ABOVE your limit",
                        }.get(check["stop_check"], f". {check.get('stop_note', 'The stop-loss could not be read back')}: "
                                                   f"check in the app that it shows near {check.get('stopLevel_expected')}")
            if check and check.get("tp_check") in ("missing", "differs", "unread"):
                tp_msg = {"missing": "Capital.com shows NO take-profit on it",
                          "differs": f"its take-profit is at {check.get('profitLevel')}",
                          "unread": "the take-profit couldn't be read back"}[check["tp_check"]]
                msg += (f"; {tp_msg}: set it in the app near {check.get('profitLevel_expected')}"
                        if check["tp_check"] != "unread" else f"; {tp_msg}: check it shows near "
                        f"{check.get('profitLevel_expected')}")
                if check["tp_check"] != "unread":
                    self.alert(f"{name}: take-profit {check['tp_check']}", f"{epic} {direction} {size:g}: {tp_msg}. "
                               f"Set it in the Capital.com app near {check.get('profitLevel_expected')}.")
            print(msg)
            self._report(kind, direction, size, epic, row["state"], f"{msg.strip()}. Reason: {reason}")
            if kind == "OPEN" and accepted:
                self._recent[epic] = (time.monotonic(), name, row, before)
                if self._undo_double(epic):
                    break
            if not accepted:
                print("  The order was not accepted; stopping here. Check Capital.com.")
                break
            if check and check["stop_check"] in ("missing", "over the limit"):
                self._offer_close(name, epic, check, row, lot, mid)
        return done

    def recheck_doubles(self) -> None:
        """Every look for DOUBLE_WATCH_S after a fill: the broker can show the other device's fill seconds late.
        shortcut: kept in memory, so an app restarted within that time doesn't look; save it if that ever happens."""
        for epic, (t, *_) in list(self._recent.items()):
            if self._undo_double(epic) or time.monotonic() - t > DOUBLE_WATCH_S:
                self._recent.pop(epic, None)

    def _undo_double(self, epic: str) -> bool:
        """The PC and the phone can decide in the same second, both before either order shows on the account. After its
        own fill each looks again, and the one that filled last closes its own deal, so one position is left."""
        _, name, row, before = self._recent[epic]
        mine = row.get("position_id")
        try:
            new = {(p.get("position") or {}).get("dealId"): p["position"] for p in self.api.positions()
                   if (p.get("market") or {}).get("epic") == epic and p["position"].get("direction") == row["direction"]
                   and p["position"].get("dealId") not in before}
        except Exception as e:
            print(f"  {name}: couldn't check whether another device opened the same position ({type(e).__name__}).")
            return False
        when = lambda d: (str(new[d].get("createdDateUTC") or new[d].get("createdDate") or ""), str(d))
        if mine not in new or len(new) < 2 or max(new, key=when) != mine:
            return False
        self._recent.pop(epic)                          # decided once, whatever the answer below
        why = "another device opened the same position at the same moment"
        if not self._confirm(f"{name} on {epic}: {why}. Close this second one", exit_only=True):
            return False
        try:
            closed = self.close_deal(name, epic, mine, why)
        except Exception as e:
            closed = False
            print(f"  {name}: {type(e).__name__}: {e}")
        if not closed:
            self.alert(f"BestBot: {epic} may be open twice ({self.account_kind()})", f"{name}: {why}, and closing the "
                       "second one didn't work. Close one of them in the Capital.com app.")
        return True

    def _send(self, name: str, epic: str, kind: str, direction: str, size: float, deal_id, lot: float, mid: float,
              decided: float, reason: str, stop_pts=None, tp_pts=None):
        """One order and its execution record: (row, confirmation), or None when the outcome is unknown. Then every
        order is blocked until the user checks."""
        side = direction if kind == "OPEN" else ("SELL" if direction == "BUY" else "BUY")
        q = self.quote(epic) or (self.quote(epic) if kind == "OPEN" else None)      # one lost answer isn't the end
        why = self._price_wrong(epic, q, mid) if kind == "OPEN" else None
        if why:
            self._log({"strategy": name, "epic": epic, "action": kind, "direction": direction, "size": size,
                       "state": "not sent", "skipped": [why], "mid": mid, "quote": q})
            print(f"  {name}: no new position: {why}.")
            self.alert(f"BestBot didn't open {epic} ({self.account_kind()})", f"Nothing was sent: {why}.")
            return None
        flag, order = self.state_dir / "UNCONFIRMED", {
            "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "strategy": name, "epic": epic,
            "action": kind, "direction": direction, "size": size, "deal_id": deal_id, "stop_pts": stop_pts, "tp_pts": tp_pts,
            "deals": self._deals.get(epic, []), "signal_id": self.context.get("signal_id")}
        server = getattr(self.api, "server_time", None)     # positions carry Capital.com's time, not this device's
        if server:
            order["server_utc"] = server.isoformat()
        self.state_dir.mkdir(parents=True, exist_ok=True)
        # an opening order still unanswered: its record stays, and this close needs none. It names one deal, so the next
        # look simply sees whether that deal is still there and closes it again (2026-12-25: it left a file nothing read)
        alone = not (kind == "CLOSE" and flag.exists())
        if alone:
            swap_in(flag, order)                        # before sending: the app can be killed while it waits
        self._book, self._account_at = (-math.inf, []), -math.inf       # after an order both are read anew
        sent, t0 = time.time(), time.perf_counter()
        try:
            c = (self.api.close_position(deal_id) if kind == "CLOSE"
                 else self.api.open_position(epic, direction, size, stop_distance=stop_pts, profit_distance=tp_pts))
        except OrderRefused as e:                     # no order exists: nothing to look up, nothing stays blocked
            if alone:
                flag.unlink(missing_ok=True)
            self._log({"strategy": name, "epic": epic, "action": kind, "direction": direction, "size": size,
                       "state": "refused", "error": str(e)})
            print(f"  {kind} {epic}: refused before it became an order ({e}).")
            if e.again:                                 # the caller's next look sends it, within the signal's age limit
                raise
            self.alert(f"BestBot order REFUSED: {kind} {direction} {size:g} {epic} ({self.account_kind()})",
                       f"Capital.com did not take the order, so nothing was traded: {e}")
            return None
        except Exception as e:                        # outcome unknown: block every order until the user checks
            self._log({"strategy": name, "epic": epic, "action": kind, "direction": direction, "size": size,
                       "state": "unknown", "error": f"{type(e).__name__}: {e}"})
            if not alone:
                print(f"  {kind} {epic}: outcome unknown ({e}). The next look checks whether it is still open.")
                self.alert("BestBot: close not confirmed", f"{kind} {direction} {size:g} {epic}: {type(e).__name__}. "
                           "BestBot looks again and closes it if it is still open. Check it on Capital.com too.")
                return None
            swap_in(flag, {**order, "error": f"{type(e).__name__}: {e}", "dealReference": getattr(e, "reference", None)})
            print(f"  {kind} {epic}: outcome unknown ({e}). All orders are blocked until the account shows what happened "
                  f"(BestBot looks after {SETTLE_UNKNOWN_S:.0f} s), or you delete {flag}.")
            self.alert("BestBot: order outcome unknown", f"{kind} {direction} {size:g} {epic}: {type(e).__name__}. "
                       f"{'Nothing new is opened' if kind == 'OPEN' else 'Every order is blocked'} until your account shows "
                       f"what happened{f', for {GIVE_UP_S / 60:.0f} minutes at most' if kind == 'OPEN' else ''}. Check "
                       "your positions on Capital.com too.")
            return None
        if alone:
            flag.unlink(missing_ok=True)
        ms = (time.perf_counter() - t0) * 1000.0
        row = {"strategy": name, "epic": epic, "action": kind, "direction": direction, "size": size,
               "dealReference": c.get("dealReference"), "dealStatus": c.get("dealStatus"), "dealId": c.get("dealId"),
               "state": order_state(c, size), "filled_size": c.get("size"),
               **({"reject_reason": c.get("rejectReason") or c.get("reason")}
                  if c.get("rejectReason") or c.get("reason") else {}),
               "level": c.get("level"), "mid": mid, "reason": reason, "broker_time": c.get("date"),
               **({"position_id": opened_deal(c)} if kind == "OPEN" else {"position_id": deal_id}),
               **execution_fields(side, q, c.get("level"), size, lot, mid, decided, sent, ms),
               **({"stopDistance": stop_pts} if stop_pts else {}), **({"profitDistance": tp_pts} if tp_pts else {})}
        return row, c

    def _verify_stop(self, c: dict, direction: str, size: float, lot: float, stop_pts: float, mid: float,
                     tp_pts: float | None = None) -> dict:
        """Reads back the stop-loss resting on a new position and checks its worst case against the limit; with
        tp_pts, also the take-profit (2026-12-14): "ok", "missing", "differs" (more than 5% of its distance away) or
        "unread". The confirmation doesn't carry these levels, so the position itself is read."""
        deal = opened_deal(c)
        sign = 1.0 if direction == "BUY" else -1.0
        fill = float(c.get("level") or mid)
        out = {"position_id": deal}
        try:
            pos = (self.api.position(deal) or {}).get("position") or {}
        except Exception as e:
            return {**out, "stop_check": "unread", "stop_note": f"The position couldn't be read back ({type(e).__name__})",
                    "stopLevel_expected": round(fill - sign * stop_pts, 8)}
        fill = float(pos.get("level") or fill)
        if "stopLevel" not in pos:
            return {**out, "stop_check": "unread", "stop_note": "Capital.com didn't report the stop level",
                    "stopLevel_expected": round(fill - sign * stop_pts, 8)}
        if pos.get("stopLevel") is None:
            return {**out, "stop_check": "missing"}
        stop = float(pos["stopLevel"])
        risk = stop_risk_usd(size, lot, max((fill - stop) * sign, 0.0), 0.0, fill, self.cfg)
        limit = float(self.cfg.get("max_trade_risk_usd") or 0.0)
        res = {**out, "stopLevel": stop, "risk_usd_actual": round(risk, 4),
               "stop_check": "over the limit" if limit > 0 and risk > limit + 1e-9 else "ok"}
        if pos.get("profitLevel") is not None:
            res["profitLevel"] = pos.get("profitLevel")
        if tp_pts:
            res["profitLevel_expected"] = round(fill + sign * tp_pts, 8)
            got = pos.get("profitLevel")
            res["tp_check"] = ("unread" if "profitLevel" not in pos else "missing" if got is None else
                               "ok" if abs(float(got) - res["profitLevel_expected"]) <= 0.05 * tp_pts else "differs")
        return res

    def _offer_close(self, name: str, epic: str, check: dict, row: dict, lot: float, mid: float) -> None:
        """A new position without its stop-loss, or above the limit: warn, then offer to close it (an exit: automatic
        only with auto_exit)."""
        if check["stop_check"] == "missing":
            why = "Capital.com shows NO stop-loss on it"
        else:
            why = (f"its worst case at the stop-loss actually set ({check['stopLevel']}) is about "
                   f"${check['risk_usd_actual']:,.2f}, above your limit of ${float(self.cfg['max_trade_risk_usd']):,.2f}")
        self.alert("Capital.com: check your new position", f"{name} on {epic}: {why}.")
        deal = check.get("position_id") or row.get("dealId")
        if not deal or not self._confirm(f"{name} on {epic}: {why}. Close this position now", exit_only=True):
            print("  Left open: set or tighten its stop-loss in the Capital.com app.")
            return
        got = self._send(name, epic, "CLOSE", row["direction"], row["size"], deal, lot, mid, time.time(),
                         f"risk check after the fill: {why}")
        if got is not None:
            r2, c2 = got
            self._log(r2)
            print(f"  CLOSE {row['direction']} {row['size']:g} {epic}: {outcome(r2)}")
            self._report("CLOSE", row["direction"], row["size"], epic, r2["state"], f"{outcome(r2)}, because {why}.")

    def _other_usd(self, epic: str) -> float:
        """Value of the positions held in other markets, and of yours in this one, each at its own price."""
        tot, own = 0.0, self.own() if self.own else None
        for p in self._book[1] if time.monotonic() - self._book[0] < FRESH_S else self.api.positions():
            m, pos = p.get("market") or {}, p.get("position") or {}
            if not m.get("epic") or (m.get("epic") == epic and (own is None or pos.get("dealId") in own)):
                continue
            mid = (float(m.get("bid") or 0.0) + float(m.get("offer") or 0.0)) / 2
            tot += float(pos.get("size", 0.0)) * mid * float(m.get("lotSize") or 1.0)
        return tot

    def rules(self, epic: str) -> tuple[dict, float]:
        """Dealing rules and the current mid price of a market."""
        m = self.api.market(epic)
        rules = dict(m.get("dealingRules") or {})
        ins = m.get("instrument") or {}
        rules["_lotSize"] = ins.get("lotSize") or 1.0
        if ins.get("marginFactor") and ins.get("marginFactorUnit", "PERCENTAGE") == "PERCENTAGE":
            rules["_margin_pct"] = float(ins["marginFactor"])
        snap = m.get("snapshot") or {}
        rules["_decimals"] = snap.get("decimalPlacesFactor")          # price decimals (used to round stop distances)
        bid, offer = snap.get("bid"), snap.get("offer")
        if bid is None or offer is None or snap.get("marketStatus") != "TRADEABLE":
            raise NotTradeable(f"{epic} is not tradeable right now.")
        rules["_bid"], rules["_offer"] = float(bid), float(offer)       # the spread counts in the worst-case loss
        rules["_quote_age_s"] = quote_age(snap, getattr(self.api, "server_time", None))
        return rules, (float(bid) + float(offer)) / 2


def position_risk(pos: dict, market: dict, cfg: dict) -> tuple[float | None, str]:
    """Worst case of an open position (yours or the bot's): at its stop-loss from the entry, or, for bitcoin without a
    stop, a repeat of its worst day. (amount in dollars or None, a sentence)."""
    size, lot = float(pos.get("size") or 0.0), float(market.get("lotSize") or 1.0)
    level, sign = float(pos.get("level") or 0.0), (1.0 if pos.get("direction") == "BUY" else -1.0)
    bid, offer = float(market.get("bid") or 0.0), float(market.get("offer") or 0.0)
    if pos.get("stopLevel") is not None:
        limit = float(cfg.get("max_trade_risk_usd") or 0.0)
        risk = stop_risk_usd(size, lot, max((level - float(pos["stopLevel"])) * sign, 0.0), 0.0, level, cfg)
        over = " ABOVE YOUR LIMIT" if limit > 0 and risk > limit + 1e-9 else ""
        return risk, (f"worst case at its stop-loss ({pos['stopLevel']}): about ${risk:,.2f} from the entry "
                      f"(limit ${limit:,.2f}){over}")
    coin = no_stop_coin(cfg, market.get("epic"))
    if coin:
        cap = float(cfg.get("max_btc_stress_loss_usd") or 0.0)
        risk = stress_loss_usd(size, lot, (bid + offer) / 2, max(offer - bid, 0.0), cfg, coin[1])
        over = " ABOVE YOUR LIMIT" if cap > 0 and risk > cap + 1e-9 else ""
        return risk, (f"no stop-loss (the trend rule exits by itself): a repeat of {coin[0]}'s worst day "
                      f"(-{coin[1]:g}%) would cost about ${risk:,.2f} "
                      f"(limit ${cap:,.2f}){over}")
    if "stopLevel" not in pos:
        return None, "its stop-loss isn't reported by Capital.com: check it in the app"
    return None, "NO STOP-LOSS on this position"


def check_account(api: CapitalCom) -> list[str]:
    """Read-only warnings about account settings (the bot never changes them)."""
    notes = []
    try:
        pref = api.preferences()
        lev = pref.get("leverages", {})
        crypto = (lev.get("CRYPTOCURRENCIES") or {}).get("current")
        if crypto not in (None, 1):
            notes.append(f"Crypto leverage is {crypto}:1 in your account. Bitcoin positions held overnight pay the overnight "
                         "fee unless it is 1:1 (change it yourself in Capital.com; the bot never does).")
        if pref.get("hedgingMode"):
            notes.append("Hedging mode is on. The bot only closes whole deals and opens new ones, so it still works.")
    except CapitalError as e:
        notes.append(f"Could not read account settings: {e}")
    return notes


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--status", action="store_true", help="accounts, settings and open positions (no orders)")
    g.add_argument("--find", metavar="NAME", help="search markets by name (shows epics and dealing rules)")
    g.add_argument("--ready", action="store_true", help="checks everything an order needs (no orders)")
    g.add_argument("--test-order", metavar="MARKET", choices=("us100", "bitcoin"),
                   help="open the smallest position after your typed YES, measure it, close it")
    ap.add_argument("--i-understand-live-risk", action="store_true", dest="live_flag")
    a = ap.parse_args(argv)
    cfg = load_config()
    if a.ready or a.test_order:
        from bot import live_ready
        return live_ready.main(cfg, a.live_flag, a.test_order)
    api = CapitalCom(environment(cfg, a.live_flag))
    api.login()
    print(f"Connected to the Capital.com {api.env_name.upper()} server. No order is placed by this command.")
    if a.find:
        for m in api.search(a.find)[:15]:
            d = api.market(m["epic"]).get("dealingRules", {})
            print(f"  {m['epic']:16s} {m.get('instrumentName', '')[:40]:40s} min size {(d.get('minDealSize') or {}).get('value')}"
                  f", step {(d.get('minSizeIncrement') or {}).get('value')}, status {m.get('marketStatus')}")
        print('Put the right epics in config/capital.json under "epics".')
        return
    for acc in api.accounts():
        bal = acc.get("balance", {})
        print(f"  account {acc.get('accountName')} ({acc.get('currency')}){' [preferred]' if acc.get('preferred') else ''}: "
              f"balance {bal.get('balance')}, available {bal.get('available')}, P/L {bal.get('profitLoss')}")
        if acc.get("preferred") and acc.get("currency") not in (None, "USD") and not float(cfg.get("fx_fee_pct") or 0):
            print(f"  NOTE: your account is in {acc.get('currency')} and both markets are priced in dollars. If "
                  "Capital.com charges you a currency-conversion fee, put it in fx_fee_pct (config/capital.json) so "
                  "the worst-case checks include it.")
    for n in check_account(api):
        print("  NOTE:", n)
    pos = api.positions()
    print(f"  open positions: {len(pos)}")
    for p in pos:
        q, m = p.get("position", {}), p.get("market", {})
        print(f"    {m.get('epic')} {q.get('direction')} {q.get('size')} at {q.get('level')} (P/L {q.get('upl')})")
        print(f"      {position_risk(q, m, cfg)[1]}")
    day = Executor(api, cfg).daily_result()
    if day["limit"] > 0:
        print(f"  today (since 00:00 UTC): {day['pnl']:+,.2f}; daily loss limit -{day['limit']:,.2f}"
              f"{' (REACHED: no new positions today)' if day['hit'] else ''}{'; ' + day['note'] if day['note'] else ''}")


if __name__ == "__main__":
    main()
