"""US Tech 100 set-and-forget brackets for BestBot (2026-12-07). This is iteration 25's chosen variant, rated
PROMISING, not validated.

Each entry carries a stop-loss 1 sigma from the entry and a take-profit at 3 times that distance. The trade then exits
ONLY at the stop, the target or the close; no other exit signal is used. The close is 16:00 New York, or 15:30 with
"us100_exit_time": "15:30" in config/bot.json (2026-12-18, the user's go-ahead; iteration 34's lead, on paper since
2026-12-15): then the 15:30 check opens nothing and open trades close at the first check after 15:30. So you set both levels once in the
Capital.com app, and the broker closes the trade. After a stop or a target, a later check may enter again.

These are the steps of research/stops/02_brackets.py us_bracket; tests/test_brackets.py checks them to 1e-12 over
2023-06..2024-12.

SAFEGUARDS (2026-12-07):
  - Each entry alert gives the trade's worst case at the stop-loss for the size it states, and says "skip" when that
    is above max_trade_risk_usd (config/capital.json).
  - Daily loss stop for the alerts. The alerted trades' results are added up in dollars at the alerted size, with
    model prices and the backtest's costs. Once the day's total reaches -daily_loss_stop, no more US Tech 100 trades
    are alerted (or ordered) that day. It is announced once. A new entry is only possible when flat, so nothing
    alerted is left open by it.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from bestbot_core import decisions as D
from bot import alerts as A
from bot import p0 as P

TARGET_R = 3.0
PARIS = {"16:00": "22:00", "15:30": "21:30"}
GAP_MIN = 0.0012119149287290742    # opening-gap filter (option): the trade's signed gap must exceed the median of the
                                   # 1,752 training trades (2010-11..2018), iteration 26a's rule, frozen 2026-12-07
US_COST, US_SLIP = 1e-4, 1e-4               # the backtest's costs (bestbot_core/engines.py): a side, and stop slippage


class US100Bracket(A.US100):
    """Streaming noise-boundary entries with a stop at stop_k x sigma and a target at target_r x the stop distance."""

    def __init__(self, feed, symbol: str = A.SYMBOL, pos: int = 0, stop_k: float = 1.0, target_r: float = TARGET_R,
                 entry_bar=None, entry_sigma=None, last_bar=None, gap_min: float | None = None):
        super().__init__(feed, symbol, pos, stop_k, entry_bar, entry_sigma, last_bar)
        self.target_r = target_r
        self.gap_min = gap_min                  # None: no filter (the default); else the opening-gap filter

    def levels(self, O):
        entry = O[self.entry_bar]
        dist = self.stop_k * self.entry_sigma
        return entry, entry * (1 - self.pos * dist), entry * (1 + self.pos * self.target_r * dist)

    def bracket_hit(self, O, H, L, upto: int):
        """(bar, fill, "stop" or "target", level) of the first touch from the last scanned bar to `upto`, or None.
        A bar touching both counts as the stop; a gap fills at the open (stop fills before slippage)."""
        if self.pos == 0 or self.entry_bar is None or self.entry_bar > upto:
            return None
        entry, stop, tgt = self.levels(O)
        b0 = self.last_bar if self.last_bar is not None else self.entry_bar
        lo, hi, op = L[b0:upto + 1], H[b0:upto + 1], O[b0:upto + 1]
        s_hit = lo <= stop if self.pos > 0 else hi >= stop
        t_hit = hi >= tgt if self.pos > 0 else lo <= tgt
        js = int(np.argmax(s_hit)) if s_hit.any() else None
        jt = int(np.argmax(t_hit)) if t_hit.any() else None
        if js is not None and (jt is None or js <= jt):
            return b0 + js, float(min(op[js], stop) if self.pos > 0 else max(op[js], stop)), "stop", float(stop)
        if jt is not None:
            return b0 + jt, float(max(op[jt], tgt) if self.pos > 0 else min(op[jt], tgt)), "target", float(tgt)
        return None

    def check(self, date, k):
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
        exit_ = self.bracket_hit(O, H, L, k)
        if exit_ is not None:
            self.pos, self.entry_bar, self.entry_sigma = 0, None, None
        if self.pos == 0:
            want = 1 if C[k] > ub else (-1 if C[k] < lb else 0)
            if want and self.gap_min is not None and want * (O[0] / pc - 1) <= self.gap_min:
                want = 0                         # the opening gap doesn't point the trade's way: skip (option)
            if want:
                self.pos, self.entry_bar, self.entry_sigma = want, k + 1, float(sigma)
        self.last_bar = k + 1
        return old, self.pos, {"time": P.check_time(k), "price": float(C[k]), "upper": float(ub), "lower": float(lb),
                               "average": tw, "sigma": float(sigma), "exit": exit_, "stopped": None}


def entry_message(new: int, info: dict, usd: float, stop_k: float, target_r: float, s: dict,
                  cfg: dict | None = None) -> tuple[str, str]:
    from bestbot_core.live import NDX_PER_QQQ, us_lot_note, us_risk_note
    frac = stop_k * info["sigma"]
    level = info["price"] * NDX_PER_QQQ
    lev = s["lev_us"]
    end = s.get("us100_exit_time", "16:00")
    title = f"US Tech 100: {'BUY (go long)' if new > 0 else 'SELL (go short)'} now"
    size = (f"Position worth ${usd:,.0f} at {lev:g}:1 leverage (margin about ${usd / lev:,.2f})." if lev > 1
            else f"Position worth ${usd:,.0f} at 1:1.")
    lot = us_lot_note(usd, info["price"], s["max_spread_bp"]["us100"])
    head = (f"{info['time']} New York check: QQQ {info['price']:.2f} broke {'above' if new > 0 else 'below'} its band "
            f"({info['lower']:.2f}-{info['upper']:.2f}). {size} {lot}")
    if "skip this trade" in lot:
        return title, f"{head} {A.FOOT}"
    risk, over = us_risk_note(frac, usd, info["price"], s["max_spread_bp"]["us100"], cfg)
    if over:
        return title, f"{head} {risk} {A.FOOT}"
    return title, (f"{head} Set a stop-loss {frac * level:.0f} points and a take-profit {target_r * frac * level:.0f} "
                   f"points from your entry (risk {frac:.2%}, reward {target_r * frac:.2%}: 1:{target_r:g}). The trade "
                   f"then closes itself at either. If neither is hit, close it by {end} New York ({PARIS[end]} Paris). "
                   f"{risk} {A.FOOT}")


def model_pnl(feed, day, entry_bar, side: int, fill: float, kind: str, usd: float) -> float:
    """Dollar result of one alerted trade at the size the alert gave (whole 0.001 steps), with model prices and the
    backtest's costs; 0 when the size was below one step (the alert said to skip it)."""
    from bestbot_core.live import LOT_US, us_lots
    if entry_bar is None or side == 0:
        return 0.0
    entry = float(feed.today(A.SYMBOL, day)[0][entry_bar])
    n, level = us_lots(usd, entry)
    if n == 0:
        return 0.0
    px = fill * (1 - side * US_SLIP) if kind == "stop" else fill
    return (side * (px / entry - 1) - 2 * US_COST) * n * LOT_US * level


