"""Event-driven daily-bar backtest engine.

Timeline of one bar t
---------------------
1. open    : cash earns the risk-free rate for the day (short borrow fee is charged);
             orders decided at the close of t-1 (or earlier, if a delay is configured)
             fill at the open, with costs.
2. intraday: protective stops are checked against the bar's low (longs) / high (shorts).
             A gap through the stop fills at the open, otherwise at the stop price,
             in both cases with extra adverse slippage.
3. close   : mark-to-market, trailing-stop update, risk-limit checks (daily loss,
             drawdown) and - on rebalance days - new target orders for the next bar.

No information from bar t+1 is used to decide anything at bar t.

Trade accounting: a trade 'episode' runs from a flat position to the next flat
position in one asset. Its P&L is minus the sum of all cash flows into that asset
(fills incl. slippage and commissions) plus the final mark if still open.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import indicators as ind
from .data import MarketData


@dataclass
class CostConfig:
    cost_bps: float = 5.0             # per side, all-in: commission + half spread + slippage
    stop_slippage_bps: float = 10.0   # extra adverse slippage on stop-market fills
    borrow_bps_annual: float = 100.0  # fee on short notional
    margin_spread_annual: float = 0.01  # paid above the risk-free rate on negative cash


@dataclass
class StopConfig:
    atr_mult: float | None = None  # None -> no protective stop (exit by signal only)
    atr_period: int = 20
    trailing: bool = True
    cooldown_days: int = 21        # after a stop-out: no re-entry until the signal resets or this elapses
    tp_atr_mult: float | None = None  # take-profit limit at entry +/- k*ATR (None = no take-profit)


@dataclass
class RiskLimits:
    max_daily_loss: float | None = 0.05   # breach -> no new/increased exposure next session
    dd_reduce: float | None = None        # drawdown at which risk is cut
    dd_reduce_factor: float = 0.5
    dd_resume: float | None = None        # drawdown at which full risk is restored (default dd_reduce/2)
    dd_halt: float | None = None          # drawdown at which everything is closed and trading stops
    min_trade_weight: float = 0.02        # rebalance band (absolute weight change)
    min_position_weight: float = 0.005    # do not open positions smaller than this


@dataclass
class EngineConfig:
    initial_capital: float = 100_000.0
    execution: str = "next_open"  # 'next_open' | 'next_close'
    delay_days: int = 0           # extra bars of delay before an order is executed
    costs: CostConfig = field(default_factory=CostConfig)
    stops: StopConfig = field(default_factory=StopConfig)
    risk: RiskLimits = field(default_factory=RiskLimits)


@dataclass
class BacktestResult:
    equity: pd.Series
    returns: pd.Series
    weights: pd.DataFrame
    turnover: pd.Series
    costs: pd.Series
    trades: pd.DataFrame
    fills: pd.DataFrame
    events: pd.DataFrame
    rf: pd.Series
    name: str = ""
    periods_per_year: int = 252

    @property
    def gross(self) -> pd.Series:
        return self.weights.abs().sum(axis=1)


def run_backtest(md: MarketData, target_w: pd.DataFrame, rebalance: pd.Series,
                 strength: pd.DataFrame | None = None, cfg: EngineConfig | None = None,
                 start=None, end=None, name: str = "") -> BacktestResult:
    """Simulate trading of target weights decided at rebalance closes.

    target_w : weights decided at close t (rows of non-rebalance days are ignored)
    strength : raw strategy signal, used to detect a signal reset after a stop-out
    """
    cfg = cfg or EngineConfig()
    cc, sc, rl = cfg.costs, cfg.stops, cfg.risk
    idx = md.index
    i0 = 0 if start is None else int(idx.searchsorted(pd.Timestamp(start)))
    i1 = len(idx) if end is None else int(idx.searchsorted(pd.Timestamp(end), side="right"))
    tick = md.tickers
    m = len(tick)

    O, H, L, C = md.open.values, md.high.values, md.low.values, md.close.values
    FILLED = md.filled.values
    RF = md.rf_daily.reindex(idx).fillna(0.0).values
    W = target_w.reindex(index=idx, columns=tick).values
    REB = rebalance.reindex(idx).fillna(False).values.astype(bool)
    S = (strength.reindex(index=idx, columns=tick).fillna(0.0).values
         if strength is not None else np.nan_to_num(W))
    use_stops = sc.atr_mult is not None
    use_tp = sc.tp_atr_mult is not None
    ATR = ind.atr(md.high, md.low, md.close, sc.atr_period).values
    cost_r = cc.cost_bps / 1e4
    stop_slip = cc.stop_slippage_bps / 1e4
    ppy = md.periods_per_year

    n = i1 - i0
    eq = np.zeros(n)
    w_eod = np.zeros((n, m))
    turn = np.zeros(n)
    cost_arr = np.zeros(n)

    st = {"cash": cfg.initial_capital, "prev_eq": cfg.initial_capital}
    sh = np.zeros(m)
    stop_px = np.full(m, np.nan)
    tp_px = np.full(m, np.nan)
    hw = np.full(m, np.nan)           # high-water (long) / low-water (short) close since entry
    entry_ref = np.full(m, np.nan)    # stop level computed at decision time for a new entry
    blocked = np.zeros(m, bool)
    blocked_until = np.zeros(m, int)
    pending: dict[int, tuple[np.ndarray, str]] = {}
    peak = cfg.initial_capital
    risk_scale = 1.0
    halted = False
    last_tw = None

    fills, events, trades = [], [], []
    ep: list[dict | None] = [None] * m

    def _trade(i, j, dq, fill, reason):
        """Move sh[j] by dq at price `fill` (slippage already included)."""
        if dq == 0 or not np.isfinite(fill):
            return 0.0, 0.0
        notional = abs(dq) * fill
        cost = notional * cost_r
        flow = dq * fill + cost
        st["cash"] -= flow
        before = sh[j]
        after = before + dq
        if abs(after) < 1e-9:
            after = 0.0
        if before == 0 and after != 0:  # open
            a = ATR[i - 1, j] if i > 0 else np.nan
            stop = entry_ref[j] if use_stops else np.nan
            dist = abs(fill - stop) if np.isfinite(stop) else 2.0 * a
            ep[j] = {"asset": tick[j], "direction": int(np.sign(after)), "entry_date": idx[i],
                     "entry_i": i, "entry_price": fill, "entry_equity": st["prev_eq"],
                     "entry_weight": after * fill / st["prev_eq"],
                     "risk": abs(after) * dist if np.isfinite(dist) else np.nan,
                     "flow": 0.0, "entry_reason": reason}
            if use_stops:
                stop_px[j] = stop
                hw[j] = fill
            if use_tp and np.isfinite(a):
                tp_px[j] = fill + np.sign(after) * sc.tp_atr_mult * a
        if ep[j] is not None:
            ep[j]["flow"] += flow
        sh[j] = after
        if before != 0 and after == 0:  # close
            e = ep[j]
            e.update(exit_date=idx[i], exit_price=fill, exit_reason=reason,
                     bars=i - e["entry_i"], pnl=-e["flow"])
            trades.append(e)
            ep[j] = None
            stop_px[j] = np.nan
            tp_px[j] = np.nan
            hw[j] = np.nan
        fills.append((idx[i], tick[j], "BUY" if dq > 0 else "SELL", dq, fill, cost, reason))
        return notional, cost

    def _execute(i, price_row):
        if i not in pending:
            return 0.0, 0.0
        tw, reason = pending.pop(i)
        ref_eq = st["prev_eq"]
        t_not, t_cost = 0.0, 0.0
        for j in range(m):
            if not np.isfinite(tw[j]):
                continue
            px_dec = C[i - 1, j] if i > 0 else price_row[j]
            if not (np.isfinite(px_dec) and np.isfinite(price_row[j])):
                continue
            tgt = tw[j] * ref_eq / px_dec
            if FILLED[i, j] and abs(tgt) > abs(sh[j]):
                continue  # never add risk on a synthetic (forward-filled) bar
            if sh[j] != 0 and tgt != 0 and np.sign(tgt) != np.sign(sh[j]):
                a, b = _trade(i, j, -sh[j], price_row[j], reason)  # flip = close then open
                t_not += a; t_cost += b
            dq = tgt - sh[j]
            if abs(dq) > 1e-9:
                a, b = _trade(i, j, dq, price_row[j], reason)
                t_not += a; t_cost += b
        return t_not, t_cost

    for k in range(n):
        i = i0 + k
        day_turn = 0.0
        day_cost = 0.0

        # ---- 1. cash carry and short borrow
        cash = st["cash"]
        rate = RF[i] if cash >= 0 else RF[i] + cc.margin_spread_annual / ppy
        st["cash"] += cash * rate
        if i > 0 and (sh < 0).any():
            short_val = float(np.nansum(np.where(sh < 0, -sh * C[i - 1], 0.0)))
            fee = short_val * cc.borrow_bps_annual / 1e4 / ppy
            st["cash"] -= fee
            day_cost += fee

        # ---- 2. scheduled orders at the open
        if cfg.execution == "next_open":
            a, b = _execute(i, O[i])
            day_turn += a; day_cost += b

        # ---- 3. protective stops (intraday)
        if use_stops:
            for j in np.flatnonzero((sh != 0) & np.isfinite(stop_px)):
                if FILLED[i, j]:
                    continue
                if sh[j] > 0:
                    if not (O[i, j] <= stop_px[j] or L[i, j] <= stop_px[j]):
                        continue
                    fill = min(O[i, j], stop_px[j]) * (1 - stop_slip)
                else:
                    if not (O[i, j] >= stop_px[j] or H[i, j] >= stop_px[j]):
                        continue
                    fill = max(O[i, j], stop_px[j]) * (1 + stop_slip)
                a, b = _trade(i, j, -sh[j], fill, "stop")
                day_turn += a; day_cost += b
                blocked[j] = True
                blocked_until[j] = i + sc.cooldown_days
                events.append((idx[i], "stop", tick[j], float(fill)))

        # ---- 3b. take-profit limits (checked after stops: worst case when both touched)
        if use_tp:
            for j in np.flatnonzero((sh != 0) & np.isfinite(tp_px)):
                if FILLED[i, j]:
                    continue
                if sh[j] > 0:
                    if not (O[i, j] >= tp_px[j] or H[i, j] >= tp_px[j]):
                        continue
                    fill = max(O[i, j], tp_px[j])
                else:
                    if not (O[i, j] <= tp_px[j] or L[i, j] <= tp_px[j]):
                        continue
                    fill = min(O[i, j], tp_px[j])
                a, b = _trade(i, j, -sh[j], fill, "take_profit")
                day_turn += a; day_cost += b
                blocked[j] = True
                blocked_until[j] = i + sc.cooldown_days
                events.append((idx[i], "take_profit", tick[j], float(fill)))

        if cfg.execution == "next_close":
            a, b = _execute(i, C[i])
            day_turn += a; day_cost += b

        # ---- 4. mark to market
        px = np.where(sh != 0, np.nan_to_num(C[i]), 0.0)
        equity = st["cash"] + float(np.sum(sh * px))
        eq[k] = equity
        w_eod[k] = sh * px / equity if equity > 0 else 0.0
        turn[k] = day_turn / st["prev_eq"] if st["prev_eq"] > 0 else 0.0
        cost_arr[k] = day_cost

        # ---- 5. trailing stops (use today's close and ATR, active from the next bar)
        if use_stops and sc.trailing:
            for j in np.flatnonzero(sh != 0):
                a = ATR[i, j]
                if not np.isfinite(a):
                    continue
                if sh[j] > 0:
                    hw[j] = np.nanmax([hw[j], C[i, j]])
                    stop_px[j] = np.nanmax([stop_px[j], hw[j] - sc.atr_mult * a])
                else:
                    hw[j] = np.nanmin([hw[j], C[i, j]])
                    stop_px[j] = np.nanmin([stop_px[j], hw[j] + sc.atr_mult * a])

        # ---- 6. risk limits
        prev_eq = st["prev_eq"]
        day_ret = equity / prev_eq - 1.0 if prev_eq > 0 else 0.0
        peak = max(peak, equity)
        dd = 1.0 - equity / peak
        freeze = False
        force_flat = False
        scale_changed = False
        if rl.max_daily_loss is not None and day_ret < -rl.max_daily_loss:
            freeze = True
            events.append((idx[i], "daily_loss_limit", "", day_ret))
        if rl.dd_reduce is not None:
            resume = rl.dd_resume if rl.dd_resume is not None else rl.dd_reduce / 2
            if risk_scale == 1.0 and dd >= rl.dd_reduce:
                risk_scale, scale_changed = rl.dd_reduce_factor, True
                events.append((idx[i], "dd_reduce", "", dd))
            elif risk_scale < 1.0 and dd <= resume:
                risk_scale, scale_changed = 1.0, True
                events.append((idx[i], "dd_resume", "", dd))
        if rl.dd_halt is not None and not halted and dd >= rl.dd_halt:
            halted = force_flat = True
            events.append((idx[i], "dd_halt", "", dd))
        st["prev_eq"] = equity

        # ---- 7. decisions for the next bar
        exec_i = i + 1 + cfg.delay_days
        if exec_i >= i1:
            continue
        if force_flat:
            pending[i + 1] = (np.where(sh != 0, 0.0, np.nan), "risk_halt")
            continue
        if halted:
            continue
        if REB[i] and np.isfinite(W[i]).any():
            last_tw = np.nan_to_num(W[i])
        elif not (scale_changed and last_tw is not None):
            continue
        if last_tw is None:
            continue
        tw = last_tw * risk_scale
        cur_w = w_eod[k]
        order = np.full(m, np.nan)
        for j in range(m):
            if blocked[j]:
                if S[i, j] <= 0 or i >= blocked_until[j]:
                    blocked[j] = False
                elif sh[j] == 0:
                    tw[j] = 0.0
            if freeze and abs(tw[j]) > abs(cur_w[j]):
                tw[j] = cur_w[j]
            if sh[j] == 0:
                if abs(tw[j]) >= rl.min_position_weight:
                    order[j] = tw[j]
            elif tw[j] == 0:
                order[j] = 0.0
            elif np.sign(tw[j]) != np.sign(cur_w[j]) or abs(tw[j] - cur_w[j]) >= rl.min_trade_weight:
                order[j] = tw[j]
            if use_stops and np.isfinite(order[j]) and order[j] != 0 and (
                    sh[j] == 0 or np.sign(order[j]) != np.sign(sh[j])):
                a = ATR[i, j]
                entry_ref[j] = C[i, j] - np.sign(order[j]) * sc.atr_mult * a if np.isfinite(a) else np.nan
        if np.isfinite(order).any():
            pending[exec_i] = (order, "signal")

    # mark open episodes at the end (not a real exit)
    last = i1 - 1
    for j in range(m):
        if ep[j] is not None:
            e = ep[j]
            e.update(exit_date=idx[last], exit_price=C[last, j], exit_reason="open_at_end",
                     bars=last - e["entry_i"], pnl=sh[j] * C[last, j] - e["flow"])
            trades.append(e)

    dates = idx[i0:i1]
    equity_s = pd.Series(eq, index=dates, name="equity")
    rets = equity_s.pct_change()
    rets.iloc[0] = equity_s.iloc[0] / cfg.initial_capital - 1.0
    trades_df = pd.DataFrame(trades)
    if not trades_df.empty:
        trades_df["return_on_equity"] = trades_df["pnl"] / trades_df["entry_equity"]
        trades_df["r_multiple"] = trades_df["pnl"] / trades_df["risk"].replace(0, np.nan)
        trades_df = trades_df.drop(columns=["entry_i", "flow"])
    return BacktestResult(
        equity=equity_s,
        returns=rets,
        weights=pd.DataFrame(w_eod, index=dates, columns=tick),
        turnover=pd.Series(turn, index=dates),
        costs=pd.Series(cost_arr, index=dates),
        trades=trades_df,
        fills=pd.DataFrame(fills, columns=["date", "asset", "side", "qty", "price", "cost", "reason"]),
        events=pd.DataFrame(events, columns=["date", "event", "asset", "value"]),
        rf=md.rf_daily.reindex(dates).fillna(0.0),
        name=name,
        periods_per_year=ppy,
    )
