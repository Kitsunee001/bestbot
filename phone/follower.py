"""BestBot on your phone (2026-12-15; the user: "they place trades automatically and send me the notification on my
phone"). It runs inside the Android app (android/) and, for the tests, on the PC.

Every 6 to 40 seconds around the trading times (every 5 minutes otherwise) it:
  1. reads state/trades.json from the public GitHub repository: the orders the hosted bot, which runs 24/7, decided
     (bestbot_core/intents.py);
  2. takes each market's newest order it hasn't handled yet. US Tech 100 entries more than 20 minutes old are skipped
     (too late to follow), exits are followed for 12 hours, bitcoin, ether and XRP orders for 20 hours;
     It finds the newest commit the way git does, so a new order is readable within a second and no hourly limit counts
     (GitHub's API and its raw copy are used when that fails);
  3. before an entry or a coin order, asks Capital.com whether a position on that market was opened or closed since
     the signal: by your PC, which is faster and trades first, by you, or by a stop-loss or take-profit. If so it does
     nothing, because the order was already handled and doing it again would double it;
  4. sends the order with the PC's own Executor (bot/capital_com.py) and the same limits, without asking (auto_trade),
     and each result reaches you as a notification.
Opening orders respect the spread limit, and the hosted bot's portfolio halt blocks new risk here too.
A signal it doesn't follow (too old, already traded, refused by a limit) is told to you once, with the reason
(2026-12-18: the user missed a US Tech 100 entry and the phone hadn't said why).
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from bot import capital_com as CC
from bot import shared_config
from bot.brokers import LIVE_ENV_VALUE, LIVE_ENV_VAR

try:
    from phone import dashboard
except ImportError:                                     # in the app both files are at the top (android/app/build.gradle.kts)
    import dashboard

REPO = "Kitsunee001/bestbot"
REFS = f"https://github.com/{REPO}.git/info/refs?service=git-upload-pack"     # main's newest commit, as git itself asks:
BY_COMMIT = f"https://raw.githubusercontent.com/{REPO}/%s/state/trades.json"   # then the file of that commit. Never an old
                                           # copy, and not counted by the API's 60 an hour (2027-01-01, measured: readable
                                           # 0.3 + 0.1 s after a push; the raw copy below was still old after 45 s)
FEED = f"https://api.github.com/repos/{REPO}/contents/state/trades.json"
HALT = f"https://raw.githubusercontent.com/{REPO}/main/state/portfolio_halt.json"     # not counted by GitHub's limit
RAW = f"https://raw.githubusercontent.com/{REPO}/main/state/trades.json"      # fallback, cached up to 5 minutes
HEADERS = {"Accept": "application/vnd.github.raw+json", "User-Agent": "BestBot-phone"}
EPICS = {"bitcoin": "BTCUSD", "us100": "US100", "ETH-USD": "ETHUSD", "XRP-USD": "XRPUSD",
         "QQQ": "QQQ"}                          # ether, XRP: 2026-12-18; QQQ, the slow holding: 2026-12-24
NAMES = {"bitcoin": "Bitcoin trend", "us100": "US Tech 100 momentum", "ETH-USD": "Ether trend", "XRP-USD": "XRP trend",
         "QQQ": "US Tech 100 slow holding"}
MAX_AGE = {"entry": timedelta(minutes=20), "exit": timedelta(hours=12), "coin": timedelta(hours=20),
           "fund": timedelta(minutes=25)}         # due at 15:30 New York: never after the close
# the most this app accepts, whatever the shared configuration says (config/bot.json, published with the orders)
LIMITS = {"max_order_usd": 35.0, "max_total_usd": 65.0, "daily_loss_stop": 5.0, "rebalance_min_usd": 5.0,
          "max_trade_risk_usd": 0.5, "stop_slippage_bp": 5.0, "fx_fee_pct": 0.0, "btc_stress_drop_pct": 39.0,
          "max_btc_stress_loss_usd": 10.0}
MAX_PRICE_GAP = 0.015                      # US100 against QQQ x (Nasdaq-100 per QQQ at the last close): more is a wrong price
ERROR_ALERT = timedelta(minutes=30)        # a problem lasting this long is sent to the phone, once
FAST = {0: 6, 1: 15, 5: 40, 6: 40, 7: 40, 8: 40}   # seconds between looks in the minutes of each half hour when a US Tech
                                           # 100 order can appear: the check on time (bestbot_core/on_time.py), where
                                           # each second counts, and GitHub's :05 / :35 run, 6 minutes late already
READY_S, CLOSE_S = 5, 30                   # an order of the check on time is readable 8 to 12 s after the half hour: from
                                           # READY_S to CLOSE_S every 2 s, when the looks aren't counted (REFS)
WATCH_S = 240                              # how often the account's positions are read: an ended trade, a double one. It
                                           # also keeps Capital.com's login alive, so no order waits for a new one


class StillOpen(CC.CapitalError):
    """An exit order went out and the position is still there."""


def interval(now: datetime, direct: bool = False) -> int:
    """Seconds to the next look: few when a US Tech 100 order can appear (FAST), else 300. GitHub allows 60 requests an hour
    without a login; looking every 20 seconds all session used them up in 20 minutes, and the phone then read a copy
    up to 5 minutes old (2026-12-23)."""
    t = now.hour * 60 + now.minute
    if now.weekday() < 5 and 13 * 60 + 55 <= t <= 21 * 60:
        m = t % 30
        if m == 0 and direct and now.second < CLOSE_S:
            return max(2, READY_S - now.second)
        if m in FAST:
            return FAST[m]
        nxt = min((x - m) % 30 for x in FAST)               # be there when the next fast minute starts
        return min(300, nxt * 60 - now.second)
    return 300


class Follower:
    def __init__(self, home, creds: dict, live: bool, notify, status=None, http=None, api=None, clock=None, version=None):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.status, self.sent = status or (lambda text: None), 0

        def tell(title, text):                          # counted, so a skip the Executor already reported isn't told twice
            self.sent += 1
            notify(title, text)
        self.notify = tell
        self.http = http or CC.FreshSession()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        cfg = {**CC.DEFAULTS, **LIMITS, "mode": "live" if live else "demo", "epics": dict(EPICS), "auto_trade": True}
        self.api = api or CC.CapitalCom(CC.environment(cfg, live, {LIVE_ENV_VAR: LIVE_ENV_VALUE} if live else {}),
                                        env=creds)
        CC.PORTFOLIO_HALT = self.home / "portfolio_halt.json"
        self.ex = CC.Executor(self.api, cfg, ask=lambda prompt, timeout: False, notify=tell,
                              state_dir=self.home / "capital", order_log=self.home / "orders.jsonl", alert=tell)
        self.ex.own = self.own_deals                   # your own positions are never closed (2027-01-02)
        self.ex.on_settled, self.ex.on_gone = self.own_deal, self.never_again
        self.done_file = self.home / "done.json"
        self.done = self.saved(self.done_file, [])
        self.known_file = self.home / "known.json"     # each market's last signal this app handled
        self.known = self.saved(self.known_file, {})
        self.open_file = self.home / "open_trade.json"  # its own US Tech 100 trade, and when it must be closed
        self.skew, self.day, self.halt_known = timedelta(0), None, False
        self.etag, self.intents, self.halt_checked = None, [], 0.0
        self.commit, self.direct, self.updated = None, False, ""     # REFS: the commit read, whether it works; the file's age
        self.watched, self.told, self.drawn = None, {}, None
        self.failing_since, self.failure_sent = None, False
        self.shared: dict | None = None                # the hosted bot's configuration, as it came with the orders
        self.ex.guard = lambda: shared_config.problem(self.shared)
        self.started = None
        self.hour, self.looks, self.look, self.problem = None, {"looks": 0, "failed": 0, "longest_gap_s": 0}, None, None
        self.version, self.outcome = version, ""       # the app's version; what became of the signal in hand
        self.errors, self.last_target = {}, {}         # each signal's last error; each market's last decision handled

    @staticmethod
    def saved(f: Path, default):
        """A saved file, or the default when it is missing or damaged. Nothing is then traded twice: the account's own
        history is asked before every entry."""
        try:
            return json.loads(f.read_text())
        except (OSError, ValueError):
            return default

    @staticmethod
    def save(f: Path, data) -> None:
        tmp = f.with_suffix(".tmp")                     # write then swap: a crash never leaves half a file
        tmp.write_text(json.dumps(data))
        tmp.replace(f)

    def now(self) -> datetime:
        """The time by GitHub's clock: a phone clock that is wrong would make old orders look new."""
        return self.clock() + self.skew

    # -- what the hosted bot decided
    def feed(self) -> list[dict]:
        agent = {"User-Agent": HEADERS["User-Agent"]}
        self.direct = False
        try:
            r = self.http.get(REFS, headers=agent, timeout=10)
            self.set_clock(r)
            head = re.search(r"([0-9a-f]{40}) refs/heads/main\b", r.text)
            if head and head[1] != self.commit:
                got = self.http.get(BY_COMMIT % head[1], headers=agent, timeout=10)
                got.raise_for_status()
                self.take(got.text)
                self.commit = head[1]
            self.direct = bool(head)
        except Exception:                               # noqa: BLE001 (two other ways follow)
            pass
        if self.direct:
            return self.intents
        # a new address each time: without a login GitHub answers a known one from a copy, seen 35 s old (2026-12-23)
        try:
            r = self.http.get(f"{FEED}?t={time.time_ns()}", headers={**HEADERS, **({"If-None-Match": self.etag} if self.etag else {})}, timeout=20)
        except requests.RequestException:
            r = None
        self.set_clock(r)
        if r is not None and r.status_code == 304:
            return self.intents
        if r is None or r.status_code in (403, 429) or r.status_code >= 500:     # the hourly limit, or the API is down
            r = self.http.get(RAW, headers=agent, timeout=20)
            self.set_clock(r)
        elif r.status_code == 200:
            self.etag = r.headers.get("ETag")
        if r.status_code == 404:                        # the hosted bot hasn't decided anything yet
            self.intents = []
            return self.intents
        r.raise_for_status()
        self.take(r.text)
        return self.intents

    def set_clock(self, r) -> None:
        server = CC.http_date(r)
        if server:
            off = server - self.clock()
            self.skew = off if abs(off) > timedelta(seconds=5) else timedelta(0)     # below: the network's own delay

    def take(self, text: str) -> None:
        """The orders file, unless it is older than the one already read: an old copy would bring back a replaced order."""
        data = json.loads(text)
        if data.get("updated", "") < self.updated:
            return
        self.updated = data.get("updated", "")
        self.intents, self.shared = data.get("intents", []), data.get("config")
        if not shared_config.problem(self.shared):
            self.ex.cfg.update(shared_config.limits(self.shared, LIMITS), account_usd=self.shared["account_usd"])

    def config_problem(self, it: dict) -> str | None:
        """Why this order may open nothing: the configuration it was made with isn't one this app can trust."""
        why = shared_config.problem(self.shared)
        if why:
            return why
        if it.get("config") != self.shared["fingerprint"]:
            return "the order was made with another configuration than the one in force"
        wrong = [k for k, e in (self.shared.get("epics") or {}).items() if EPICS.get(k) != e]
        return f"the shared configuration uses other market codes ({', '.join(wrong)}) than this app" if wrong else None

    def mirror_halt(self) -> None:
        """Every 5 minutes: the hosted bot's portfolio halt (state/portfolio_halt.json), copied to the phone."""
        if time.monotonic() - self.halt_checked < 300 and self.halt_checked:
            return
        try:
            r = self.http.get(HALT, headers={"User-Agent": HEADERS["User-Agent"]}, timeout=20)
        except Exception:                               # exits never wait for this file
            return
        f = self.home / "portfolio_halt.json"
        if r.status_code == 200:
            f.write_text(r.text)
        elif r.status_code == 404:
            f.unlink(missing_ok=True)
        else:                                           # unknown: keep the last state, look again next time
            return
        self.halt_checked, self.halt_known = time.monotonic(), True

    # -- following it
    def traded_since(self, epic: str, since: datetime) -> bool:
        """A position on this market opened or closed since `since` (your PC, you, a stop-loss or a take-profit)."""
        now = self.now()
        fmt = "%Y-%m-%dT%H:%M:%S"
        start = max(since, now - timedelta(hours=23, minutes=58))     # the API allows one day at most
        acts = self.api.request("GET", "/api/v1/history/activity", params={
            "from": start.strftime(fmt), "to": (now + timedelta(minutes=1)).strftime(fmt),
            "filter": f"epic=={epic}"}).get("activities", [])
        return any(a.get("type") == "POSITION" and a.get("status") != "REJECTED" and a.get("epic", epic) == epic for a in acts)

    def handle(self, it: dict, news: bool) -> None:
        market, target = it["market"], float(it["target"])
        kind = "exit" if market == "us100" and target == 0 else "entry" if market == "us100" else \
            "fund" if market == "QQQ" else "coin"
        due, name, epic = datetime.fromisoformat(it["due"]), NAMES[market], EPICS[market]
        if due - self.now() > timedelta(minutes=2):
            raise CC.CapitalError(f"{name}: the signal is dated in the future ({due:%d %b %H:%M} UTC); not traded")
        if self.now() - due > MAX_AGE[kind]:
            error = self.errors.pop(it["id"], None)
            return self.skipped(news, name, due, "too old to follow" + (f"; it kept failing: {error}" if error else ""))
        closes_own = kind == "coin" and not target and self.ex.holdings(epic)[1]     # named deals: nothing can double
        if kind != "exit" and not closes_own and self.traded_since(epic, due - timedelta(minutes=2)):
            return self.skipped(news, name, due, f"{epic} was already traded since the signal (your PC, you or a stop), "
                                                 "so nothing was done")
        if target and not self.halt_known:
            raise CC.CapitalError(f"{name}: the portfolio halt couldn't be read yet; nothing is opened")
        why = self.config_problem(it) if target else None
        if why:
            raise CC.CapitalError(f"{name}: nothing is opened: {why}")
        rules, price = self.ex.rules(epic)
        if target and it.get("signal_price") and it.get("index_per_share"):
            gap = price / (float(it["signal_price"]) * float(it["index_per_share"])) - 1
            self.ex.context["price_gap_bp"] = round(gap * 1e4, 1)
            if abs(gap) > MAX_PRICE_GAP:
                return self.skipped(news, name, due, f"Capital.com's {epic} price is {gap:+.1%} away from the price that "
                                                     "made the signal")
        units = target * float(it["usd"]) / price
        if kind == "fund" and target:
            units = self.fund_units(it, epic, units, price)
            if units is None:
                return self.skipped(True, name, due, "Capital.com's leverage for shares isn't 1:1 on your account, so every "
                                                     "night would cost a fee. Set it to 1:1 in the Capital.com app")
        if target:
            adds = market == "us100" or units > self.ex.holdings(epic)[0] + 1e-12
            spread = (float(rules["_offer"]) - float(rules["_bid"])) / price * 1e4
            limit = float(it.get("max_spread_bp") or "inf")
            if adds and spread > limit:
                self.outcome = f"the spread is {spread:.1f} bp, above the {limit:g} bp limit"
                self.notify(f"BestBot: no new {epic} position", f"The spread is {spread:.1f} bp, above the {limit:g} bp "
                            "limit (the edge is too thin at that cost).")
                return
        if kind == "entry" and it.get("close_by"):      # before sending: it must be closed even if the answer is lost
            old = self.saved(self.open_file, None) or {}            # a second signal can open nothing: keep the first deal
            self.save(self.open_file, {"deals": old.get("deals", []), "close_by": it["close_by"], "signal": it["id"]})
        out, sent = io.StringIO(), self.sent
        with contextlib.redirect_stdout(out):           # the Executor prints why it sends nothing; a phone has no console
            done = self.ex.target(name, epic, units, price, rules, f"phone, after the hosted bot: {it['reason']}",
                                  stop_frac=it.get("stop_frac"), profit_frac=it.get("profit_frac"))
        if kind == "entry":
            for r in done:
                if r.get("action") == "OPEN" and r.get("position_id"):
                    self.own_deal(epic, r["position_id"])
        elif kind == "exit" and self.ex.unsettled(epic):         # it may still turn into a position
            raise StillOpen(f"{name}: an opening order's outcome isn't known yet")
        elif kind == "exit" and self.ex.holdings(epic)[1]:
            raise StillOpen(f"{name}: the position is still open after the close order"
                            f"{': ' + ' '.join(out.getvalue().split()) if out.getvalue().strip() else ''}")
        elif kind in ("coin", "fund") and (self.home / "capital" / "UNCONFIRMED").exists():
            raise StillOpen(f"{name}: the order's outcome isn't known yet")     # looked up, then sent only if it wasn't
        if done:
            self.outcome = "; ".join(f"{r['action']} {r['size']:g} {r['state']}" for r in done)
        elif out.getvalue().strip():
            self.outcome = " ".join(out.getvalue().split())
        if not done and self.sent == sent and out.getvalue().strip():
            self.skipped(news, name, due, " ".join(out.getvalue().split()))

    def fund_units(self, it: dict, epic: str, units: float, price: float) -> float | None:
        """The slow QQQ holding pays in full and gives way: it grows only with cash that is free after the margin of a US
        Tech 100 trade, and gives some back when that is missing. None: it would be on leverage, with a nightly fee."""
        lev = self.ex.leverages()
        if not lev:
            raise CC.CapitalError("the account's leverage couldn't be read; QQQ isn't traded")
        if lev.get("SHARES") != 1:
            return None
        self.ex.equity()
        cash = float(self.ex.account.get("available") or 0.0) - float(it.get("reserve_usd") or 0.0)
        return max(min(units, self.ex.holdings(epic)[0] + cash / price), 0.0)

    def own_deals(self) -> set:
        """The deals this app opened on this account, by its order log: a confirmation or a settled order names each. Closed
        ones do no harm, they aren't held. After a new installation the log is empty: a position from before is yours."""
        mine = dashboard.opened(dashboard.read(self.ex.order_log))
        return {d for d, r in mine.items() if dashboard.kind_of(r) == f"broker-{self.api.env_name}"} | set(
            (self.saved(self.open_file, None) or {}).get("deals", []))

    def never_again(self, signal_id: str) -> None:
        if signal_id not in self.done:
            self.done = (self.done + [signal_id])[-200:]
            self.save(self.done_file, self.done)

    def own_deal(self, epic: str, deal_id: str) -> None:
        t = self.saved(self.open_file, None)
        if t and epic == EPICS["us100"] and deal_id not in t["deals"]:
            self.save(self.open_file, {**t, "deals": t["deals"] + [deal_id]})

    def close_overdue(self) -> None:
        """The last resort of a trade that must not be held overnight: closed at its own time, without GitHub, when no
        close order came. Only the deals this phone opened; your own positions stay."""
        t = self.saved(self.open_file, None)
        if not t or self.now() < datetime.fromisoformat(t["close_by"]):
            return
        self.ex.context = {"signal_id": t["signal"]}
        try:
            unknown = self.ex.unsettled(EPICS["us100"])     # an unanswered order is settled first: it may be this trade
        except CC.LoginRefused:
            raise
        except Exception:                               # noqa: BLE001 (the deals already known are closed all the same)
            unknown = True
        t = self.saved(self.open_file, t)
        ok = [self.ex.close_deal(NAMES["us100"], EPICS["us100"], d, "end of day: no close order had arrived")
              for d in t["deals"]]
        if not all(ok) or unknown:
            raise StillOpen("US Tech 100: the position is still open at the end of the day")
        self.open_file.unlink(missing_ok=True)

    def watch(self) -> None:
        """Every WATCH_S: BestBot's own trades against the account. One that ended there (its stop-loss, its take-profit,
        or you) gets a row with its price, and a market that is open twice is told to you, once.
        Also at each half hour, seconds before a US Tech 100 order can appear: its login and connection are then ready."""
        now = self.now()
        ready = now.second < READY_S and interval(now) == FAST[0]
        if self.watched and not ready and time.monotonic() - self.watched < WATCH_S:
            return
        self.watched = time.monotonic()
        self.ex.find_lost()
        book = {p["position"]["dealId"]: (p.get("market") or {}).get("epic") for p in self.api.positions()}
        own = dashboard.still_open(dashboard.read(self.ex.order_log), f"broker-{self.api.env_name}")
        self.ex.context = {}
        for deal, row in own.items():
            if deal not in book:
                end, made = self.how_it_ended(deal), dashboard.when(row.get("sent_utc") or row.get("utc"))
                if end["level"] is None and made and (datetime.now(timezone.utc) - made).total_seconds() < WATCH_S:
                    continue                            # the account shows a new fill late: it hasn't ended
                self.ex._log({"action": "ENDED", "strategy": row.get("strategy"), "epic": row.get("epic"),
                              "position_id": deal, **end})
        for market, epic in EPICS.items():
            here = sorted(d for d, e in book.items() if e == epic)
            mine = [d for d in here if d in own]
            double = len(here) > 1 and mine and (market == "us100" or len(here) > len(mine))    # a coin grows by new deals
            if double and here != self.told.get(epic):
                self.ex._log({"action": "DOUBLE", "epic": epic, "deals": here, "own": mine})
                self.notify(f"BestBot: {epic} is open {len(here)} times", f"BestBot opened {len(mine)} of these {len(here)} "
                            f"positions. The others were opened by hand or by another device, and BestBot leaves them "
                            "alone: close them yourself.")
            self.told[epic] = here if double else None

    def how_it_ended(self, deal: str) -> dict:
        """The closing fill in Capital.com's history, which gives one day at a time: the last week, newest first."""
        fmt, now = "%Y-%m-%dT%H:%M:%S", self.now() + timedelta(minutes=1)
        for k in range(7):
            acts = self.api.request("GET", "/api/v1/history/activity", params={
                "from": (now - timedelta(days=k + 1)).strftime(fmt), "to": (now - timedelta(days=k)).strftime(fmt),
                "dealId": deal, "detailed": "true"}).get("activities", [])
            for a in acts:
                d = a.get("details") or {}
                if a.get("dealId") == deal and a.get("type") == "POSITION" and a.get("status") == "ACCEPTED" \
                        and d.get("openPrice") is not None:
                    return {"level": d.get("level"), "broker_time": a.get("dateUTC"), "reason": {
                        "SL": "stop-loss", "TP": "take-profit"}.get(a.get("source"), "closed on Capital.com, not by this app")}
        return {"level": None, "reason": "its closing fill wasn't found"}

    def draw(self) -> None:
        """The results page (the app's "Results" button), again whenever the log has grown. It never leaves the phone."""
        size = self.ex.order_log.stat().st_size if self.ex.order_log.exists() else 0
        if size != self.drawn:
            tmp = self.home / "results.tmp"
            tmp.write_text(dashboard.page(dashboard.read(self.ex.order_log)), encoding="utf-8")
            tmp.replace(self.home / "results.html")
            self.drawn = size

    def record_start(self) -> None:
        """Once a day and at every start: which app looks, at which account, with which configuration."""
        s, acc = self.shared or {}, self.ex.account or {}
        self.ex.context = {}
        self.ex._log({"action": "START", "app": self.version, "config": s.get("fingerprint"), "revision": s.get("revision"),
                      "config_problem": shared_config.problem(self.shared), "balance": acc.get("equity"),
                      "leverages": self.ex.leverages(), "clock_off_s": round(self.skew.total_seconds(), 1)})

    def record_signal(self, it: dict) -> None:
        """One row per signal, traded or not: what it wanted, what was done, and what the account then holds."""
        epic, held = EPICS[it["market"]], None
        try:
            held = self.ex.holdings(epic)[0]
        except Exception:                               # noqa: BLE001 (the signal is handled; only this figure is missing)
            pass
        self.ex._log({"action": "SIGNAL", "strategy": NAMES[it["market"]], "epic": epic, "app": self.version,
                      "target": it["target"], "usd": it["usd"], "held_after": held, "outcome": self.outcome,
                      "last_error": self.errors.pop(it["id"], None), "handled_utc": self.now().isoformat()})

    def record_look(self, now: datetime, error: Exception | None) -> None:
        """One row an hour: how often the app really looked and its longest silence, by the clock on the wall (Android's
        monotonic clock stops while the phone sleeps). And one row for each new problem: no login and no network leave
        no other trace."""
        text = f"{type(error).__name__}: {error}"[:300] if error else None
        kind = type(error).__name__ if error else None  # the text can differ at every look
        if kind != self.problem:                        # None: working again
            self.ex.context = {}
            self.ex._log({"action": "PROBLEM", "app": self.version, "problem": text or "over"})
        self.problem = kind
        hour = now.replace(minute=0, second=0, microsecond=0)
        if self.hour and hour != self.hour:
            self.ex.context = {}
            self.ex._log({"action": "LOOKS", "app": self.version, "hour_utc": self.hour.isoformat(), **self.looks})
            self.looks = {"looks": 0, "failed": 0, "longest_gap_s": 0}
        gap = round((now - self.look).total_seconds()) if self.look else 0
        self.looks = {"looks": self.looks["looks"] + 1, "failed": self.looks["failed"] + bool(error),
                      "longest_gap_s": max(self.looks["longest_gap_s"], gap)}
        self.hour, self.look = hour, now

    def skipped(self, news: bool, name: str, due: datetime, why: str) -> None:
        self.outcome = why
        self.ex._log({"strategy": name, "skipped": [why]})
        if news:                                        # a coin's unchanged decision is published again every day
            self.notify(f"BestBot didn't trade: {name}", f"Signal of {due:%d %b %H:%M} UTC: {why}")

    def step(self) -> None:
        def new_day():
            if self.day != self.now().date():           # the login is tried at once, not when an order is due, and the
                self.ex.daily_result(self.now())        # day's loss counts from its start, not from its first order
                self.day = self.now().date()
        failed = []                                     # told at the end: one problem never holds up another market's exit
        for part in (new_day, self.ex.recheck_doubles, self.ex.unsettled, self.close_overdue):
            try:                                        # unsettled: now, not at the next order, it may be open without its stop
                part()
            except CC.LoginRefused:                     # nothing else can work either, and logins are limited
                raise
            except Exception as e:
                failed.append(e)
        intents = self.feed()
        if self.started != self.day:                    # after the feed: the row names the configuration in force
            self.record_start()
            self.started = self.day
        self.mirror_halt()
        for market in sorted(EPICS, key=lambda m: m != "us100"):       # the one whose seconds count goes first
            mine = [i for i in intents if i.get("market") == market]
            if not mine:
                continue
            it = max(mine, key=lambda i: i["utc"])     # only the newest decision matters
            if it["id"] in self.done:
                continue
            # QQQ's size changes a little every day: a day without a trade is only logged
            news = market == "us100" or (market != "QQQ" and it["target"] != self.last_target.get(market))
            self.ex.context = {"signal_id": it["id"], "signal_due_utc": it["due"], "signal_data_utc": it.get("data_utc"),
                               "signal_published_utc": it["utc"], "signal_seen_utc": self.now().isoformat(),
                               "leverage": it.get("leverage") or (1 if market != "us100" else None),
                               "signal_price": it.get("signal_price"), "signal_symbol": it.get("signal_symbol")}
            self.outcome = "nothing to do: the account already matches"
            try:
                self.handle(it, news)                   # an error before any order: retried on the next look
            except Exception as e:
                self.errors[it["id"]] = f"{type(e).__name__}: {e}"
                failed.append(e)
                if isinstance(e, CC.LoginRefused):      # the same for every market, and logins are limited
                    break
                continue
            self.last_target[market] = it["target"]
            self.never_again(it["id"])
            self.record_signal(it)
            last = self.known.get(market, it["utc"])    # none on a new installation: they were never for this phone
            missed = [i["id"] for i in mine if i["id"] not in self.done and i["utc"] > last]
            if missed:
                self.ex._log({"action": "REPLACED", "epic": EPICS[market], "signals": missed,
                              "outcome": "a newer signal came before the app looked"})
                entries = [i for i in mine if i["id"] in missed and market == "us100" and i["target"]]
                if entries:                             # a coin's target is published again every day, so nothing is lost
                    self.notify(f"BestBot missed {len(entries)} US Tech 100 signal{'s' * (len(entries) > 1)}",
                                "The app wasn't looking when it came: "
                                + ", ".join(f"{datetime.fromisoformat(i['due']):%d %b %H:%M} UTC" for i in entries)
                                + ". Was the phone off, offline, or BestBot stopped by Android?")
            self.known[market] = it["utc"]
            self.save(self.known_file, self.known)
        try:
            self.watch()                                # last: an order never waits for it
        except CC.LoginRefused as e:
            failed.append(e)
        except Exception:                               # noqa: BLE001 (the next one is minutes away)
            pass
        if failed:                                      # the kind that sets the pause first (run)
            raise max(failed, key=lambda e: (isinstance(e, CC.LoginRefused), isinstance(e, StillOpen)))

    def run(self, stopped=lambda: False) -> None:
        while not stopped():
            now, pause, error = self.now(), None, None
            try:
                self.step()
                seen = getattr(self.api, "server_time", None)       # its last answer: usually today's first look
                self.status(f"Last look {now:%H:%M:%S} UTC: all fine."
                            + (f" Capital.com last answered {seen:%d %b %H:%M} UTC." if seen else ""))
                if self.failure_sent:
                    self.notify("BestBot is working again", "It can reach GitHub and Capital.com again.")
                self.failing_since, self.failure_sent = None, False
            except Exception as e:                      # never stop: try again on the next look
                error = e
                self.status(f"Last look {now:%H:%M:%S} UTC: {type(e).__name__}: {e}"[:300])
                self.failing_since = self.failing_since or now
                if now - self.failing_since > ERROR_ALERT and not self.failure_sent:
                    self.failure_sent = True
                    self.notify("BestBot: can't place trades", f"For {ERROR_ALERT.seconds // 60} minutes: "
                                f"{type(e).__name__}: {e}"[:300])
                if isinstance(e, CC.LoginRefused):      # Capital.com allows 20 logins per 5 minutes per key (the PC's too)
                    pause = 300
                elif isinstance(e, StillOpen):          # an exit: again soon, without flooding the broker or you
                    pause = 75
            try:
                self.record_look(now, error)
                self.draw()
            except Exception:                           # noqa: BLE001 (a full disk never stops the exits)
                pass
            wake = time.monotonic() + (pause or interval(self.now(), self.direct))
            while time.monotonic() < wake and not stopped():
                time.sleep(1)


def start(bridge, home: str, key: str, identifier: str, password: str, live: bool) -> None:
    """Called by the Android app (BotService) on its own thread; returns when the app asks it to stop."""
    creds = {"CAPITAL_API_KEY": key, "CAPITAL_IDENTIFIER": identifier, "CAPITAL_API_PASSWORD": password}
    f = Follower(home, creds, bool(live), notify=lambda title, text: bridge.alert(str(title), str(text)),
                 status=lambda text: bridge.status(str(text)), version=str(bridge.version()))
    f.run(stopped=lambda: bool(bridge.stopped()))
