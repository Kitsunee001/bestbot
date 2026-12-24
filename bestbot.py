"""BestBot: bitcoin trend + US Tech 100 intraday momentum, sized by the leverage profile you choose.

Double-click BestBot.exe for a menu. From a shortcut, a terminal or a server, run `BestBot <command> [options]`:

  alerts     live trade signals with your profile's position sizes (keep it running; Ctrl+C stops it)
  execute    the same, plus orders on your Capital.com account that you confirm one by one (needs a console)
  paper      paper results of every profile since 2026-12-07 (saves the latest minute bars first)
  report     the backtest report: leverage, optimization, risk (BACKTEST_REPORT.md)
  settings   your profile, account size and position sizes
  capital    Capital.com connection status (reads only, never orders). --ready checks everything an order needs, also
             without orders; --test-order us100 opens the smallest position after your YES, measures it and closes it.
             --live-config uses the separate real-money settings (config/live_execution.json, off): LIVE_EXECUTION.md
  config     this computer's settings against the shared ones on GitHub; config --update takes the shared ones
  demo-test  the whole order path on a Capital.com DEMO account: asks for its API details, saves none of them
  live-test  one smallest order on your REAL account, opened and closed: asks for its API details and saves none of them
  background run the live signals in the background on this PC (alerts only; survives closing the window)
  status     is the background copy running? Its latest log lines
  stop       stop the background copy cleanly
  replay     test: run a past day's saved data through the live alert code (--day YYYY-MM-DD, --send for Discord)
  performance  your trades by market: win rate, profit factor, average R:R, drawdown, net P/L, execution quality
             (reads Capital.com's history; --offline skips it)
  leverage   paper comparison of bitcoin at 1:1 vs 2:1 since 2026-12-07, with Capital.com's overnight fee
  all        every strategy that worked: the combined backtest, today's targets and paper results
             (paper only; your live settings don't change)
  mix        paper test since 2026-12-07: 60% volatility-managed index basket + 40% bitcoin trend, both at 1:1
             (iteration 29's best mix; paper only; --offline skips the data update)
  flat1530   paper test since 2026-12-15: US Tech 100 brackets out at 15:30 vs the live 16:00 (iteration 34's lead)
  risk       portfolio risk: correlations (20/60/90 days), exposure and worst cases at today's targets, halt status
  halt-reset remove the portfolio halt (state/portfolio_halt.json) so entry alerts and orders resume
  check      self-test: the libraries load inside this build
  backtest   re-run the backtest (from the source folder, which has the minute data)

Options for alerts and execute: --profile conservative|balanced|aggressive|reference_1x, --account 100, --once,
--quiet. Settings live in config/bot.json (profile, account) and config/capital.json (Capital.com limits).

Nothing places a real-money order without the three live switches and your typed YES, unless you set
"auto_trade": true in config/capital.json (then every order goes out within your limits and is sent to your phone). Both strategies are
unvalidated; their paper tests started on 2026-12-07. This is research, not investment advice.
"""
from __future__ import annotations

import importlib
import os
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path

