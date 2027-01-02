"""BestBot live signals (2026-12-07): the tested trade alerts (bot/alerts.py, copied unchanged), with position sizes
from your leverage profile and the cost protections the research supports.

  - Sizes: bitcoin position = account x bitcoin weight x bitcoin leverage. US Tech 100 position = account x
    (1 - weight) x US leverage. The profile also sets the US Tech 100 protective stop.
  - The alert texts give the leverage, the margin, and the size in Capital.com's minimum steps: 0.001 US Tech 100
    contract, 0.0001 BTC. A size below one step is flagged "skip", because it can't be traded.
  - Spread filter. US Tech 100 intraday momentum breaks even at about 2.2 bp per side, a spread of about 4.4 bp
    (ALERTS.md, iteration 4). So no new position opens when the spread is wider than max_spread_bp (config/bot.json:
    3 bp for US Tech 100, 50 bp for bitcoin). Exits are never blocked. With --execute the live spread is read from
    Capital.com; the alerts state the limit in index points.
  - Orders on Capital.com (--execute): every order is shown and needs your typed YES. They also need a console where
    you can type, so a hosted or unattended copy never places orders. Real money needs the three live switches of
    bot/capital_com.py, and the limits in config/capital.json apply.
  - One copy at a time: a running copy holds state/bestbot.lock, and a second copy refuses to start. A copy running in
    the background stops cleanly when state/STOP appears ('BestBot stop').
  - Scheduled runs (BESTBOT_SCHEDULED=1, the GitHub Actions workflow): each run is one pass (--once), started up to
    tens of minutes late, so an alert counts as on time for 45 minutes after its check instead of 5. The workflow
    itself keeps runs one at a time, so no lock is taken.
  - Live-trading safeguards (2026-12-07). bot/capital_com.py has the execution records, the worst-case loss limits
    and the daily loss stop.
      - Alerts give each trade's worst case for the size they state: at the stop-loss for US Tech 100; for bitcoin,
        which has no stop, a repeat of its worst day. They say "skip" above your limit.
      - In bracket mode, once the alerted US Tech 100 trades of the day have lost daily_loss_stop (model prices), no
        more are alerted that day.
      - With --execute, the daily loss stop and stop-loss warnings also go to your phone if QTR_WEBHOOK_URL is set.
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from bot.capital_com import STOCK_WORST_DAY_PCT

ROOT = Path(__file__).resolve().parents[1]
BOT_CONFIG = ROOT / "config" / "bot.json"
PROFILE_FILE = ROOT / "config" / "profiles.json"
LOCK = ROOT / "state" / "bestbot.lock"
STOP = ROOT / "state" / "STOP"
RUNS = ROOT / "logs" / "runs.jsonl"                # one record per hosted run (run_record)
BACKGROUND_LOG = ROOT / "logs" / "background.log"
LOT_US, LOT_BTC = 0.001, 0.0001         # Capital.com's minimum trade sizes (its market pages, 2026-12-07)
NDX_PER_QQQ = 41.1                      # US Tech 100 points per QQQ dollar (HistData vs Yahoo closes, 2026-11-13)
SPREAD_DEFAULTS = {"us100": 3.0, "bitcoin": 50.0, "ETH-USD": 50.0, **dict.fromkeys(STOCK_WORST_DAY_PCT, 35.0),
                   "XRP-USD": 75.0, "QQQ": 15.0}   # XRP's real spread
# is 50 bp at every hour (1,830 minutes on the account, 24 Dec 2026): a 50 bp limit refused half of its orders by chance
EU_CRYPTO_CAP = 2
SCHEDULED_LATE_MIN = 45                 # scheduled runs (BESTBOT_SCHEDULED=1) start minutes late; alerts still go out
_ORIG: dict = {}                        # bot.alerts' own functions, so repeated runs in one process never stack patches


def _orig(A, name: str):
    if name not in _ORIG:
        _ORIG[name] = getattr(A, name)
    return _ORIG[name]


def settings(profile: str | None = None, account: float | None = None) -> dict:
    """The profile's weights and leverages, with your account size. "btc_leverage" in config/bot.json, if set,
    replaces the configured profile's bitcoin leverage; a profile chosen with --profile keeps its own. Since
    2026-12-07 you run balanced with bitcoin at 1:1, because of Capital.com's overnight fee on leveraged crypto
    ('BestBot leverage' keeps both on paper)."""
    cfg = json.loads(BOT_CONFIG.read_text())
    name = profile or cfg.get("profile", "conservative")
    profs = json.loads(PROFILE_FILE.read_text())["profiles"]
    if name not in profs:
        raise SystemExit(f"Unknown profile {name!r}. Choose one of: {', '.join(profs)} (config/bot.json).")
    p = dict(profs[name])
    p["profile_lev_btc"], p["btc_leverage_set"] = p["lev_btc"], False
    lev = cfg.get("btc_leverage")
    if profile is None and lev is not None:
        if isinstance(lev, bool) or not isinstance(lev, (int, float)) or not 0 < lev <= 5:
            raise SystemExit(f"btc_leverage in config/bot.json must be a number above 0 (1 = no leverage), not {lev!r}.")
        p["lev_btc"], p["btc_leverage_set"] = (int(lev) if float(lev).is_integer() else float(lev)), True
    # BESTBOT+ (2026-12-07): "btc_weight" replaces the profile's bitcoin weight and "alt_coins" ({"ETH-USD": 0.075,
    # ...}) adds coins on bitcoin's trend rule at 1:1 (bestbot_core/altcoins.py, alerts only). US Tech 100 gets the
    # rest: 1 - bitcoin - coins. Like btc_leverage, they apply to the configured profile only.
    alts = {}
    if profile is None:
        w = cfg.get("btc_weight")
        if w is not None:
            if isinstance(w, bool) or not isinstance(w, (int, float)) or not 0 < w <= 1:
                raise SystemExit(f"btc_weight in config/bot.json must be above 0 and at most 1, not {w!r}.")
            p["w_btc"] = float(w)
        from bestbot_core.altcoins import COINS
        for coin, cw in (cfg.get("alt_coins") or {}).items():
            if coin not in COINS:
                raise SystemExit(f"alt_coins in config/bot.json: {coin!r} isn't supported (only {', '.join(COINS)}).")
            if isinstance(cw, bool) or not isinstance(cw, (int, float)) or not 0 <= cw <= 1:
                raise SystemExit(f"alt_coins in config/bot.json: the weight of {coin} must be between 0 and 1.")
            if cw > 0:
                alts[coin] = float(cw)
    w_us = 1.0 - p["w_btc"] - sum(alts.values())
    if w_us < -1e-9:
        raise SystemExit("config/bot.json: btc_weight plus alt_coins add up to more than the whole account.")
    w_us = max(w_us, 0.0)
    if cfg.get("us100_exit_time", "16:00") not in ("16:00", "15:30"):
        raise SystemExit("us100_exit_time in config/bot.json must be \"16:00\" or \"15:30\".")
    acct = float(account if account is not None else cfg.get("account_usd", 100))
    slow = cfg.get("slow_us", 0) if profile is None else 0           # the slow QQQ holding (bestbot_core/slow_us.py)
    if isinstance(slow, bool) or not isinstance(slow, (int, float)) or not 0 <= slow <= 1:
        raise SystemExit(f"slow_us in config/bot.json must be between 0 (off) and 1, not {slow!r}.")
    stocks = cfg.get("stocks", 0) if profile is None else 0          # the 14-stock holding (bestbot_core/stock_hold.py)
    if isinstance(stocks, bool) or not isinstance(stocks, (int, float)) or not 0 <= stocks <= 1:
        raise SystemExit(f"stocks in config/bot.json must be between 0 (off) and 1, not {stocks!r}.")
    return {"profile": name, "account_usd": acct, **p, "max_spread_bp": {**SPREAD_DEFAULTS, **cfg.get("max_spread_bp", {})},
            "us100_exits": cfg.get("us100_exits", "rule"), "us100_target_r": float(cfg.get("us100_target_r", 3.0)),
            "us100_gap_filter": bool(cfg.get("us100_gap_filter", False)),
            "us100_exit_time": cfg.get("us100_exit_time", "16:00"), "alt_coins": alts, "w_us": w_us, "slow_us": float(slow),
            "stocks": float(stocks),
            "alt_usd": {c: acct * cw for c, cw in alts.items()},
            "btc_usd": acct * p["w_btc"] * p["lev_btc"], "us100_usd": acct * w_us * p["lev_us"]}


def leverage_text(usd: float, lev: float) -> str:
    return ("The size uses no leverage; keep your account's leverage setting as it is." if lev <= 1 else
            f"At {lev:g}:1 leverage (margin about ${usd / lev:,.2f}).")


def btc_lot_note(usd_target: float, price: float) -> str:
    if usd_target <= 0:
        return ""
    lot = LOT_BTC * price
    n = math.floor(usd_target / lot + 1e-9)
    if n == 0:
        # a target, not a trade: on a SELL the old "skip it" read as "keep your bitcoin" (2026-12-15)
        return (f"That's below Capital.com's smallest bitcoin trade (0.0001 BTC, about ${lot:,.2f}): at this account "
                "size, hold none (sell any you have).")
    return f"In Capital.com's minimum steps: hold {n * LOT_BTC:.4f} BTC in total (about ${n * lot:,.2f})."


def us_lot_note(usd: float, qqq_price: float, max_spread_bp: float) -> str:
    level = qqq_price * NDX_PER_QQQ
    lot = LOT_US * level
    n = math.floor(usd / lot + 1e-9)
    if n == 0:
        return (f"Your size (${usd:,.0f}) is below Capital.com's smallest US Tech 100 trade (0.001 contract, about "
                f"${lot:,.2f}): skip this trade at this account size.")
    return (f"In Capital.com's minimum steps: {n * LOT_US:.3f} US Tech 100 contract (about ${n * lot:,.2f}). Enter only "
            f"if the spread is under about {max_spread_bp / 1e4 * level:.0f} points.")


def us_stop_points_note(frac: float, qqq_price: float) -> str:
    """The protective stop in US Tech 100 points, the unit the Capital.com app takes for a stop-loss distance."""
    return (f"On Capital.com, set the stop-loss about {frac * qqq_price * NDX_PER_QQQ:.0f} points from your entry "
            f"({frac:.2%}).")


def us_lots(usd: float, qqq_price: float) -> tuple[int, float]:
    """(whole 0.001 US Tech 100 steps that fit in usd, the index level)."""
    level = qqq_price * NDX_PER_QQQ
    return math.floor(usd / (LOT_US * level) + 1e-9), level


def us_risk_note(frac: float, usd: float, qqq_price: float, max_spread_bp: float, cfg: dict | None = None
                 ) -> tuple[str, bool]:
    """The alerted trade's worst case at its stop-loss for the size the alert gives, with the widest spread the filter
    allows and the slippage allowance of config/capital.json. (sentence, above max_trade_risk_usd)."""
    from bot import capital_com as CC
    cfg = cfg if cfg is not None else CC.load_config()
    n, level = us_lots(usd, qqq_price)
    if n == 0:
        return "", False
    risk = CC.stop_risk_usd(n * LOT_US, 1.0, frac * level, max_spread_bp / 1e4 * level, level, cfg)
    limit = float(cfg.get("max_trade_risk_usd") or 0.0)
    if limit > 0 and risk > limit + 1e-9:
        return (f"Its worst case at the stop-loss, about ${risk:,.2f}, is above your limit of ${limit:,.2f} "
                "(max_trade_risk_usd in config/capital.json): skip this trade."), True
    lim = f"your limit ${limit:,.2f}" if limit > 0 else "no limit set"
    return f"Worst case at the stop-loss: about ${risk:,.2f} with the spread and a slippage allowance ({lim}).", False


def btc_risk_note(usd_target: float, price: float, max_spread_bp: float, cfg: dict | None = None) -> str:
    """Bitcoin has no stop-loss in this strategy: the alerted position's loss if bitcoin repeated its worst day."""
    from bot import capital_com as CC
    cfg = cfg if cfg is not None else CC.load_config()
    n = math.floor(usd_target / (LOT_BTC * price) + 1e-9)
    if n == 0:
        return ""
    spread = max_spread_bp / 1e4 * price
    loss = CC.stress_loss_usd(n * LOT_BTC, 1.0, price, spread, cfg)
    cap = float(cfg.get("max_btc_stress_loss_usd") or 0.0)
    text = (f"No stop-loss in this strategy: a repeat of bitcoin's worst day "
            f"(-{float(cfg.get('btc_stress_drop_pct', 39.0)):g}%, 12 March 2020) would cost this position about "
            f"${loss:,.2f}")
    if cap > 0 and loss > cap + 1e-9:
        fit = math.floor(cap / CC.stress_loss_usd(LOT_BTC, 1.0, price, spread, cfg) + 1e-9)
        return text + (f", above your limit of ${cap:,.2f} (max_btc_stress_loss_usd in config/capital.json): hold at "
                       f"most {fit * LOT_BTC:.4f} BTC.")
    return text + (f" (your limit ${cap:,.2f})." if cap > 0 else ".")


