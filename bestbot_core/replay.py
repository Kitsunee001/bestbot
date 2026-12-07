"""Replay a past US trading day through BestBot's live alert code (2026-12-07): a test that it works.

It uses the same pass function the bot runs, in bracket or rule mode, with your profile. The day's saved QQQ minute
bars (data/raw/forward/qqq_1m/) are served as if live, and the clock is set to after that day's close. So every
check runs and you see each alert the bot would have sent that day: entries with their stop-loss and take-profit,
exits and the closing reminder. Each trade's result is shown for one minimum lot.

Nothing is saved to the bot's state or logs, and no order is ever placed. With --send, the alerts also go to your
Discord webhook (QTR_WEBHOOK_URL), each marked [TEST REPLAY <day>].

  python bestbot.py replay --day 2026-12-04 [--send]
"""
from __future__ import annotations

import pandas as pd

from bestbot_core import engines as EN
from bestbot_core import live


class Collector:
    """Stands in for bot.alerts.Alerts: prints each alert and, with send, pushes it to the webhook."""

    def __init__(self, day: str, send: bool):
        from bot.notifier import Notifier
        self.day, self.send_on, self.sent = day, send, []
        self.notifier = Notifier({"min_level": "INFO"}) if send else None

    def send(self, title, body, kind, extra=None, push=True):
        self.sent.append((kind, title, body))
        print(f"\n[{kind}] {title}\n    {body}", flush=True)
        if self.notifier and kind != "us_info":
            self.notifier.send("WARNING", f"[TEST REPLAY {self.day}] {title}", body)


def replay(day: str, send: bool = False) -> list:
    from bestbot_core import brackets
    from bot import alerts as A
    from bot import p0 as P
    from bot import variant_paper as VP

    s = live.settings()
    panel, _ = VP.load_panel()
    d = pd.Timestamp(day)
    if panel is None or d not in set(panel.dates):
        raise SystemExit(f"No saved minute bars for {day}: saved sessions are "
                         f"{', '.join(str(x.date()) for x in panel.dates) if panel is not None else 'none'}.")

    class Feed(P.ReplayFeed):                       # saved sessions served as if live; every bar is published
        def ready(self, s_, date, bar):
            return True

    feed = Feed({A.SYMBOL: panel}, pd.DatetimeIndex(panel.dates))
    out = Collector(day, send)
    old_late, old_trade = A.LATE, A.trade
    A.LATE = pd.Timedelta(days=1)                   # replaying after the close: every check counts as on time
    A.trade = lambda *a, **k: None                  # no orders, ever
    live.patch_alerts(A, s)
    try:
        if s["us100_exits"] == "bracket":
            fn = brackets.make_pass(s, s["us100_target_r"])
        else:
            fn = live._orig(A, "us100_pass")
        stop_k = float(s["us_stop_sigma"])
        print(f"Replaying {day} with profile {s['profile']} ({s['us100_exits']} exits): US Tech 100 position "
              f"${s['us100_usd']:,.0f} at {s['lev_us']}:1.")
        fn({}, out, s["us100_usd"], feed, pd.Timestamp(f"{day} 16:30", tz="America/New_York"), None, stop_k)
    finally:
        A.LATE, A.trade = old_late, old_trade
    i = list(panel.dates).index(d)
    inp = EN.us_inputs(panel)
    trades = (EN.us_bracket_trades(panel, inp, s["us100_target_r"], stop_k or 1.0) if s["us100_exits"] == "bracket"
              else EN.us_trades(panel, inp, stop_k or None))[i]
    lot = live.LOT_US * panel.O[i, 0] * live.NDX_PER_QQQ        # one 0.001 US Tech 100 contract, in dollars
    print(f"\nResult if you had followed every alert with one 0.001 contract (about ${lot:,.2f}), after costs:")
    if not trades:
        print("  no trade that day.")
    for n, r in enumerate(trades, 1):
        print(f"  trade {n}: {r:+.2%} of the position = {r * lot:+.2f} USD")
    if trades:
        print(f"  day total: {sum(r * lot for r in trades):+.2f} USD on one minimum lot (margin about ${lot / s['lev_us']:,.2f} "
              f"at {s['lev_us']}:1)")
    return out.sent