os.environ["BESTBOT_STARTED_UTC"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")   # decision log

MENU = [
    ("1", "Live trade signals with your profile (keep the window open)", "alerts", []),
    ("2", "Live signals + orders on Capital.com (you confirm every order, unless auto_trade is on)", "execute", []),
    ("3", "Paper results of every profile since 2026-12-07", "paper", []),
    ("4", "Backtest report: leverage, optimization, risk", "report", []),
    ("5", "Settings: profile, account and position sizes", "settings", []),
    ("6", "Capital.com connection status (reads only)", "capital", ["--status"]),
    ("7", "Host on this PC: run the signals in the background (alerts only)", "background", []),
    ("8", "Background copy: status and latest log", "status", []),
    ("9", "Background copy: stop", "stop", []),
    ("10", "Performance by market: win rate, profit factor, R:R, drawdown, P/L, slippage", "performance", []),
    ("11", "Bitcoin 1:1 vs 2:1 on paper, with Capital.com's overnight fee (live unchanged)", "leverage", []),
    ("12", "Paper: 60% index basket + 40% bitcoin trend, both at 1:1 (iteration 29)", "mix", []),
    ("13", "Every strategy that worked: backtest, targets now, paper (iterations 1-31)", "all", []),
    ("14", "Paper: US Tech 100 out at 15:30 vs the live 16:00 (iteration 34)", "flat1530", []),
    ("15", "Portfolio risk: correlations, exposure, worst cases, halt status", "risk", []),
]
LIVE_PHRASE = "I UNDERSTAND THE RISK"


def _for_the_packager():
    """Never called: names the modules so the packager bundles them and the libraries they use."""
    import bestbot_core.backtest, bestbot_core.engines, bestbot_core.live, bestbot_core.paper  # noqa: F401
    import bestbot_core.portfolio, bestbot_core.brackets, bestbot_core.replay, bestbot_core.performance  # noqa: F401
    import bestbot_core.btc_leverage, bestbot_core.mix_paper, bestbot_core.allstrats  # noqa: F401
    import bestbot_core.events, bestbot_core.flat1530_paper  # noqa: F401
    import bestbot_core.data_quality, bestbot_core.portfolio_risk  # noqa: F401
    import bot.alerts, bot.capital_com, bot.variant_paper  # noqa: F401


def live_flag(args: list[str]) -> list[str]:
    """With "mode": "live" in config/capital.json, the --i-understand-live-risk switch is typed each time."""
    import json
    from bot import capital_com as CC
    p = CC.CONFIG
    if "--i-understand-live-risk" in args or not p.exists() or json.loads(p.read_text()).get("mode") != "live":
        return args
    if not sys.stdin or not sys.stdin.isatty():
        return args
    print(f'config/{p.name} is set to "mode": "live" (REAL MONEY).')
    typed = input(f"Type {LIVE_PHRASE} to switch on real-money mode for this session (anything else cancels): ")
    return args + ["--i-understand-live-risk"] if typed.strip() == LIVE_PHRASE else args


def cmd_settings(args):
    from bestbot_core import live
    s = live.settings()
    stop = "1-sigma stop" if s["us_stop_sigma"] else "no stop"
    print(f"Profile: {s['profile']}  |  account ${s['account_usd']:,.2f}  (change them in config/bot.json)")
    print(f"  Bitcoin: {s['w_btc']:.0%} of the account at {s['lev_btc']}:1 -> positions up to ${s['btc_usd']:,.2f}"
          f" (margin up to ${s['btc_usd'] / s['lev_btc']:,.2f})")
    if s.get("btc_leverage_set"):
        print(f"    (bitcoin leverage from btc_leverage in config/bot.json; the {s['profile']} profile itself uses "
              f"{s['profile_lev_btc']}:1. For no overnight fee, Capital.com's leverage for cryptocurrencies must be 1:1 "
              "too: you set that in Capital.com.)")
    from bestbot_core.altcoins import COINS
    for coin, usd in s.get("alt_usd", {}).items():
        print(f"  {COINS[coin]['name']}: {s['alt_coins'][coin]:.1%} of the account at 1:1 on bitcoin's trend rule -> "
              f"positions up to ${usd:,.2f} (alerts only: you place these trades yourself)")
    gap = ", opening-gap filter on" if s.get("us100_gap_filter") else ""
    print(f"  US Tech 100: {s.get('w_us', 1 - s['w_btc']):.0%} at {s['lev_us']}:1, {stop}{gap} -> positions of "
          f"${s['us100_usd']:,.2f} (margin ${s['us100_usd'] / s['lev_us']:,.2f})")
    print("  Capital.com orders are also capped by max_order_usd / max_total_usd in config/capital.json.")
    from bot import capital_com as CC
    c = CC.load_config()
    print(f"  Safeguards (config/capital.json): worst case per trade at the stop-loss ${float(c['max_trade_risk_usd']):,.2f}"
          f" (max_trade_risk_usd; spread, {float(c['stop_slippage_bp']):g} bp slippage allowance and"
          f" {float(c['fx_fee_pct']):g}% conversion fee included); bitcoin, which has no stop-loss, may lose at most"
          f" ${float(c['max_btc_stress_loss_usd']):,.2f} if it repeated its worst day (-{float(c['btc_stress_drop_pct']):g}%)"
          f"; daily loss stop {float(c['daily_loss_stop']):,.2f} in your account's currency (daily_loss_stop).")


def cmd_config(args):
    """This computer's config/bot.json against the shared one on GitHub; --update replaces it and keeps a copy."""
    import json
    import requests
    from bot import capital_com as CC
    from bot import shared_config as SC
    mine = json.loads(CC.SHARED.read_text(encoding="utf-8"))
    r = requests.get(SC.URL, timeout=20)
    r.raise_for_status()
    theirs = r.json()
    print(f"This computer: revision {mine.get('revision')} ({SC.fingerprint(mine)}). Shared, on GitHub: revision "
          f"{theirs.get('revision')} ({SC.fingerprint(theirs)}).")
    diff = SC.differences(mine, theirs)
    for d in diff:
        print(f"  {d}")
    if SC.problem(theirs):
        print(f"  The shared one can't be used yet: {SC.problem(theirs)}.")
    elif diff and "--update" in args:
        CC.SHARED.with_suffix(".old.json").write_bytes(CC.SHARED.read_bytes())
        CC.SHARED.write_text(r.text, encoding="utf-8")
        print("  Updated. The previous file is config/bot.old.json.")
    elif diff:
        print("  No new position opens on this computer until they match: 'config --update' takes the shared one.")
    else:
        print("  They match.")


def cmd_report(args):
    p = Path("BACKTEST_REPORT.md")
    print(p.read_text(encoding="utf-8") if p.exists() else "No report yet: run 'backtest' from the source folder.")


def cmd_paper(args):
    from bestbot_core import live, paper
    out = paper.compute(live.settings()["account_usd"], refresh="--offline" not in args)
    paper.show(out)


def cmd_background(args):
    """Start `alerts` as a detached process with its output in logs/background.log; this command returns at once."""
    import subprocess
    import time
    from datetime import datetime, timezone
    from bestbot_core import live
    other = live.running()
    if other:
        print(f"BestBot is already running in the background (process {other}).")
        return
    cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve())]
    log = live.BACKGROUND_LOG
    log.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    kw = {"creationflags": 0x00000008 | 0x08000000} if sys.platform == "win32" else {"start_new_session": True}
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"\n==== started {datetime.now(timezone.utc).isoformat(timespec='seconds')} UTC\n")
        f.flush()
        subprocess.Popen(cmd + ["alerts", *args], stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         cwd=str(live.ROOT), env=env, close_fds=True, **kw)
    for _ in range(60):
        time.sleep(1)
        pid = live.running()
        if pid:
            print(f"BestBot is running in the background (process {pid}). It sends the alerts as Windows "
                  "notifications (and to your phone if QTR_WEBHOOK_URL is set), saves the paper data, and never "
                  "places orders. 'BestBot status' shows its log; 'BestBot stop' stops it.")
            return
    print(f"It didn't start: see {log}.")