def daily_limit() -> float:
    from bot import capital_com as CC
    try:
        return max(float(CC.load_config().get("daily_loss_stop") or 0.0), 0.0)
    except (ValueError, OSError):
        return 0.0


def bracket_order(ex, s: dict, new: int, usd: float, info: dict, stop_k: float, target_r: float) -> None:
    """With --execute: the entry order with its stop-loss and take-profit attached, after the spread filter."""
    if ex is None:
        return
    name = "US Tech 100 momentum"
    try:
        epic = ex.cfg["epics"]["us100"]
        snap = ex.api.market(epic).get("snapshot") or {}
        bid, offer = float(snap["bid"]), float(snap["offer"])
        spread = (offer - bid) / ((offer + bid) / 2) * 1e4
        if spread > s["max_spread_bp"]["us100"]:
            print(f"  {name}: no new position: the spread is {spread:.1f} bp, above BestBot's limit of "
                  f"{s['max_spread_bp']['us100']:g} bp.", flush=True)
            return
        rules, price = ex.rules(epic)
        frac = stop_k * info["sigma"]
        ex.target(name, epic, new * usd / price, price, rules, f"{info['time']} New York check: {A.WORD[new]} with a "
                  f"stop-loss and a 1:{target_r:g} take-profit", stop_frac=frac, profit_frac=target_r * frac)
    except Exception as e:                                  # never let trading errors stop the alerts
        print(f"  Capital.com ({name}): {type(e).__name__}: {e}", flush=True)


