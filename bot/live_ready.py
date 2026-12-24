"""Is everything in place for orders on Capital.com? (2026-12-23)

`capital --ready` only reads: login, account, leverage, both markets' rules, prices, sizes, margin and stops, open
positions, blocks, history, and how fast the server answers. Every line is OK, NOTE or STOP; it never sends an order.

`capital --test-order us100` runs the same checks, asks for a typed YES (whatever auto_trade says), opens the smallest
position with its stop-loss and take-profit, reads it back, closes it, and reports each step's time and price. It works
on the demo account and, with the real-money switches, on the real one. LIVE_EXECUTION.md explains both.
"""
from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone

import numpy as np

from bot import capital_com as CC

STOP_FRAC = {"us100": 0.004, "bitcoin": None}   # about the live rule's usual stop (median 0.4%); bitcoin has none
READS = 10


def value(rule) -> float:
    return float((rule or {}).get("value") or 0.0)


def check(api, cfg: dict, plan: dict, state=CC.STATE, keys=("us100", "bitcoin")) -> list[tuple[str, str]]:
    """[(OK / NOTE / STOP, sentence)]. plan: bestbot_core.live.settings(). Reads only."""
    out: list[tuple[str, str]] = []
    add = lambda level, text: out.append((level, text))
    try:
        api.login()
    except CC.CapitalError as e:
        return [("STOP", f"Login: {e}")]
    add("OK", f"Login accepted by the {api.env_name} server.")

    accs = api.accounts()
    acc = next((a for a in accs if a.get("preferred")), accs[0] if accs else None)
    if acc is None:
        return out + [("STOP", "Capital.com shows no account.")]
    bal, cur = acc.get("balance") or {}, acc.get("currency")
    equity, free = float(bal.get("balance") or 0) + float(bal.get("profitLoss") or 0), float(bal.get("available") or 0)
    add("OK" if acc.get("status", "ENABLED") == "ENABLED" else "STOP",
        f"Account status {acc.get('status', 'not given')}: {equity:,.2f} {cur}, {free:,.2f} available.")
    if cur not in (None, "USD") and not float(cfg.get("fx_fee_pct") or 0):
        add("NOTE", f"The account is in {cur}: Capital.com may add a conversion fee on every result. Set fx_fee_pct.")
    if abs(plan["account_usd"] - equity) > 0.2 * max(equity, 1e-9):
        add("NOTE", f"BestBot plans with ${plan['account_usd']:,.2f} (account_usd) but the account holds {equity:,.2f}.")
    for key, most in (("daily_loss_stop", 0.10), ("max_trade_risk_usd", 0.03)):
        lim = float(cfg.get(key) or 0)
        if not lim or lim > most * equity:
            add("NOTE", f"{key} is {lim:g}, {lim / equity:.0%} of the account." if lim and equity > 0 else f"{key} is off.")

    try:
        pref = api.preferences()
        lev = {k: (v or {}).get("current") for k, v in (pref.get("leverages") or {}).items()}
        crypto, index = lev.get("CRYPTOCURRENCIES"), lev.get("INDICES")
        add("OK" if crypto == plan["lev_btc"] else "NOTE", f"Crypto leverage on the account: {crypto}:1 "
            f"(BestBot plans {plan['lev_btc']}:1; above 1:1 each night costs a fee).")
        add("OK" if index and index >= plan["lev_us"] else "NOTE",
            f"Index leverage on the account: {index}:1 (BestBot plans {plan['lev_us']}:1). It sets the margin, not the "
            "position's size, which BestBot's own limits set.")
        if pref.get("hedgingMode"):
            add("NOTE", "Hedging mode is on: an opposite order would open a second position instead of closing.")
    except CC.CapitalError as e:
        add("NOTE", f"Account settings unreadable: {e}")

    for key in keys:
        market(api, cfg, plan, key, equity, free, add)

    now = datetime.now(timezone.utc)
    pos = api.positions()
    add("OK", f"Open positions read: {len(pos)}.")
    for p in pos:
        m, q = p.get("market") or {}, p.get("position") or {}
        risk, text = CC.position_risk(q, m, cfg)
        add("NOTE" if risk is None or "ABOVE" in text else "OK", f"{m.get('epic')} {q.get('direction')} {q.get('size')}: {text}.")
    fmt = "%Y-%m-%dT%H:%M:%S"
    try:
        start, end = (now - timedelta(hours=23)).strftime(fmt), now.strftime(fmt)
        acts = api.request("GET", "/api/v1/history/activity", params={"from": start, "to": end}).get("activities", [])
        api.transactions(start, end)
        add("OK", f"History readable: {len(acts)} account events in the last 23 hours. Orders can be reconciled.")
    except CC.CapitalError as e:
        add("STOP", f"History unreadable, so an unanswered or double order couldn't be recognized: {e}")
    for f, what in ((state / "KILL", "the kill switch"), (state / "UNCONFIRMED", "an order without a known outcome"),
                    (CC.PORTFOLIO_HALT, "the portfolio halt")):
        if f.exists():
            add("STOP", f"New orders are blocked by {what} ({f}).")
    return out