def cmd_status(args):
    from bestbot_core import live
    pid = live.running()
    print(f"BestBot is running in the background (process {pid})." if pid else "BestBot is not running in the background.")
    log = live.BACKGROUND_LOG
    if log.exists():
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
        print(f"Latest lines of {log.name}:")
        for line in lines:
            print("  " + line)


def cmd_stop(args):
    import time
    from bestbot_core import live
    pid = live.running()
    if not pid:
        print("BestBot is not running in the background.")
        return
    live.STOP.parent.mkdir(parents=True, exist_ok=True)
    live.STOP.write_text("stop")
    print("Asked BestBot to stop; it finishes its current pass first (up to about a minute)...")
    for _ in range(120):
        time.sleep(1)
        if not live.running():
            print("Stopped.")
            return
    print("It hasn't stopped yet. Wait a minute, then check with 'BestBot status'.")


def run(cmd: str, args: list[str]) -> int:
    try:
        if "--live-config" in args:                     # the separate real-money settings, for this command only
            if cmd not in ("capital", "execute"):
                raise SystemExit("--live-config goes with 'capital' or 'execute' only.")
            from bot import capital_com as CC
            args, CC.CONFIG = [a for a in args if a != "--live-config"], CC.LIVE_CONFIG
        if cmd == "alerts":
            from bestbot_core import live
            live.run(args)
        elif cmd == "execute":
            from bestbot_core import live
            live.run(live_flag(args), execute=True)
        elif cmd == "paper":
            cmd_paper(args)
        elif cmd == "report":
            cmd_report(args)
        elif cmd == "settings":
            cmd_settings(args)
        elif cmd == "capital":
            importlib.import_module("bot.capital_com").main(live_flag(args or ["--status"]))
        elif cmd == "config":
            cmd_config(args)
        elif cmd == "demo-test":
            from bot import live_ready
            return 0 if live_ready.demo_main() else 1
        elif cmd == "live-test":
            from bot import live_ready
            return 0 if live_ready.live_main() else 1
        elif cmd == "background":
            cmd_background(args)
        elif cmd == "status":
            cmd_status(args)
        elif cmd == "stop":
            cmd_stop(args)
        elif cmd == "replay":
            import argparse
            from bestbot_core import replay
            ap = argparse.ArgumentParser(prog="BestBot replay")
            ap.add_argument("--day", required=True)
            ap.add_argument("--send", action="store_true", help="also send the alerts to Discord, marked as a test")
            a = ap.parse_args(args)
            replay.replay(a.day, a.send)
        elif cmd == "performance":
            importlib.import_module("bestbot_core.performance").main(args if "--offline" in args else live_flag(args))
        elif cmd == "leverage":
            importlib.import_module("bestbot_core.btc_leverage").main(args)
        elif cmd == "all":
            importlib.import_module("bestbot_core.allstrats").main(args)
        elif cmd == "mix":
            importlib.import_module("bestbot_core.mix_paper").main(args)
        elif cmd == "flat1530":
            importlib.import_module("bestbot_core.flat1530_paper").main(args)
        elif cmd == "risk":
            importlib.import_module("bestbot_core.portfolio_risk").main(args)
        elif cmd == "halt-reset":
            print(importlib.import_module("bestbot_core.portfolio_risk").reset())
        elif cmd == "backtest":
            importlib.import_module("bestbot_core.backtest").main()
        return 0
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code)
        return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except KeyboardInterrupt:
        print("Stopped.")
        return 0
    except Exception as e:
        print(f"Stopped: {type(e).__name__}: {e}")
        return 1


