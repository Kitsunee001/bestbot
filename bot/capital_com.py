"""Capital.com connector (2026-12-06, user request: trade the alert strategies with real money on their own account).

API reference: https://open-api.capital.com/ (sessions, positions, confirms, markets, accounts; limits of 10 requests
per second, 1 position request per 0.1 s, 1 session request per second; sessions last 10 minutes after the last use).

SAFETY: nothing here trades on its own.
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

  python -m bot.capital_com --status                 # connect, show accounts, settings and open positions (no orders)
  python -m bot.capital_com --find "US Tech 100"     # find the epic of a market and its dealing rules
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from bot.brokers import LIVE_ENV_VALUE, LIVE_ENV_VAR

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "capital.json"
STATE = ROOT / "state" / "capital"
ORDER_LOG = ROOT / "logs" / "capital" / "orders.jsonl"
URLS = {"live": "https://api-capital.backend-capital.com", "demo": "https://demo-api-capital.backend-capital.com"}
CRED_ENV = ("CAPITAL_API_KEY", "CAPITAL_IDENTIFIER", "CAPITAL_API_PASSWORD")
DEFAULTS = {"mode": "demo", "epics": {"bitcoin": "", "us100": ""}, "max_order_usd": 25.0, "max_total_usd": 50.0,
            "daily_loss_stop": 5.0, "rebalance_min_usd": 5.0, "confirm_timeout_s": 300, "auto_exit": False,
            "us100_stop_sigma": 0}


class CapitalError(RuntimeError):
    pass


class LiveNotAuthorized(RuntimeError):
    pass


def load_config(path: Path = CONFIG) -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    if path.exists():
        user = json.loads(path.read_text())
        cfg.update({k: v for k, v in user.items() if k != "epics"})
        cfg["epics"].update(user.get("epics", {}))
    return cfg


def environment(cfg: dict, cli_live_flag: bool, env=os.environ) -> str:
    """'demo', or 'live' only when all three switches are on."""
    mode = cfg.get("mode", "demo")
    if mode == "demo":
        return "demo"
    if mode != "live":
        raise LiveNotAuthorized(f'config mode must be "demo" or "live", not {mode!r}')
    missing = [name for name, ok in (("the CLI flag --i-understand-live-risk", cli_live_flag),
                                     (f"{LIVE_ENV_VAR}={LIVE_ENV_VALUE}", env.get(LIVE_ENV_VAR) == LIVE_ENV_VALUE)) if not ok]
    if missing:
        raise LiveNotAuthorized("Real-money mode needs all three switches; missing: " + " and ".join(missing))
    return "live"


# =============================================================================== API client
class CapitalCom:
    """Thin REST client. Credentials are read from the environment at login and kept only in memory."""

    MIN_GAP = 0.11                      # seconds between requests (limits: 10/s overall, 1 position request / 0.1 s)
    IDLE = 540                          # re-login after 9 minutes without a request (sessions last 10)

    def __init__(self, env_name: str, env=os.environ, session: requests.Session | None = None):
        if env_name not in URLS:
            raise ValueError("env_name must be 'demo' or 'live'")
        self.env_name, self.base = env_name, URLS[env_name]
        self._env = env
        self.http = session or requests.Session()
        self._tokens: dict | None = None
        self._last = 0.0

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
        gap = time.time() - self._last
        if gap < self.MIN_GAP:
            time.sleep(self.MIN_GAP - gap)

    def login(self):
        key, ident, pwd = self._creds()
        self._wait()
        r = self.http.post(self.base + "/api/v1/session", headers={"X-CAP-API-KEY": key, "Content-Type": "application/json"},
                           json={"identifier": ident, "password": pwd, "encryptedPassword": False}, timeout=20)
        self._last = time.time()
        if r.status_code != 200:
            raise CapitalError(f"Login failed on the {self.env_name} server (HTTP {r.status_code}). Check the API key, "
                               "its custom password and the login in your environment variables.")
        cst, sec = r.headers.get("CST"), r.headers.get("X-SECURITY-TOKEN")
        if not cst or not sec:
            raise CapitalError("Login answer had no session tokens.")
        self._tokens = {"CST": cst, "X-SECURITY-TOKEN": sec}
        return r.json()

    def request(self, method: str, path: str, retry: bool = True, **kw):
        if self._tokens is None or time.time() - self._last > self.IDLE:
            self.login()
        self._wait()
        headers = {**self._tokens, "Content-Type": "application/json"}
        r = self.http.request(method, self.base + path, headers=headers, timeout=20, **kw)
        self._last = time.time()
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
        ref = self.request("POST", "/api/v1/positions", json=body)
        return self.confirm(ref.get("dealReference", ""))

    def close_position(self, deal_id: str) -> dict:
        ref = self.request("DELETE", f"/api/v1/positions/{deal_id}")
        return self.confirm(ref.get("dealReference", ""))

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


class Executor:
    """Turns strategy targets into confirmed orders on the user's account, inside the configured limits."""

    def __init__(self, api: CapitalCom, cfg: dict, ask=ask_yes, notify=None, state_dir: Path = STATE,
                 order_log: Path = ORDER_LOG):
        self.api, self.cfg, self.ask, self.notify = api, cfg, ask, notify or (lambda t, b: None)
        self.state_dir, self.order_log = state_dir, order_log
        self.day, self.start_equity = None, None

    # -- guards
    def killed(self) -> bool:
        return (self.state_dir / "KILL").exists()

    def equity(self) -> float:
        accs = self.api.accounts()
        acc = next((a for a in accs if a.get("preferred")), accs[0] if accs else None)
        if acc is None:
            raise CapitalError("No account found.")
        bal = acc.get("balance", {})
        return float(bal.get("balance", 0.0)) + float(bal.get("profitLoss", 0.0))

    def loss_stop_hit(self) -> bool:
        today = datetime.now(timezone.utc).date()
        eq = self.equity()
        if self.day != today:
            self.day, self.start_equity = today, eq
        return self.start_equity - eq > float(self.cfg["daily_loss_stop"])

    def holdings(self, epic: str):
        """(net units, [(dealId, direction, size)]) for one market, read from the account."""
        deals, net = [], 0.0
        for p in self.api.positions():
            if (p.get("market") or {}).get("epic") != epic:
                continue
            pos = p.get("position") or {}
            size, d = float(pos.get("size", 0.0)), pos.get("direction")
            net += size if d == "BUY" else -size
            deals.append((pos.get("dealId"), d, size))
        return net, deals

    def _log(self, row: dict):
        self.order_log.parent.mkdir(parents=True, exist_ok=True)
        with open(self.order_log, "a") as f:
            f.write(json.dumps({"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "server": self.api.env_name, **row}) + "\n")

    def _confirm(self, text: str, exit_only: bool) -> bool:
        if exit_only and self.cfg.get("auto_exit"):
            print(f"  {text} (automatic exit, as set in config/capital.json)")
            return True
        self.notify("Capital.com: your confirmation is needed", text)
        server = "REAL-MONEY" if self.api.env_name == "live" else "DEMO"
        return self.ask(f"\n  {text}\n  Type YES to send this {server} order (anything else skips): ",
                        float(self.cfg.get("confirm_timeout_s", 300)))

    def _check(self, add_usd: float) -> str | None:
        if self.killed():
            return "the kill switch (state/capital/KILL) is on"
        flag = self.state_dir / "UNCONFIRMED"
        if flag.exists():
            return (f"an earlier order's outcome is unknown ({flag}). Check your positions on Capital.com, then delete "
                    "that file")
        if add_usd > 0 and self.loss_stop_hit():
            return f"the daily loss stop ({self.cfg['daily_loss_stop']}) was hit"
        return None

    # -- actions
    def target(self, name: str, epic: str, target_units: float, price: float, rules: dict, reason: str,
               stop_frac: float | None = None, profit_frac: float | None = None) -> list:
        """Move one market to target_units (signed: + long, - short). Increases on the same side buy only the
        difference; reductions, flips and exits close whole deals, then open the target. stop_frac (a fraction of
        the price, e.g. 0.012 for 1.2%) attaches a stop-loss, resting at the broker, to each position it opens."""
        net, deals = self.holdings(epic)
        mid = price
        unit_usd = price * float(rules.get("_lotSize") or 1.0)
        cap_units = float(self.cfg["max_order_usd"]) / unit_usd
        want = math.copysign(min(abs(target_units), cap_units), target_units) if target_units else 0.0
        same_side = (want > 0 and net > 0) or (want < 0 and net < 0)
        if (same_side or (want == 0 and net == 0)) and \
                abs(abs(want) - abs(net)) * unit_usd < float(self.cfg["rebalance_min_usd"]):
            return []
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
        adds = any(s[0] == "OPEN" for s in steps)
        blocked = self._check(sum(s[2] for s in steps if s[0] == "OPEN") * unit_usd if adds else 0.0)
        price, lot = unit_usd, 1.0
        if blocked:
            print(f"  {name}: no order because {blocked}.")
            return []
        stop_pts, widened = stop_distance(stop_frac, mid, rules) if stop_frac and adds else (None, False)
        stop_txt = (f" with a stop-loss {stop_pts:g} points ({stop_pts / mid:.2%}) from the fill"
                    f"{', widened to the market minimum' if widened else ''}") if stop_pts else ""
        tp_pts, tp_widened = stop_distance(profit_frac, mid, rules) if profit_frac and adds else (None, False)
        if tp_pts:
            stop_txt += (f"{' and' if stop_txt else ' with'} a take-profit {tp_pts:g} points ({tp_pts / mid:.2%}) from "
                         f"the fill{', widened to the market minimum' if tp_widened else ''}")
        lines = [f"close {d} {s:g} ({did})" for _, d, s, did in steps if _ == "CLOSE"]
        lines += [f"open {d} {s:g} {epic} (about ${s * price * lot:,.2f}){stop_txt}" for k, d, s, _x in steps
                  if k == "OPEN"]
        if not self._confirm(f"{name} on {epic}: {'; then '.join(lines)}. Reason: {reason}", exit_only=not adds):
            self._log({"strategy": name, "epic": epic, "skipped": lines, "reason": reason})
            return []
        done = []
        for kind, direction, size, deal_id in steps:
            try:
                c = (self.api.close_position(deal_id) if kind == "CLOSE"
                     else self.api.open_position(epic, direction, size, stop_distance=stop_pts,
                                                 profit_distance=tp_pts))
            except Exception as e:                    # outcome unknown: block every order until the user checks
                self.state_dir.mkdir(parents=True, exist_ok=True)
                (self.state_dir / "UNCONFIRMED").write_text(json.dumps(
                    {"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "strategy": name, "epic": epic,
                     "action": kind, "direction": direction, "size": size, "error": f"{type(e).__name__}: {e}"}))
                self._log({"strategy": name, "epic": epic, "action": kind, "direction": direction, "size": size,
                           "error": f"{type(e).__name__}: {e}"})
                print(f"  {kind} {epic}: outcome unknown ({e}). All orders are blocked until you check Capital.com "
                      f"and delete {self.state_dir / 'UNCONFIRMED'}.")
                break
            row = {"strategy": name, "epic": epic, "action": kind, "direction": direction, "size": size,
                   "dealReference": c.get("dealReference"), "dealStatus": c.get("dealStatus"), "dealId": c.get("dealId"),
                   "level": c.get("level"), "mid": mid, "reason": reason,
                   **({"stopDistance": stop_pts, "stopLevel": c.get("stopLevel")} if kind == "OPEN" and stop_pts else {}),
                   **({"profitDistance": tp_pts, "profitLevel": c.get("profitLevel")} if kind == "OPEN" and tp_pts else {})}
            self._log(row)
            done.append(row)
            msg = f"  {kind} {direction} {size:g} {epic}: {c.get('dealStatus')} at {c.get('level')}"
            if kind == "OPEN" and stop_pts and c.get("dealStatus") == "ACCEPTED":
                msg += (f", stop-loss at {c['stopLevel']}" if c.get("stopLevel") is not None else
                        f". A stop-loss {stop_pts:g} points away was requested: check that it shows on Capital.com")
            print(msg)
            if c.get("dealStatus") != "ACCEPTED":
                print("  The order was not accepted; stopping here. Check Capital.com.")
                break
        return done

    def _other_usd(self, epic: str) -> float:
        """Value of the positions held in other markets, each at its own price."""
        tot = 0.0
        for p in self.api.positions():
            m, pos = p.get("market") or {}, p.get("position") or {}
            if not m.get("epic") or m.get("epic") == epic:
                continue
            mid = (float(m.get("bid") or 0.0) + float(m.get("offer") or 0.0)) / 2
            tot += float(pos.get("size", 0.0)) * mid * float(m.get("lotSize") or 1.0)
        return tot

    def rules(self, epic: str) -> tuple[dict, float]:
        """Dealing rules and the current mid price of a market."""
        m = self.api.market(epic)
        rules = dict(m.get("dealingRules") or {})
        rules["_lotSize"] = (m.get("instrument") or {}).get("lotSize") or 1.0
        snap = m.get("snapshot") or {}
        rules["_decimals"] = snap.get("decimalPlacesFactor")          # price decimals (used to round stop distances)
        bid, offer = snap.get("bid"), snap.get("offer")
        if bid is None or offer is None or snap.get("marketStatus") != "TRADEABLE":
            raise CapitalError(f"{epic} is not tradeable right now.")
        return rules, (float(bid) + float(offer)) / 2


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
    ap.add_argument("--i-understand-live-risk", action="store_true", dest="live_flag")
    a = ap.parse_args(argv)
    cfg = load_config()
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
    for n in check_account(api):
        print("  NOTE:", n)
    pos = api.positions()
    print(f"  open positions: {len(pos)}")
    for p in pos:
        q, m = p.get("position", {}), p.get("market", {})
        print(f"    {m.get('epic')} {q.get('direction')} {q.get('size')} at {q.get('level')} (P/L {q.get('upl')})")


if __name__ == "__main__":
    main()