def patch_alerts(A, s: dict) -> None:
    """Profile stop, leverage-aware texts with minimum-step sizes; the signal code itself is untouched."""
    from bestbot_core.altcoins import order_money, too_small
    btc_message, us100_message = _orig(A, "btc_message"), _orig(A, "us100_message")

    def btc_msg(prev, b, usd):
        title, body = btc_message(prev, b, usd)
        if title.startswith("Bitcoin: SELL") and too_small(usd, prev, LOT_BTC * b["close"]):
            title = f"Bitcoin: nothing to sell at your size (trend {b['share']:.0%}, was {prev:.0%})"
        body = body.replace("At 1:1, no leverage.", leverage_text(usd * b["share"], s["lev_btc"]))
        usd = order_money(usd, b["share"], LOT_BTC * b["close"])
        note = btc_lot_note(usd * b["share"], b["close"])
        if b["share"] > 0 and (prev is None or b["share"] > prev + 1e-9) and "hold none" not in note:
            risk = btc_risk_note(usd * b["share"], b["close"], s["max_spread_bp"]["bitcoin"])
            note = f"{note} {risk}".strip()
        if "hold none" in note and title.startswith("Bitcoin: BUY"):  # a BUY title over "hold none" invites a round-up
            title = f"Bitcoin: no trade at your size (trend {b['share']:.0%}, was {prev:.0%})"
        return title, body.replace(A.FOOT, f"{note} {A.FOOT}" if note else A.FOOT)

    def us_msg(old, new, info, usd, stop_k=0.0):
        title, body = us100_message(old, new, info, usd, stop_k)
        lev = s["lev_us"]
        if lev > 1:
            body = body.replace(f"Position worth ${usd:,.0f} at 1:1.",
                                f"Position worth ${usd:,.0f} at {lev:g}:1 leverage (margin about ${usd / lev:,.2f}).")
        if new != 0:
            note = us_lot_note(usd, info["price"], s["max_spread_bp"]["us100"])
            if stop_k and "skip this trade" not in note:
                note += f" {us_stop_points_note(stop_k * info['sigma'], info['price'])}"
                note += f" {us_risk_note(stop_k * info['sigma'], usd, info['price'], s['max_spread_bp']['us100'])[0]}"
            body = body.replace(A.FOOT, f"{note.strip()} {A.FOOT}")
        return title, body

    A.btc_message, A.us100_message = btc_msg, us_msg
    A.us100_stop_setting = lambda: float(s["us_stop_sigma"])