def market(api, cfg: dict, plan: dict, key: str, equity: float, free: float, add) -> None:
    """One market: open, its price, its spread, the smallest order's cost, margin and worst case, the stop distance."""
    epic, frac = (cfg.get("epics") or {}).get(key), STOP_FRAC[key]
    if not epic:
        return add("STOP", f"{key}: no market code under \"epics\".")
    try:
        ms = []
        for _ in range(READS):
            t0 = time.perf_counter()
            m = api.market(epic)
            ms.append((time.perf_counter() - t0) * 1000)
    except CC.CapitalError as e:
        return add("STOP", f"{epic}: {e}")
    ins, snap = m.get("instrument") or {}, m.get("snapshot") or {}
    rules = {**(m.get("dealingRules") or {}), "_decimals": snap.get("decimalPlacesFactor")}
    add("OK", f"{epic} is \"{ins.get('name')}\", priced in {ins.get('currency')}. {READS} price reads: median "
              f"{np.median(ms):.0f} ms, 95th percentile {np.percentile(ms, 95):.0f} ms, worst {max(ms):.0f} ms.")
    if snap.get("bid") is None or snap.get("offer") is None or snap.get("marketStatus") != "TRADEABLE":
        return add("STOP", f"{epic} can't be traded right now (status {snap.get('marketStatus')}).")
    bid, offer, lot = float(snap["bid"]), float(snap["offer"]), float(ins.get("lotSize") or 1.0)
    mid = (bid + offer) / 2
    spread, limit = (offer - bid) / mid * 1e4, float(plan["max_spread_bp"][key])
    add("OK" if spread <= limit else "STOP", f"{epic} spread {spread:.2f} bp (limit {limit:g} bp).")
    age = CC.quote_age(snap, getattr(api, "server_time", None))
    if age is None or age > CC.MAX_QUOTE_AGE_S:
        add("NOTE" if age is None else "STOP", f"{epic} price age: {'not given' if age is None else f'{age:.0f} s'}.")
    smallest, want = value(rules.get("minDealSize")), min(plan["us100_usd" if key == "us100" else "btc_usd"],
                                                          float(cfg["max_order_usd"]))
    cost, size = smallest * lot * mid, CC.round_size(want / (lot * mid), rules)
    add("OK" if size else "STOP", f"{epic} smallest order {smallest:g} (${cost:,.2f}); BestBot's own size today "
        + (f"{size:g} (${size * lot * mid:,.2f})." if size else f"${want:,.2f} is below it: no order would go out."))
    if ins.get("marginFactor") and ins.get("marginFactorUnit", "PERCENTAGE") == "PERCENTAGE":
        need = max(size, smallest) * lot * mid * float(ins["marginFactor"]) / 100
        add("OK" if need <= free else "STOP", f"{epic} margin ${need:,.2f} ({ins['marginFactor']:g}%), {free:,.2f} available.")
    else:
        add("NOTE", f"{epic} margin isn't given as a percentage: read it on the deal ticket.")
    if frac:
        pts, widened = CC.stop_distance(frac, mid, rules)
        risk = CC.stop_risk_usd(smallest, lot, pts, offer - bid, mid, cfg)
        cap = float(cfg.get("max_trade_risk_usd") or 0)
        add("NOTE" if widened else "OK", f"{epic} closest stop allowed is {value(rules.get('minStopOrProfitDistance')):g} "
            f"{(rules.get('minStopOrProfitDistance') or {}).get('unit', '')}; a usual stop of {frac:.1%} is {pts:g} points"
            f"{', widened by that rule' if widened else ''}.")
    else:
        risk, cap = CC.stress_loss_usd(smallest, lot, mid, offer - bid, cfg), float(cfg.get("max_btc_stress_loss_usd") or 0)
    add("OK" if not cap or risk <= cap else "STOP", f"{epic} worst case of the smallest order: ${risk:,.2f}"
        f"{f' ({risk / equity:.1%} of the account)' if equity > 0 else ''}, limit ${cap:,.2f}.")


