"""Trade alerts (2026-12-06, user request): signals for two strategies that the user trades on Capital.com.

By default the tool only alerts: it places no order and logs in nowhere.

With --execute, each trade is also offered as an order on the user's Capital.com account through bot/capital_com.py:
  - every order is shown and needs a typed YES at that moment;
  - real money needs all three live switches;
  - the credentials come from the user's own environment variables.

Both strategies are UNVALIDATED; their paper tests run from 2026-12-07. This is research, not investment advice.

STRATEGIES
  1. Bitcoin, long-only trend. This is version B of bot/crypto_trend_paper.py, with the same frozen rule code.
     - After each daily close (00:00 UTC, 01:00 Paris time), the share of the 9 trend rules that are long is the
       fraction of your bitcoin money to hold in bitcoin, at 1:1 with no leverage.
     - An alert goes out when the target changes; otherwise a short daily line.
  2. US Tech 100, intraday momentum. This is P0's noise-boundary rule on QQQ, using bot/p0.py's streaming code,
     which tests/test_alerts.py checks against the research function.
     - On full NYSE sessions, it checks every 30 minutes from 10:00 to 15:30 New York time (16:00-21:30 Paris) and
       sets a target of long, short or flat. An alert goes out when the target changes.
     - At 15:45 (21:45 Paris), a reminder to close before 16:00.
     - Flat every night, so no overnight fee. Early-close days have no trades, as in the research.
     - Optional protective stop, off by default: "us100_stop_sigma": 1 in config/capital.json turns on iteration 24's
       1-sigma stop from each entry (PROMISING, not validated: same out-of-sample Sharpe, smaller worst trade). The
       alert gives the stop; with --execute each US Tech 100 order carries it as a stop-loss resting at Capital.com.

SIZING: --btc-usd and --us100-usd (default $25 each) set the dollar amounts shown in the alerts, at 1:1.
PAPER DATA: the alerts also save QQQ minute bars for the variant paper test (bot/variant_paper.py), at start-up
  and after each close. Yahoo keeps them for only about 30 days.
DELIVERY: the console and logs/alerts/alerts.jsonl always, plus a Windows notification. An optional webhook
  (QTR_WEBHOOK_URL) can be set up through bot.notifier. Secrets come from environment variables only.

  python -m bot.alerts --once     # current targets, then exit
  python -m bot.alerts            # run all day; alerts when a target changes (Ctrl+C stops it, safe at any time)
  python -m bot.alerts --test     # send a test notification
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from bestbot_core import decisions as D
from bot import crypto_trend_paper as CT
from bot import p0 as P
from bot import shared_config
from bot.notifier import Notifier

ROOT = Path(__file__).resolve().parents[1]
_HOME = Path(os.environ["QTR_ALERTS_DIR"]) if os.environ.get("QTR_ALERTS_DIR") else None   # tests: keep state apart
STATE = (_HOME or ROOT / "state" / "alerts") / "state.json"
LOG = (_HOME or ROOT / "logs" / "alerts") / "alerts.jsonl"
SETTINGS = ROOT / "config" / "alerts.json"           # dollar amounts used when no option is given (e.g. the .exe)
NY = "America/New_York"
FEED = None                          # a feed prepared before the check (bestbot_core/on_time.py), else a new one
SYMBOL = "QQQ"                       # P0's Nasdaq 100 instrument; the target maps to Capital.com's US Tech 100
LATE = pd.Timedelta(minutes=5)       # a check this late (catching up after a restart) is not alerted on its own
POLL = 20                            # seconds between loop passes
# not "Unvalidated strategy": the user read it as a refused trade (2026-12-28)
REMINDER = "Reminder, not an error: this strategy isn't proven to make money."
FOOT = f"The BestBot phone app places its trades by itself while it is running. {REMINDER}"


# =============================================================================== strategy 1: bitcoin
def btc_target(refresh: bool = True) -> dict:
    """Target share of the bitcoin money to hold, from the latest complete daily bar (the tracker's version B)."""
    fwd, note = CT.fetch_forward("BTC-USD", refresh)
    df = CT.prices("BTC-USD", fwd)
    a, b, r_cc, pos, signs = CT.versions(CT.instrument(df, "BTC-USD"))
    last = signs.iloc[-1]
    names = {n: name for n, name, *_ in CT.trend_rules()}
    return {"date": str(df.index[-1].date()), "share": float(pos.iloc[-1]), "close": float(df["close"].iloc[-1]),
            "long": [names[k] for k in signs.columns if last[k] > 0],
            "short": [names[k] for k in signs.columns if last[k] < 0], "data": note}


def btc_message(prev: float | None, b: dict, usd: float) -> tuple[str, str]:
    n_long = len(b["long"])
    now = f"{b['share']:.0%} of your bitcoin money (${b['share'] * usd:,.2f} of ${usd:,.0f})"
    if prev is None:
        title = f"Bitcoin: target {b['share']:.0%} of your bitcoin money"
    elif abs(prev - b["share"]) < 1e-9:
        title = f"Bitcoin: no change, hold {b['share']:.0%}"
    elif b["share"] > prev:
        title = f"Bitcoin: BUY up to {b['share']:.0%} (was {prev:.0%})"
    else:
        title = f"Bitcoin: SELL down to {b['share']:.0%} (was {prev:.0%})"
    body = (f"Target: {now}. {n_long} of 9 trend rules are long after the {b['date']} close "
            f"(bitcoin ${b['close']:,.0f}). At 1:1, no leverage. {FOOT}")
    return title, body


# =============================================================================== strategy 2: US Tech 100
class US100:
    """Streaming intraday momentum for one symbol: the same steps, in the same order, as P0Engine.momentum.

    With stop_k > 0 it also applies iteration 24's optional protective stop (STOPS-US100-INTRADAY; the chosen variant
    was 1 sigma). The stop sits at stop_k x sigma, the band width at the entry check, from the entry price, which is
    the next minute's open. It is watched on every minute's low/high until the next check. After a stop the rule is
    flat and may re-enter at that check. These are the steps of research/stops/01_stops_targets.py a_run, and
    tests/test_alerts.py checks them to 1e-12."""

    def __init__(self, feed, symbol: str = SYMBOL, pos: int = 0, stop_k: float = 0.0, entry_bar=None,
                 entry_sigma=None, last_bar=None):
        self.feed, self.s, self.pos = feed, symbol, pos
        self.stop_k, self.entry_bar, self.entry_sigma, self.last_bar = stop_k, entry_bar, entry_sigma, last_bar

    def stop_hit(self, O, H, L, upto: int):
        """(bar, fill price, stop level) if the protective stop was touched from the last scanned bar to bar `upto`."""
        if not self.stop_k or self.pos == 0 or self.entry_bar is None or self.entry_bar > upto:
            return None
        stop = O[self.entry_bar] * (1 - self.pos * self.stop_k * self.entry_sigma)
        b0 = self.last_bar if self.last_bar is not None else self.entry_bar
        lo, hi, op = L[b0:upto + 1], H[b0:upto + 1], O[b0:upto + 1]
        hit = (lo <= stop) if self.pos > 0 else (hi >= stop)
        if not hit.any():
            return None
        j = int(np.argmax(hit))
        return b0 + j, float(min(op[j], stop) if self.pos > 0 else max(op[j], stop)), float(stop)

    def keep_inputs(self, k, O, H, L, C, hist, pc) -> None:
        """The exact inputs of a check, for the decision audit log (bestbot_core/decisions.py)."""
        self.last_inputs = {"bars": k + 1, **{n: D.pack(a[:k + 1]) for n, a in (("O", O), ("H", H), ("L", L), ("C", C))},
                            "hist_closes": D.pack(hist[0]), "hist_opens": D.pack(hist[1]), "hist_shape": list(hist[0].shape),
                            "prev_close": float(pc) if np.isfinite(pc) else None,
                            "state_before": {"pos": self.pos, "entry_bar": self.entry_bar,
                                             "entry_sigma": self.entry_sigma, "last_bar": self.last_bar}}

    def check(self, date, k):
        """Decision at check k. Returns (old, new, info), or None when the data does not allow a decision.
        info["stopped"] is (bar, fill, level) when the protective stop closed the position since the last check."""
        if not self.feed.has(self.s, date):
            return None
        hist = self.feed.band_history(self.s, date)
        if hist is None:
            return None
        O, H, L, C = self.feed.today(self.s, date)
        self.keep_inputs(k, O, H, L, C, hist, self.feed.prev_close(self.s, date))
        sigma = P.noise_sigma(hist[0][:, P.CHECKS.index(k)], hist[1])
        if not np.isfinite(sigma):
            return None
        pc = self.feed.prev_close(self.s, date)
        pc = O[0] if not np.isfinite(pc) else pc
        top, bot = max(O[0], pc), min(O[0], pc)
        tw = float(np.mean((H[:k + 1] + L[:k + 1] + C[:k + 1]) / 3.0))
        ub, lb = top * (1 + sigma), bot * (1 - sigma)
        old = self.pos
        stopped = self.stop_hit(O, H, L, k)
        if stopped is not None:
            self.pos = 0
        want = P.momentum_step(self.pos, C[k], ub, lb, tw)
        if want != self.pos and want != 0:
            self.entry_bar, self.entry_sigma = k + 1, float(sigma)
        elif want == 0:
            self.entry_bar = self.entry_sigma = None
        self.pos, self.last_bar = want, k + 1
        return old, want, {"time": P.check_time(k), "price": float(C[k]), "upper": float(ub), "lower": float(lb),
                           "average": tw, "sigma": float(sigma), "stopped": stopped}

    def close(self) -> int:
        old, self.pos = self.pos, 0
        self.entry_bar = self.entry_sigma = None
        return old


def minute_time(bar: int) -> str:
    m = 9 * 60 + 30 + bar
    return f"{m // 60:02d}:{m % 60:02d}"


WORD = {1: "LONG", -1: "SHORT", 0: "FLAT"}


def us100_message(old: int, new: int, info: dict, usd: float, stop_k: float = 0.0) -> tuple[str, str]:
    if old == 0:
        title = f"US Tech 100: {'BUY (go long)' if new > 0 else 'SELL (go short)'} now"
    elif new == 0:
        title = f"US Tech 100: CLOSE your {WORD[old].lower()} now"
    else:
        title = f"US Tech 100: REVERSE {WORD[old].lower()} to {WORD[new].lower()} now"
    size = f"Position worth ${usd:,.0f} at 1:1." if new != 0 else "No position."
    if new > 0:
        exit_lvl = f" Exit rule: QQQ back below {max(info['upper'], info['average']):.2f} at a later check, or at 16:00 NY."
    elif new < 0:
        exit_lvl = f" Exit rule: QQQ back above {min(info['lower'], info['average']):.2f} at a later check, or at 16:00 NY."
    else:
        exit_lvl = ""
    if new != 0 and stop_k:
        frac = stop_k * info["sigma"]
        exit_lvl += (f" Protective stop: {frac:.2%} from your entry (QQQ about "
                     f"{info['price'] * (1 - new * frac):.2f}).")
    body = (f"{info['time']} New York check: QQQ {info['price']:.2f} (band {info['lower']:.2f}-{info['upper']:.2f}, "
            f"day average {info['average']:.2f}). Target {WORD[new]}. {size}{exit_lvl} Close by 16:00 NY "
            f"(22:00 Paris): nothing is held overnight. {FOOT}")
    return title, body


# =============================================================================== delivery and state
def desktop(title: str, body: str) -> None:
    """Windows balloon notification (built-in .NET classes). Silently skipped elsewhere."""
    if sys.platform != "win32":
        return
    t, b = (x.replace("'", "’")[:240] for x in (title, body))
    ps = ("Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
          "$n = New-Object System.Windows.Forms.NotifyIcon; $n.Icon = [System.Drawing.SystemIcons]::Information; "
          f"$n.Visible = $true; $n.ShowBalloonTip(20000, '{t}', '{b}', 'Info'); Start-Sleep -Seconds 21; $n.Dispose()")
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        pass


class Alerts:
    def __init__(self, quiet: bool = False):
        self.notifier = Notifier({"min_level": "INFO"})
        self.quiet = quiet

    def send(self, title: str, body: str, kind: str, extra: dict | None = None, push: bool = True) -> None:
        stamp = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")
        print(f"[{stamp}] {title}\n    {body}", flush=True)
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a") as f:
            f.write(json.dumps({"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": kind,
                                "title": title, "body": body, "pushed": bool(push and not self.quiet),
                                **(extra or {})}, default=float) + "\n")
        if push and not self.quiet:
            desktop(title, body)
            self.notifier.send("WARNING", title, body)


def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")                   # write then swap: a crash mid-save never leaves half a file
    tmp.write_text(json.dumps(st, indent=1))
    os.replace(tmp, STATE)


# =============================================================================== optional execution on Capital.com
def trade(ex, key: str, name: str, target: float, usd: float, reason: str, stop_frac: float | None = None) -> None:
    """Move the user's Capital.com position toward the target; every order needs their typed YES (bot/capital_com.py).
    target is a fraction of the allocation: 0..1 for bitcoin, -1/0/+1 for US Tech 100. stop_frac, if given, attaches a
    resting stop-loss at that fraction of the price from the entry."""
    if ex is None:
        return
    try:
        epic = ex.cfg["epics"][key]
        rules, price = ex.rules(epic)
        ex.target(name, epic, target * usd / price, price, rules, reason, stop_frac=stop_frac)
    except Exception as e:                                  # never let trading errors stop the alerts
        print(f"  Capital.com ({name}): {type(e).__name__}: {e}", flush=True)


# =============================================================================== passes
def btc_pass(st: dict, out: Alerts, usd: float, now_utc: pd.Timestamp, force: bool = False, ex=None) -> None:
    """Once per UTC day, after 00:10 UTC, when the previous day's bar is published."""
    today = str(now_utc.date())
    if not force and (st.get("btc_checked") == today or (now_utc.hour, now_utc.minute) < (0, 10)):
        return
    b = btc_target()
    want_day = str((now_utc.normalize() - pd.Timedelta(days=1)).date())
    if b["date"] < want_day and not force:
        return                                              # the source has not published yesterday's bar yet
    prev = st.get("btc_share")
    if (st.get("btc_logged") or [None])[0] != b["date"] or st["btc_logged"][1] != b["share"]:   # once per bar and target
        D.safely(lambda: D.append(D.bitcoin(b, prev, CT.FORWARD_DATA / "yahoo_BTC-USD.csv")))
        st["btc_logged"] = [b["date"], b["share"]]
    title, body = btc_message(prev, b, usd)
    changed = prev is not None and abs(prev - b["share"]) > 1e-9
    out.send(title, body, "btc", {"share": b["share"], "prev": prev, "bar": b["date"]}, push=changed or prev is None)
    st["btc_share"], st["btc_checked"] = b["share"], today
    from bestbot_core import altcoins, live                 # here: they import this module
    money = altcoins.order_money(usd, b["share"], live.LOT_BTC * b["close"])
    trade(ex, "bitcoin", "Bitcoin trend", b["share"], money, f"target {b['share']:.0%} after the {b['date']} close")


def us100_pass(st: dict, out: Alerts, usd: float, feed, now_ny: pd.Timestamp, ex=None, stop_k: float = 0.0) -> None:
    day = now_ny.tz_localize(None).normalize()
    if st.get("us_day") != str(day.date()):                 # a new New York day
        st.update({"us_day": str(day.date()), "us_done": [], "us_pos": 0, "us_close_sent": False,
                   "us_info_sent": False, "us_entry_bar": None, "us_entry_sigma": None, "us_last_bar": None})
    if not P.YahooMinuteFeed.trading_day(day):
        return
    if not st["us_info_sent"]:
        stop_note = f" Protective stop on: {stop_k:g} x the day's band from each entry." if stop_k else ""
        out.send("US Tech 100: trading day", "Checks every 30 minutes from 10:00 to 15:30 New York "
                 f"(16:00-21:30 Paris); close by 16:00 NY.{stop_note}", "us_info", push=False)
        st["us_info_sent"] = True
    eng = US100(feed, pos=st["us_pos"], stop_k=stop_k, entry_bar=st.get("us_entry_bar"),
                entry_sigma=st.get("us_entry_sigma"), last_bar=st.get("us_last_bar"))
    caught_up, last_sigma = False, None
    for k in P.CHECKS:
        t = P.check_time(k)
        if t in st["us_done"]:
            continue
        due = day + pd.Timedelta(minutes=570 + k + 1)
        now = now_ny.tz_localize(None)
        if now < due or not feed.ready(SYMBOL, day, k):
            break
        eng.last_inputs = None
        res = eng.check(day, k)
        D.safely(lambda: D.append(D.us100(day, k, eng, res, now_ny, due)))
        st["us_done"].append(t)
        st.update({"us_pos": eng.pos, "us_entry_bar": eng.entry_bar, "us_entry_sigma": eng.entry_sigma,
                   "us_last_bar": eng.last_bar})
        if res is None:
            continue
        old, new, info = res
        last_sigma = info["sigma"]
        late = now - due > LATE
        if info.get("stopped"):
            bar, fill, level = info["stopped"]
            out.send(f"US Tech 100: protective stop hit ({WORD[old].lower()} closed)",
                     f"QQQ touched the stop at {level:.2f} around {minute_time(bar)} New York. Your resting stop order "
                     f"should have closed the position; if it has not, close it now. {FOOT}", "us100_stop",
                     {"old": old, "level": level}, push=not late)
            old = 0
            if new == 0 and not late:                       # the broker's stop has normally closed it: close any rest
                trade(ex, "us100", "US Tech 100 momentum", 0, usd, "protective stop hit (QQQ)")
        if new != old:
            title, body = us100_message(old, new, info, usd, stop_k)
            if late:
                title += f" (check of {t} NY, sent late)"
            out.send(title, body, "us100", {"old": old, "new": new, **{k2: v for k2, v in info.items() if k2 != "stopped"}},
                     push=not late)
            caught_up = caught_up or late
            if not late:
                trade(ex, "us100", "US Tech 100 momentum", new, usd, f"{info['time']} New York check: target {WORD[new]}",
                      stop_frac=stop_k * info["sigma"] if stop_k and new != 0 else None)
    if caught_up:
        out.send(f"US Tech 100: current target {WORD[st['us_pos']]}", "Caught up after a restart; "
                 "follow the latest target only.", "us100_catchup")
        if now_ny.tz_localize(None) < day + pd.Timedelta(hours=15, minutes=45):
            frac = stop_k * (st.get("us_entry_sigma") or last_sigma or 0.0) if stop_k and st["us_pos"] else None
            trade(ex, "us100", "US Tech 100 momentum", st["us_pos"], usd, "current target after a restart",
                  stop_frac=frac or None)
    close_due = day + pd.Timedelta(hours=15, minutes=45)
    if st["us_pos"] != 0 and now_ny.tz_localize(None) >= close_due and not st["us_close_sent"]:
        out.send(f"US Tech 100: CLOSE your {WORD[st['us_pos']].lower()} before 16:00 NY (22:00 Paris)",
                 f"End of day: the strategy holds nothing overnight. {FOOT}", "us100_close", {"old": st["us_pos"]})
        st["us_pos"], st["us_close_sent"], st["us_entry_bar"], st["us_entry_sigma"] = 0, True, None, None
        trade(ex, "us100", "US Tech 100 momentum", 0, usd, "end of day: nothing is held overnight")


def archive_pass(st: dict, now_ny: pd.Timestamp, startup: bool) -> None:
    """Saves QQQ minute bars for the variant paper test (bot/variant_paper.py): at start-up, and once a day after
    16:20 New York once the session is complete. Paper only; it never changes the alerts."""
    day = str(now_ny.date())
    late = (now_ny.hour, now_ny.minute) >= (16, 20)
    if not (startup or (late and st.get("archive_day") != day)):
        return
    from bot import variant_paper as VP
    r = VP.save_minutes(now_ny)
    if late and (r["saved"] or r["note"] == "up to date"):
        st["archive_day"] = day
    if r["saved"]:
        print(f"  Variant paper test: saved QQQ minute bars for {', '.join(r['saved'])}.", flush=True)


def check_freeze(out: Alerts) -> None:
    try:
        cfg = CT.config()
        fp = CT.fingerprints()
        if fp["rules_sha256"] != cfg["rules_sha256"] or fp["tracker_sha256"] != cfg["tracker_sha256"]:
            out.send("Bitcoin rule code changed since the freeze", "The bitcoin targets no longer match the "
                     "frozen rules of the paper test. Do not trade them until this is resolved.", "freeze")
    except SystemExit:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--once", action="store_true", help="show the current targets and exit")
    ap.add_argument("--test", action="store_true", help="send a test notification and exit")
    cfg = {"btc_usd": 25.0, "us100_usd": 25.0}
    if SETTINGS.exists():
        cfg.update(json.loads(SETTINGS.read_text()))
    ap.add_argument("--btc-usd", type=float, default=float(cfg["btc_usd"]))
    ap.add_argument("--us100-usd", type=float, default=float(cfg["us100_usd"]))
    ap.add_argument("--quiet", action="store_true", help="console and log only (no Windows or webhook notification)")
    ap.add_argument("--execute", action="store_true",
                    help="also offer each trade as an order on your Capital.com account (you confirm every order)")
    ap.add_argument("--i-understand-live-risk", action="store_true", dest="live_flag",
                    help='one of the three switches real-money mode needs (with "mode": "live" and the environment variable)')
    a = ap.parse_args(argv)
    out = Alerts(quiet=a.quiet)
    if a.test:
        out.send("Test alert", "If you can read this, alerts reach you.", "test")
        n = out.notifier
        if n.webhook and n.last_error:                      # BestBot (2026-12-07): say whether it was delivered
            raise SystemExit(f"The test alert did NOT reach the webhook: {n.last_error}.")
        if n.webhook:
            print(f"The webhook accepted the test alert (HTTP {n.last_status}).", flush=True)
        elif not a.quiet:
            print("No webhook is set (QTR_WEBHOOK_URL), so the alert went only to this PC.", flush=True)
        return
    check_freeze(out)
    a.stop_k = us100_stop_setting()
    ex = connect(a) if a.execute else None
    st, feed = load_state(), FEED or P.YahooMinuteFeed()
    what = "orders need your typed YES" if ex else "no orders are placed"
    stop = f" (protective stop {a.stop_k:g} sigma)" if a.stop_k else ""
    print(f"Trade alerts | bitcoin ${a.btc_usd:,.0f}, US Tech 100 ${a.us100_usd:,.0f}{stop} | {what} | Ctrl+C to stop",
          flush=True)
    try:
        loop(a, st, out, feed, ex)
    except KeyboardInterrupt:
        save_state(st)
        print("Stopped." + ("" if ex else " (No orders were placed.)"), flush=True)


def us100_stop_setting() -> float:
    """config/capital.json "us100_stop_sigma": 0 = off (default); 1 = the stop chosen in iteration 24."""
    from bot import capital_com as CC
    try:
        return max(float(CC.load_config().get("us100_stop_sigma") or 0.0), 0.0)
    except (ValueError, OSError):
        return 0.0


def connect(a):
    """Capital.com executor (bot/capital_com.py): demo or, with all three switches, the real account."""
    from bot import capital_com as CC
    cfg = CC.load_config()
    try:
        env_name = CC.environment(cfg, a.live_flag)
    except CC.LiveNotAuthorized as e:
        raise SystemExit(f"Not connected: {e}")
    missing = [k for k, v in cfg["epics"].items() if not v]
    if missing:
        raise SystemExit(f"Set the Capital.com epic for {', '.join(missing)} in config/capital.json first. Find them "
                         'with: TradeBot.exe capital --find "US Tech 100" (and --find Bitcoin).')
    api = CC.CapitalCom(env_name)
    api.login()
    print(f"Connected to the Capital.com {env_name.upper()} server. Every order is shown first and needs your typed YES"
          f"{'' if not cfg.get('auto_exit') else ' (closing positions is automatic: auto_exit is on)'}.", flush=True)
    for n in CC.check_account(api):
        print("  NOTE:", n)
    ex = CC.Executor(api, cfg, notify=(lambda t, b: None) if a.quiet else desktop)
    ex.guard = lambda: shared_config.against_main(json.loads(CC.SHARED.read_text(encoding="utf-8")), requests.get)
    why = ex.guard()
    if why:
        print(f"  NOTE: no new positions: {why}. Exits still go through.", flush=True)
    return ex


def loop(a, st: dict, out: Alerts, feed, ex=None) -> None:
    next_try = {"bitcoin": 0.0, "US Tech 100": 0.0, "minute archive": 0.0}
    backoff = {"bitcoin": 600, "US Tech 100": 60, "minute archive": 900}   # seconds before retrying after a failure
    first = True
    while True:
        now_utc = pd.Timestamp.now(tz="UTC")
        force_btc = a.once or (ex is not None and first)       # with execution: reconcile bitcoin at start-up
        for name, fn in (("bitcoin", lambda: btc_pass(st, out, a.btc_usd, now_utc, force=force_btc, ex=ex)),
                         ("US Tech 100", lambda: us100_pass(st, out, a.us100_usd, feed, now_utc.tz_convert(NY), ex,
                                                           getattr(a, "stop_k", 0.0))),
                         ("minute archive", lambda: archive_pass(st, now_utc.tz_convert(NY), first))):
            if time.time() < next_try[name]:
                continue
            try:
                fn()
            except Exception as e:                           # network or data source failure: retry later
                next_try[name] = time.time() + backoff[name]
                print(f"  {name}: data not available ({type(e).__name__}: {e}); retrying in "
                      f"{backoff[name] // 60} min", flush=True)
        if ex is not None:
            try:
                ex.recheck_doubles()
            except Exception as e:                           # looked at again on the next pass
                print(f"  Capital.com: {type(e).__name__}: {e}", flush=True)
        save_state(st)
        first = False
        if a.once:
            ny = now_utc.tz_convert(NY)
            if not P.YahooMinuteFeed.trading_day(ny.tz_localize(None).normalize()):
                print("  US Tech 100: no full NYSE session today (weekend, holiday or early close).")
            else:
                print(f"  US Tech 100: current target {WORD[st.get('us_pos', 0)]} "
                      f"({len(st.get('us_done', []))} of {len(P.CHECKS)} checks done today).")
            return
        time.sleep(POLL)


if __name__ == "__main__":
    main()