def log_close(day, why: str) -> None:
    D.safely(lambda: D.append({"id": f"us100 {day.date()} close", "market": "us100", "status": "end-of-day close", "why": why}))


def make_pass(s: dict, target_r: float = TARGET_R):
    """A replacement for bot.alerts.us100_pass (same arguments) that sends bracket alerts."""

    end = s.get("us100_exit_time", "16:00")

    def us100_bracket_pass(st: dict, out, usd: float, feed, now_ny: pd.Timestamp, ex=None, stop_k: float = 0.0) -> None:
        stop_k = stop_k or 1.0
        day = now_ny.tz_localize(None).normalize()
        if st.get("us_day") != str(day.date()):
            st.update({"us_day": str(day.date()), "us_done": [], "us_pos": 0, "us_close_sent": False,
                       "us_info_sent": False, "us_entry_bar": None, "us_entry_sigma": None, "us_last_bar": None,
                       "us_model_pnl": 0.0, "us_halted": False, "us_ordered": False})
        if not P.YahooMinuteFeed.trading_day(day):
            return
        if not st["us_info_sent"]:
            from bestbot_core.performance import rr_note
            rr = rr_note() if target_r == 3.0 else ""
            out.send("US Tech 100: trading day", "Checks every 30 minutes from 10:00 to 15:30 New York (16:00-21:30 "
                     f"Paris). Each trade comes with a stop-loss and a 1:{target_r:g} take-profit and closes itself at "
                     f"either; close anything still open by {end} NY.{' ' + rr if rr else ''}", "us_info", push=False)
            st["us_info_sent"] = True
        eng = US100Bracket(feed, pos=st["us_pos"], stop_k=stop_k, target_r=target_r, entry_bar=st.get("us_entry_bar"),
                           entry_sigma=st.get("us_entry_sigma"), last_bar=st.get("us_last_bar"),
                           gap_min=GAP_MIN if s.get("us100_gap_filter") else None)
        caught_up, limit = False, daily_limit()
        for k in P.CHECKS:
            t = P.check_time(k)
            if t in st["us_done"]:
                continue
            due = day + pd.Timedelta(minutes=570 + k + 1)
            now = now_ny.tz_localize(None)
            if now < due or not feed.ready(A.SYMBOL, day, k):
                break
            entry_bar = eng.entry_bar
            eng.last_inputs = None
            res = eng.check(day, k)
            D.safely(lambda: D.append(D.us100(day, k, eng, res, now_ny, due)))
            not_traded = lambda why, k=k: D.safely(lambda: D.append(
                {"id": f"us100 {day.date()} {k}", "market": "us100", "status": "not traded", "why": why}))
            st["us_done"].append(t)
            st.update({"us_pos": eng.pos, "us_entry_bar": eng.entry_bar, "us_entry_sigma": eng.entry_sigma,
                       "us_last_bar": eng.last_bar})
            if res is None:
                continue
            old, new, info = res
            late = now - due > A.LATE
            if info["exit"]:
                bar, fill, kind, level = info["exit"]
                what = "take-profit" if kind == "target" else "stop-loss"
                if not st.get("us_halted"):
                    st["us_model_pnl"] = float(st.get("us_model_pnl") or 0.0) + model_pnl(feed, day, entry_bar, old,
                                                                                         fill, kind, usd)
                    out.send(f"US Tech 100: {what} hit ({A.WORD[old].lower()} closed)",
                             f"QQQ reached the {what} level ({level:.2f}) around {A.minute_time(bar)} New York, so "
                             f"Capital.com should have closed the trade; nothing to do. {A.FOOT}", "us100_exit",
                             {"old": old, "kind": kind, "level": level}, push=not late)
                old = 0
            if new != 0 and old == 0 and end == "15:30" and t == "15:30":
                eng.pos, eng.entry_bar, eng.entry_sigma = 0, None, None       # flat at 15:30: no last entry
                st.update({"us_pos": 0, "us_entry_bar": None, "us_entry_sigma": None})
                not_traded("no entry at 15:30, when open trades close")
                continue
            if new != 0 and old == 0 and st.get("us_halted"):
                not_traded("daily loss limit reached earlier")
                continue                                    # daily loss stop: nothing more today
            if new != 0 and old == 0 and limit > 0 and -float(st.get("us_model_pnl") or 0.0) >= limit - 1e-9:
                st["us_halted"] = True
                not_traded("daily loss limit reached")
                out.send("US Tech 100: daily loss limit reached, no more trades today",
                         f"The trades alerted today lost about ${-st['us_model_pnl']:,.2f} at the alerted size (model "
                         f"prices, before your real fills), reaching your daily loss limit of ${limit:,.2f} "
                         "(daily_loss_stop in config/capital.json). No more US Tech 100 trades today; alerts resume "
                         f"on the next trading day. {A.FOOT}", "us100_daily_stop",
                         {"model_pnl": st["us_model_pnl"], "limit": limit})
                continue
            if new != 0 and old == 0:
                title, body = entry_message(new, info, usd, stop_k, target_r, s)
                if late:
                    title += f" (check of {t} NY, sent late)"
                out.send(title, body, "us100", {"old": old, "new": new, **{k2: v for k2, v in info.items()
                                                                          if k2 not in ("stopped", "exit")}},
                         push=not late)
                caught_up = caught_up or late
                if late:
                    not_traded(f"checked {(now - due).total_seconds() / 60:.0f} minutes late")
                else:
                    info.update(data_utc=D.data_time(feed, day), feed=feed)       # feed: the phone's price check (intents.py)
                    st["us_ordered"] = True
                    bracket_order(ex, s, new, usd, info, stop_k, target_r)
        if caught_up:
            out.send(f"US Tech 100: current position {A.WORD[st['us_pos']]}", "Caught up after a delay; follow the "
                     "latest alert only.", "us100_catchup")
        close_due = day + (pd.Timedelta(hours=15, minutes=30) if end == "15:30" else pd.Timedelta(hours=15, minutes=45))
        if (st.get("us_ordered") and (st["us_pos"] == 0 or st.get("us_halted")) and not st["us_close_sent"]
                and now_ny.tz_localize(None) >= close_due):
            # The model is flat (QQQ reached a level) but the real trade, filled later on another instrument, may not
            # be: always send the end-of-day close (2026-12-23). It does nothing when nothing is held.
            st["us_close_sent"] = True
            log_close(day, "whatever is left of today's trades")
            A.trade(ex, "us100", "US Tech 100 momentum", 0, usd, "end of day: close whatever is left of today's trades")
        if st.get("us_halted"):                             # the positions after the stop were never alerted
            return
        if st["us_pos"] != 0 and now_ny.tz_localize(None) >= close_due and not st["us_close_sent"]:
            when = "now (15:30 NY, 21:30 Paris)" if end == "15:30" else "before 16:00 NY (22:00 Paris)"
            out.send(f"US Tech 100: CLOSE your {A.WORD[st['us_pos']].lower()} {when}",
                     f"Neither the stop-loss nor the take-profit was hit; the strategy holds nothing overnight. {A.FOOT}",
                     "us100_close", {"old": st["us_pos"]})
            st["us_pos"], st["us_close_sent"], st["us_entry_bar"], st["us_entry_sigma"] = 0, True, None, None
            log_close(day, "nothing is held overnight")
            A.trade(ex, "us100", "US Tech 100 momentum", 0, usd, "end of day: nothing is held overnight")

    return us100_bracket_pass