def spread_filter(A, s: dict) -> None:
    """With --execute: no new position when the live spread is wider than the limit. Exits always go through; a US
    Tech 100 reversal blocked by the spread still closes the old position."""
    trade = _orig(A, "trade")
    limits = s["max_spread_bp"]

    def filtered(ex, key, name, target, usd, reason, stop_frac=None):
        if ex is not None and target:
            try:
                epic = ex.cfg["epics"][key]
                snap = ex.api.market(epic).get("snapshot") or {}
                bid, offer = float(snap["bid"]), float(snap["offer"])
                mid = (bid + offer) / 2
                spread = (offer - bid) / mid * 1e4
                adds = key == "us100" or target * usd / mid > ex.holdings(epic)[0] + 1e-12
                if adds and spread > limits.get(key, float("inf")):
                    print(f"  {name}: no new position: the spread is {spread:.1f} bp, above BestBot's limit of "
                          f"{limits[key]:g} bp (the edge is too thin at that cost). Exits are never blocked.", flush=True)
                    if key == "us100":
                        trade(ex, key, name, 0, usd, f"{reason}; entry skipped for the spread", None)
                    return
            except Exception as e:                      # spread unknown: open nothing new
                print(f"  {name}: could not read the spread ({type(e).__name__}: {e}); no new position.", flush=True)
                if key == "us100":
                    trade(ex, key, name, 0, usd, f"{reason}; entry skipped (spread unknown)", None)
                return
        trade(ex, key, name, target, usd, reason, stop_frac)

    A.trade = filtered