def test_order(ex: CC.Executor, key: str, wait_s: float = 5.0) -> dict:
    """The smallest position, opened after a typed YES and closed again. Returns what each step showed."""
    epic = ex.cfg["epics"][key]
    if ex.holdings(epic)[1]:
        raise SystemExit(f"{epic} already has an open position: the test would mix with it. Nothing was sent.")
    rules, price = ex.rules(epic)
    frac = STOP_FRAC[key]
    print("  The YES below covers both orders: the opening one, and the close about "
          f"{wait_s:g} seconds later. Expected cost: about the spread, twice the slippage, and any conversion fee.")
    done = ex.target("Order test", epic, value(rules.get("minDealSize")), price, rules, "order test you asked for",
                     stop_frac=frac, profit_frac=3 * frac if frac else None)
    if not done or done[0].get("state") not in ("filled", "partly filled", "accepted"):
        return {"opened": done[0] if done else None, "closed": None, "left_open": len(ex.holdings(epic)[1])}
    time.sleep(wait_s)
    if done[0].get("position_id"):                  # only the position this test opened
        ex.close_deal("Order test", epic, done[0]["position_id"], "end of the order test")
    closed = [r for r in ex.sent if r["action"] == "CLOSE"]
    return {"opened": done[0], "closed": closed[-1] if closed else None, "left_open": len(ex.holdings(epic)[1])}


def tell(result: dict) -> list[str]:
    """The test's result in words: what was sent, what Capital.com answered, and what it cost."""
    o, c = result["opened"], result["closed"]
    open_now = ["STILL OPEN: close it in the Capital.com app now."] if result["left_open"] else []
    if o is None:
        return open_now or ["No position was opened. The lines above say why."]
    out = []
    for name, r in (("Opening order", o), ("Closing order", c)):
        if r is None:
            out.append(f"{name}: none was confirmed.")
            continue
        out.append(f"{name}: {CC.outcome(r)}; confirmed {r['latency_ms']} ms after sending"
                   + (f"; {r['slippage_bp']:+.2f} bp against the price read just before" if "slippage_bp" in r else "") + ".")
    if "stop_check" in o:
        out.append(f"Stop-loss read back from the position: {o['stop_check']} (level {o.get('stopLevel')}); take-profit: "
                   f"{o.get('tp_check', 'not asked')}.")
    if c and o.get("level") is not None and c.get("level") is not None:
        move = (float(c["level"]) - float(o["level"])) * float(c["size"]) * (1 if o["direction"] == "BUY" else -1)
        out.append(f"Result between the two fills: ${move:+.4f}, before any conversion fee.")
    return out + (open_now or ["Reconciled: Capital.com shows no position left on this market."])