def check() -> int:
    ok = True
    for name in ("numpy", "pandas", "scipy", "yaml", "requests", "yfinance", "curl_cffi.requests"):
        try:
            m = importlib.import_module(name)
            print(f"  OK    {name} {getattr(m, '__version__', '')}")
        except Exception as e:
            ok = False
            print(f"  FAIL  {name}: {type(e).__name__}: {e}")
    try:
        from bestbot_core import live
        s = live.settings()
        print(f"  OK    settings: profile {s['profile']}, account ${s['account_usd']:,.0f}")
    except Exception as e:
        ok = False
        print(f"  FAIL  settings: {type(e).__name__}: {e}")
    print("All checks passed." if ok else "Some checks failed.")
    return 0 if ok else 1


def menu() -> int:
    while True:
        print("\n" + "=" * 78)
        print(" BestBot: bitcoin trend + US Tech 100 intraday momentum, sized by your leverage profile.")
        print(" It never places a real-money order without your typed YES. Research, not investment advice.")
        print("=" * 78)
        for key, label, *_ in MENU:
            print(f"  {key}  {label}")
        print("  0  Exit")
        try:
            choice = input("Choose a number and press Enter: ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        if choice == "0":
            return 0
        item = next((m for m in MENU if m[0] == choice), None)
        if item is None:
            print("Not a menu number.")
            continue
        run(item[2], list(item[3]))
        try:
            input("\nPress Enter to return to the menu.")
        except (EOFError, KeyboardInterrupt):
            return 0


COMMANDS = {"config", "demo-test", "alerts", "execute", "paper", "report", "settings", "capital", "backtest", "background", "status", "stop",
            "replay", "performance", "leverage", "mix", "all", "flat1530", "risk", "halt-reset"}


def main(argv=None) -> int:
    warnings.simplefilter("ignore")
    if getattr(sys, "frozen", False):
        os.chdir(Path(sys.executable).resolve().parent)
    else:
        os.chdir(Path(__file__).resolve().parent)
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        return menu()
    if argv[0] == "check":
        return check()
    if argv[0] not in COMMANDS:
        print(__doc__)
        return 0 if argv[0] in ("-h", "--help", "help") else 2
    return run(argv[0], argv[1:])


if __name__ == "__main__":
    sys.exit(main())