def phone_alerts(A) -> None:
    """With --execute: the executor's important warnings (daily loss stop, a stop-loss missing or above the limit) go
    to the Windows notification and to your phone (QTR_WEBHOOK_URL), not only to the console."""
    connect = _orig(A, "connect")

    def connect_with_phone(a):
        ex = connect(a)
        if ex is not None and not getattr(a, "quiet", False):
            from bot.notifier import Notifier
            note = Notifier({"min_level": "INFO"})

            def alert(title: str, body: str) -> None:
                A.desktop(title, body)
                try:
                    note.send("WARNING", title, body)
                except Exception:
                    pass
            ex.alert = alert
        return ex

    A.connect = connect_with_phone


def stop_on_request(A) -> None:
    """A copy running in the background stops cleanly when state/STOP appears (checked after every pass)."""
    save = _orig(A, "save_state")

    def save_then_check(st):
        save(st)
        if STOP.exists():
            STOP.unlink(missing_ok=True)
            print("Stop requested: BestBot is stopping.", flush=True)
            raise KeyboardInterrupt

    A.save_state = save_then_check


def interactive() -> bool:
    """True only in a real console where someone can type (not a server, a service or a redirected input)."""
    if not sys.stdin or not sys.stdin.isatty():
        return False
    if sys.platform == "win32":                     # the NUL device also reports itself as a terminal on Windows
        import ctypes
        import msvcrt
        try:
            mode = ctypes.c_uint32()
            return bool(ctypes.windll.kernel32.GetConsoleMode(msvcrt.get_osfhandle(sys.stdin.fileno()),
                                                              ctypes.byref(mode)))
        except (OSError, ValueError, AttributeError):
            return False
    return True


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":                     # never os.kill on Windows: it would end the process
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)       # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259       # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def running() -> int | None:
    """Process id of another BestBot copy that is running signals, or None."""
    try:
        pid = int(json.loads(LOCK.read_text())["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return pid if pid != os.getpid() and pid_alive(pid) else None


def acquire(mode: str) -> None:
    other = running()
    if other:
        raise SystemExit(f"BestBot is already running (process {other}), probably in the background. Stop it first "
                         "(menu 9, or 'BestBot stop'), then start this one.")
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    LOCK.write_text(json.dumps({"pid": os.getpid(), "mode": mode,
                                "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}))


def release() -> None:
    try:
        if int(json.loads(LOCK.read_text())["pid"]) == os.getpid():
            LOCK.unlink()
    except (OSError, ValueError, KeyError, TypeError):
        pass


def run_record(started: datetime, error: BaseException | None, log: Path | None = None) -> None:
    """logs/runs.jsonl: the run's id, start and end, the US Tech 100 checks done today, the last bitcoin bar used,
    the alerts sent in the run, and its error if any."""
    try:
        from bot import alerts as A
        st = A.load_state()
        sent = [json.loads(x) for x in A.LOG.read_text().splitlines()[-50:]] if A.LOG.exists() else []
        sent = [r.get("kind") for r in sent if r.get("utc", "") >= started.isoformat(timespec="seconds")]
        log = log or RUNS
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a") as f:
            f.write(json.dumps({"run_id": os.environ.get("GITHUB_RUN_ID"), "start": started.isoformat(timespec="seconds"),
                                "end": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "us_checks_today": len(st.get("us_done", [])), "us_day": st.get("us_day"),
                                "btc_checked": st.get("btc_checked"), "alerts": sent,
                                "halt": bool(st.get("portfolio_breached")),
                                "error": None if error is None or isinstance(error, SystemExit) and not error.code
                                else f"{type(error).__name__}: {error}"}) + "\n")
    except Exception as e:                              # the record never breaks a run
        print(f"  run record not written ({type(e).__name__}: {e})", flush=True)


def run(argv: list[str], execute: bool = False) -> None:
    from bot import alerts as A
    args, profile, account = [], None, None
    it = iter(argv)
    for a in it:
        if a == "--profile":
            profile = next(it, None)
        elif a == "--account":
            account = float(next(it, "0"))
        else:
            args.append(a)
    s = settings(profile, account)
    if execute:
        if not interactive():
            raise SystemExit("Orders need a console where you can type YES; this copy runs unattended, so it only "
                             "sends alerts. Run 'execute' from BestBot.exe on your PC instead.")
        args.append("--execute")
    scheduled = os.environ.get("BESTBOT_SCHEDULED") == "1"
    started = datetime.now(timezone.utc)
    if scheduled:                                   # GitHub Actions: short runs, one at a time by the workflow itself
        import pandas as pd
        A.LATE = pd.Timedelta(minutes=SCHEDULED_LATE_MIN)
    else:
        acquire("execute" if execute else "alerts")
    STOP.unlink(missing_ok=True)                    # an old stop request must not end this run
    try:
        stop = " with the 1-sigma stop" if s["us_stop_sigma"] else ""
        set_ = " (btc_leverage)" if s.get("btc_leverage_set") else ""
        alts = "".join(f", {w:.1%} {c.split('-')[0]} at 1:1" for c, w in s.get("alt_coins", {}).items())
        gap = ", opening-gap filter" if s.get("us100_gap_filter") else ""
        print(f"BestBot | profile {s['profile']}: {s['w_btc']:.0%} bitcoin at {s['lev_btc']}:1{set_}{alts}, "
              f"{s.get('w_us', 1 - s['w_btc']):.0%} US Tech 100 at {s['lev_us']}:1{stop}{gap} | account "
              f"${s['account_usd']:,.0f} | spread limits {s['max_spread_bp']['us100']:g} bp / "
              f"{s['max_spread_bp']['bitcoin']:g} bp", flush=True)
        if execute:
            from bot import capital_com as CC
            if CC.load_config().get("auto_trade"):
                print("AUTOMATIC TRADING ON (auto_trade in config/capital.json): orders go out without asking you, "
                      "within your limits, and each one is sent to your phone. Set it to false to confirm each order "
                      "again.", flush=True)
        if s["lev_btc"] > EU_CRYPTO_CAP:
            print(f"Note: bitcoin at {s['lev_btc']}:1 is above the EU retail limit of {EU_CRYPTO_CAP}:1; your account may "
                  "not allow it.", flush=True)
        patch_alerts(A, s)
        spread_filter(A, s)
        stop_on_request(A)
        if scheduled:                               # the hosted copy: one "still running" summary a day (2026-12-09)
            from bestbot_core import daily_summary, intents
            if daily_summary.enabled():
                daily_summary.install(A, s)
            intents.install(A, s)                   # its would-be orders, for the phone app (2026-12-15)
        from bestbot_core import backup_prices      # bitcoin prices: Coinbase fills the days Yahoo misses (2026-12-09)
        A.CT.fetch_forward = backup_prices.with_backup(getattr(A.CT.fetch_forward, "__wrapped__",
                                                               A.CT.fetch_forward))
        from bestbot_core import altcoins
        altcoins.wrap_btc_pass(A, s)                 # BESTBOT+: ether / XRP alerts after the bitcoin check (if set)
        if s.get("alt_usd"):
            print("Also on bitcoin's trend rule (the phone app places these; this PC only alerts): " + ", ".join(
                f"{altcoins.COINS[c]['name']} ${u:,.2f}" for c, u in s["alt_usd"].items()) + ".", flush=True)
        A.connect = _orig(A, "connect")
        if execute:
            phone_alerts(A)
        A.us100_pass = _orig(A, "us100_pass")
        if s["us100_exits"] == "bracket":               # iteration 25: stop-loss + take-profit, no other exits
            from bestbot_core import brackets
            A.us100_pass = brackets.make_pass(s, s["us100_target_r"])
            print(f"US Tech 100 trades come with a stop-loss and a 1:{s['us100_target_r']:g} take-profit.", flush=True)
        from bestbot_core import events                 # Fed-day and pre-holiday trades (iteration 33, 2026-12-14)
        events.wrap_us_pass(A, s)
        from bestbot_core import data_quality, portfolio_risk   # the brief's data gate and portfolio halt (2026-12-14)
        data_quality.wrap(A, s)
        portfolio_risk.guard_alerts(A)
        from bestbot_core import slow_us
        slow_us.wrap(A, s)                              # the slow QQQ holding, off unless slow_us is set (iteration 48)
        from bestbot_core import stock_hold
        stock_hold.wrap(A, s)                           # the 14-stock holding, off unless stocks is set (2027-01-02)
        if portfolio_risk.halted():
            print(f"PORTFOLIO HALT ON: {portfolio_risk.halted()['reason']}. Entry alerts are marked; delete "
                  "state/portfolio_halt.json to resume.", flush=True)
        if scheduled and os.environ.get("BESTBOT_ONTIME") == "1":
            from bestbot_core import on_time            # started before the half hour: waits for its bar (2026-12-23)
            if not on_time.prepare(A):
                return
        A.main(["--btc-usd", f"{s['btc_usd']:.2f}", "--us100-usd", f"{s['us100_usd']:.2f}", *args])
    except SystemExit as e:                         # the copied alerts name TradeBot.exe in their messages
        if isinstance(e.code, str):
            raise SystemExit(e.code.replace("TradeBot.exe", "BestBot.exe")) from None
        raise
    finally:
        release()
        if scheduled:                                   # one record per hosted run (2026-12-14)
            run_record(started, sys.exc_info()[1])