def main(cfg: dict, live_flag: bool, key: str | None = None) -> bool:
    from bestbot_core import live
    try:
        env, off = CC.environment(cfg, live_flag), ""
    except CC.LiveNotAuthorized as e:
        if key:
            raise
        env, off = "live", f"Real orders are off, as they should be until you decide: {e}."     # reading is allowed
    api = CC.CapitalCom(env)
    print(f"Readiness for orders on the {api.env_name.upper()} server. This check sends no order.{' ' + off if off else ''}")
    lines = check(api, cfg, live.settings())
    for level, text in lines:
        print(f"  {level:4s} {text}")
    stops = sum(level == "STOP" for level, _ in lines)
    print(f"  Result: {'NOT READY, ' + str(stops) + ' to fix' if stops else 'ready'}.")
    if not key:
        return not stops
    if stops:
        raise SystemExit("The order test needs every STOP fixed first. Nothing was sent.")
    ex = Recorder(api, {**cfg, "auto_trade": False, "auto_exit": False, "rebalance_min_usd": 0.0})
    for text in tell(test_order(ex, key)):
        print("  " + text)
    return True


# =============================================================================== the whole order path, demo account only
def demo_session(make, cfg: dict, plan: dict, folder, wait=time.sleep) -> list[dict]:
    """Every step of an order's life against Capital.com's demo server. make() gives a new connection, as after a
    restart. Each row: {"step", "ok": True / False / None (not possible now), "saw"}. Closes what it opened."""
    api, rows, opened = make(), [], []
    if api.env_name != "demo":
        raise SystemExit("This test runs on the demo account only.")
    cfg = {**cfg, "mode": "demo", "auto_trade": True, "auto_exit": True, "rebalance_min_usd": 0.0}
    new = lambda a: Recorder(a, cfg, state_dir=folder / "state", order_log=folder / "orders.jsonl",
                             alert=lambda t, b: print(f"    [message] {t}: {b}"))
    note = lambda step, ok, saw: (rows.append({"step": step, "ok": ok, "saw": saw}),
                                  print(f"  {'OK  ' if ok else '--  ' if ok is None else 'FAIL'} {step}: {saw}"))
    lines = check(api, cfg, plan, folder / "state")
    for level, text in lines:
        print(f"  {level:4s} {text}")
    login = lines[0][0] == "OK"
    note("login", login, lines[0][1])
    if not login:
        return rows
    note("readiness", not any(x[0] == "STOP" for x in lines), "; ".join(t for x, t in lines if x == "STOP") or "no STOP")
    ex = new(api)

    def small(ex, key):
        epic = cfg["epics"][key]
        rules, price = ex.rules(epic)
        frac = STOP_FRAC[key]
        got = ex.target("Demo test", epic, value(rules.get("minDealSize")), price, rules, "demo test", stop_frac=frac,
                        profit_frac=3 * frac if frac else None)
        opened.extend((epic, x["position_id"]) for x in got if x.get("position_id"))
        return got

    def close(ex, epic, deal):
        done = ex.close_deal("Demo test", epic, deal, "demo test")
        return done and all(d[0] != deal for d in ex.holdings(epic)[1])

    try:
        for key in ("us100", "bitcoin"):
            epic = cfg["epics"][key]
            try:
                if ex.holdings(epic)[1]:
                    note(f"{epic} order", None, "a position is already open; not mixed with the test")
                    continue
                rules, price = ex.rules(epic)
            except CC.CapitalError as e:
                note(f"{epic} order", None, str(e))
                continue
            ex._send("Demo test", epic, "OPEN", "BUY", value(rules.get("minDealSize")) / 1000, None, 1.0, price,
                     time.time(), "demo test: far too small on purpose")
            state = ex.sent[-1]["state"]
            note(f"{epic} impossible order is not called a trade", state in ("refused", "rejected"),
                 f"{state}: {ex.sent[-1].get('error') or ex.sent[-1].get('reject_reason')}")
            got = small(ex, key)
            if not got:
                note(f"{epic} order", False, "no order went out; the lines above say why")
                continue
            o = got[0]
            note(f"{epic} order", o["state"] == "filled", f"{CC.outcome(o)}, {o['latency_ms']} ms, "
                 f"{o.get('slippage_bp')} bp against the price just before")
            if key == "us100":
                note(f"{epic} stop-loss and take-profit rest at Capital.com", (o.get("stop_check"), o.get("tp_check")) ==
                     ("ok", "ok"), f"stop {o.get('stop_check')} at {o.get('stopLevel')}, take-profit {o.get('tp_check')} at "
                     f"{o.get('profitLevel')}")
            small(ex, key)
            n = len(ex.holdings(epic)[1])
            note(f"{epic} same order again opens nothing", n == 1, f"{n} position(s)")
            ex = new(make())                                # the app was closed and started again: a new login
            held = [d[0] for d in ex.holdings(epic)[1]]
            note(f"{epic} position found after a restart", held == [o["position_id"]], f"{held}")
            ok = close(ex, epic, o["position_id"])
            c = ex.sent[-1] if ex.sent else {}
            note(f"{epic} close", ok and c.get("state") == "filled", f"{CC.outcome(c) if c.get('level') else c.get('state')}, {c.get('latency_ms')} ms")
        epic = cfg["epics"]["us100"]
        if any(x["step"] == f"{epic} close" and x["ok"] for x in rows):
            real = ex.api.confirm
            ex.api.confirm = lambda *a, **k: (_ for _ in ()).throw(TimeoutError("answer lost on purpose"))
            small(ex, "us100")
            ex.api.confirm = real
            blocked = ex._check()
            wait(CC.SETTLE_UNKNOWN_S + 2)
            ex.on_settled = lambda e, deal: opened.append((e, deal))
            settled = ex._check() is None
            held = ex.holdings(epic)[1]
            note("a lost answer blocks, then is looked up, and isn't sent twice", bool(blocked) and settled and
                 len(held) == 1, f"blocked: {bool(blocked)}, settled: {settled}, positions: {len(held)}")
    finally:
        left = 0
        for epic, deal in dict.fromkeys(opened):
            try:
                left += not close(ex, epic, deal)
            except Exception as e:
                left += 1
                print(f"  {epic} {deal}: {type(e).__name__}: {e}")
        note("nothing of the test is left open", not left, f"{left} left" + (": close it in the Capital.com app" if left else ""))
    return rows


def form(title: str, button: str) -> dict | None:
    """The three API details in a normal window, where Ctrl+V and the mouse paste as everywhere else (console fields
    lost two pastes on 2026-12-24). None: closed without starting. Raises when this computer has no window system."""
    import tkinter as tk
    root, got = tk.Tk(), {}
    root.title(title)
    root.attributes("-topmost", True)
    show = tk.BooleanVar(root, False)
    boxes = {}
    for i, (key, label) in enumerate((("CAPITAL_API_KEY", "API key"), ("CAPITAL_IDENTIFIER", "Capital.com email"),
                                      ("CAPITAL_API_PASSWORD", "The API key's password"))):
        tk.Label(root, text=label, anchor="w").grid(row=i, column=0, sticky="w", padx=12, pady=6)
        boxes[key] = tk.Entry(root, width=44, show="" if key == "CAPITAL_IDENTIFIER" else "*")
        boxes[key].grid(row=i, column=1, padx=12, pady=6)
    note = tk.Label(root, text="Kept in memory only, never saved.", anchor="w")
    note.grid(row=4, column=0, columnspan=2, sticky="w", padx=12)

    def toggle():
        for key in ("CAPITAL_API_KEY", "CAPITAL_API_PASSWORD"):
            boxes[key].config(show="" if show.get() else "*")

    def start():
        values = {k: b.get().strip() for k, b in boxes.items()}
        if not all(v and v.isprintable() for v in values.values()):
            note.config(text="Fill in all three fields first.", fg="red")
            return
        got.update(values)
        root.destroy()

    tk.Checkbutton(root, text="Show what I pasted", variable=show, command=toggle).grid(row=3, column=1, sticky="w", padx=8)
    tk.Button(root, text=button, command=start).grid(row=5, column=1, sticky="e", padx=12, pady=12)
    boxes["CAPITAL_API_KEY"].focus_set()
    root.mainloop()
    return got or None


def demo_main() -> bool:
    """Asks for the demo account's API details (kept in memory only), then runs the test and saves its report."""
    import json
    from bestbot_core import live
    print("Capital.com DEMO account test. It uses practice money only and never the real account.\n"
          "It sends about 8 of the smallest orders and closes them again. It takes about 2 minutes.\n"
          "Fill in the small window with an API key made while the DEMO account is selected. Nothing is saved.\n")
    while True:
        env = form("BestBot demo test (practice money)", "Start the demo test")
        if env is None:
            print("  Nothing was sent.")
            return False
        try:
            CC.CapitalCom("demo", env=env).login()
            break
        except CC.CapitalError as e:                            # the form comes back; Capital.com allows 20 logins in 5 minutes
            print(f"  {e}\n  Check the three fields and try again, or close the window.")
    now = datetime.now(timezone.utc)
    folder = CC.ROOT / "logs" / "demo_test" / f"{now:%Y%m%d_%H%M%S}"
    folder.mkdir(parents=True)
    rows = demo_session(lambda: CC.CapitalCom("demo", env=env), CC.load_config(CC.LIVE_CONFIG), live.settings(), folder)
    (folder / "report.json").write_text(json.dumps({"utc": now.isoformat(), "server": "demo", "steps": rows}, indent=1))
    bad = [x["step"] for x in rows if x["ok"] is False]
    print(f"\n  {'All steps passed.' if not bad else 'Failed: ' + '; '.join(bad)}\n  Report: {folder}")
    return not bad


def live_main(make=CC.CapitalCom, typed=input, hidden=None, env=os.environ, state=CC.STATE, **executor) -> bool:
    """One smallest order on the REAL account, opened and closed (the owner's choice on 2026-12-24: no demo first). It asks for
    the API details and keeps them in this program's memory only; the phrase and the YES are typed by the account's owner.
    The switches in config/live_execution.json stay off: this turns them on for itself alone."""
    from bestbot_core import live
    print("ONE SMALL REAL-MONEY ORDER, opened and closed again after about 5 seconds.\n"
          "Use an API key made while your REAL account is selected. The key and its password stay hidden, and nothing is "
          "saved.\n")
    for _ in range(3):
        got = form("BestBot REAL MONEY test: one smallest order", "Log in") if hidden is None else {
            "CAPITAL_API_KEY": hidden("  API key: ").strip(), "CAPITAL_IDENTIFIER": typed("  Capital.com email: ").strip(),
            "CAPITAL_API_PASSWORD": hidden("  The API key's password: ").strip()}
        if got is None:
            print("  Nothing was sent.")
            return False
        env.update(got)
        api = make("live", env=env)
        try:
            api.login()
            break
        except CC.CapitalError as e:
            print(f"\n  {e}\n  Try again.\n")
    else:
        print("  Nothing was sent.")
        return False
    if typed("\n  Login accepted. Type I UNDERSTAND THE RISK to go on: ").strip() != "I UNDERSTAND THE RISK":
        print("  Nothing was sent.")
        return False
    cfg = {**CC.load_config(CC.LIVE_CONFIG), "auto_trade": False, "auto_exit": False, "rebalance_min_usd": 0.0}
    tradeable = lambda k: (api.market(cfg["epics"][k]).get("snapshot") or {}).get("marketStatus") == "TRADEABLE"
    key = "us100" if tradeable("us100") else "bitcoin"
    if key == "bitcoin":
        print("  US Tech 100 is closed now, so the test uses bitcoin. Bitcoin orders have no stop-loss to test.")
    lines = check(api, cfg, live.settings(), state, (key,))
    for level, text in lines:
        print(f"  {level:4s} {text}")
    if any(level == "STOP" for level, _ in lines):
        print("  Not ready: the STOP lines say why. Nothing was sent.")
        return False
    result = test_order(Recorder(api, cfg, state_dir=state, **executor), key)
    for text in tell(result):
        print("  " + text)
    return bool(result["opened"] and result["closed"]) and not result["left_open"]


class Recorder(CC.Executor):
    """The normal Executor, which also keeps its order rows for the test's report."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.sent: list[dict] = []

    def _log(self, row: dict):
        super()._log(row)
        if "state" in row and "action" in row:
            self.sent.append(row)
