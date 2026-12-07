"""Integer-contract implementation of a futures target-weight portfolio (iteration 17).

The research and paper engines size positions as fractions of capital (fractional contracts). A real account trades
whole contracts. This module turns the same monthly targets into whole contracts of a chosen contract size, holds the
contract count fixed between rebalances, rolls the same count when the held contract switches, and charges
contract-level costs: per contract and side, 1 tick (half the bid-ask spread + half a tick of slippage) plus
commission. Prices come from the standard contracts; a micro or mini contract has the same quoted price and a smaller
multiplier, so its P&L is the standard contract's scaled by the multiplier ratio.

Contract data is as understood at the time of writing (December 2026) and must be verified with CME before trading.
Margins are rough approximations of current exchange initial margins as a share of notional; they are not
historical margins.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# root: (standard multiplier, standard tick USD, smallest listed contract or None, its multiplier, its tick USD,
#        approximate initial margin as a share of notional)
SPECS = {
    "ES": (50, 12.50, "MES", 5, 1.25, 0.06), "NQ": (20, 5.00, "MNQ", 2, 0.50, 0.07), "RTY": (50, 5.00, "M2K", 5, 0.50, 0.07),
    "ZT": (2000, 15.625, None, None, None, 0.01), "ZF": (1000, 7.8125, None, None, None, 0.015),
    "ZN": (1000, 15.625, None, None, None, 0.025), "ZB": (1000, 31.25, None, None, None, 0.04),
    "CL": (1000, 10.0, "MCL", 100, 1.00, 0.08), "NG": (10000, 10.0, "QG", 2500, 12.50, 0.12),
    "RB": (42000, 4.20, None, None, None, 0.08), "HO": (42000, 4.20, None, None, None, 0.08),
    "GC": (100, 10.0, "MGC", 10, 1.00, 0.06), "SI": (5000, 25.0, "SIL", 1000, 5.00, 0.09), "HG": (25000, 12.50, "MHG", 2500, 1.25, 0.06),
    "ZC": (50, 12.50, "XC", 10, 1.25, 0.06), "ZW": (50, 12.50, "XW", 10, 1.25, 0.07), "ZS": (50, 12.50, "XK", 10, 1.25, 0.05),
    "LE": (400, 10.0, None, None, None, 0.04), "HE": (400, 10.0, None, None, None, 0.06),
    "6E": (125000, 12.50, "M6E", 12500, 1.25, 0.025), "6J": (12500000, 12.50, "MJY", 1250000, 1.25, 0.035),
    "6B": (62500, 6.25, "M6B", 6250, 0.625, 0.025), "6A": (100000, 10.0, "M6A", 10000, 1.00, 0.03),
    "6C": (100000, 10.0, "MCD", 10000, 1.00, 0.02),
}
COMMISSION_STD, COMMISSION_SMALL = 2.50, 0.85
SLIP_TICKS = 0.5                     # on top of half the spread (0.5 tick): 1 tick per side in total


def contract(root: str, small: bool):
    """(code, multiplier, cost per contract per side in USD) of the contract used for a market."""
    m, tick, code, ms, ticks, _ = SPECS[root]
    if small and code is not None:
        return code, ms, (0.5 + SLIP_TICKS) * ticks + COMMISSION_SMALL
    return root, m, (0.5 + SLIP_TICKS) * tick + COMMISSION_STD


def decision_shares(f, markets: dict, weights: dict) -> dict:
    """Share of capital per market at each signal date: W / (classes with live markets x live markets in its class),
    the same weights the fractional portfolio applies."""
    live = {r: m["live"] for r, m in markets.items()}
    dates = sorted({d for w in weights.values() for d in w.index})
    out = {r: {} for r in weights}
    for d in dates:
        live_cls = {c: [r for r in roots if r in live and r in weights and bool(live[r].get(d, False))]
                    for c, roots in f.CLASSES.items()}
        n_cls = sum(1 for v in live_cls.values() if v)
        for c, rr in live_cls.items():
            for r in rr:
                if d in weights[r].index:
                    out[r][d] = float(weights[r][d]) / (n_cls * len(rr))
    return {r: pd.Series(v, dtype=float).sort_index() for r, v in out.items() if v}


def simulate(f, markets: dict, weights: dict, capital: float, scale: float = 1.0, small: bool = True,
             start=None, end=None, cost_mult: float = 1.0) -> dict:
    """Whole-contract simulation. Returns daily returns, equity, contracts held, margin and risk-share series."""
    shares = decision_shares(f, markets, weights)
    roots = [r for r in shares if r in markets]
    cal = pd.DatetimeIndex(sorted(set().union(*[markets[r]["ret"].index for r in roots])))
    if start is not None:
        cal = cal[cal >= pd.Timestamp(start)]
    if end is not None:
        cal = cal[cal <= pd.Timestamp(end)]
    A = {}
    for r in roots:
        m = markets[r]
        has = cal.isin(m["ret"].index)
        A[r] = {"has": has, "price": m["price"].reindex(cal).ffill().to_numpy(float),
                "ret": m["ret"].reindex(cal).fillna(0.0).to_numpy(float),
                "roll": m["roll"].reindex(cal).fillna(False).to_numpy(bool),
                "vol": f.ex_ante_vol(m["ret"]).reindex(cal).ffill().to_numpy(float),
                "spec": contract(r, small), "margin": SPECS[r][5]}
        exe = np.full(len(cal), np.nan)                 # share to execute at this day's close
        s = shares[r]
        own = m["ret"].index
        for d, x in s.items():
            later = own[own > d]
            if len(later) and later[0] in cal:
                exe[cal.get_loc(later[0])] = x
        A[r]["exec"] = exe
    equity, N = capital, {r: 0 for r in roots}
    eq, rets, held, margin, top_risk, costs = [], [], [], [], [], 0.0
    pnl_mk = {r: np.zeros(len(cal)) for r in roots}
    for i in range(len(cal)):
        pnl, cost = 0.0, 0.0
        for r in roots:
            a = A[r]
            code, mult, cps = a["spec"]
            if N[r] and a["has"][i]:
                p, x = a["price"][i], a["ret"][i]
                g = N[r] * mult * p * x / (1 + x)
                rc = 2 * abs(N[r]) * cps * cost_mult if a["roll"][i] else 0.0
                pnl += g
                cost += rc
                pnl_mk[r][i] += g - rc
        prev = equity
        equity += pnl - cost
        for r in roots:
            a = A[r]
            if np.isfinite(a["exec"][i]) and a["has"][i]:
                code, mult, cps = a["spec"]
                target = scale * a["exec"][i] * equity / (a["price"][i] * mult)
                n_new = int(np.round(target))
                c = abs(n_new - N[r]) * cps * cost_mult
                equity -= c
                cost += c
                pnl_mk[r][i] -= c
                N[r] = n_new
        costs += cost
        eq.append(equity)
        rets.append(equity / prev - 1 if prev > 0 else 0.0)
        held.append(sum(1 for r in roots if N[r]))
        notional = {r: abs(N[r]) * A[r]["spec"][1] * A[r]["price"][i] for r in roots}
        margin.append(sum(notional[r] * A[r]["margin"] for r in roots) / equity if equity > 0 else np.nan)
        risk = {r: notional[r] * (A[r]["vol"][i] if np.isfinite(A[r]["vol"][i]) else 0.0) for r in roots}
        tot = sum(risk.values())
        top_risk.append(max(risk.values()) / tot if tot > 0 else np.nan)
    return {"returns": pd.Series(rets, index=cal), "equity": pd.Series(eq, index=cal),
            "markets_held": pd.Series(held, index=cal), "margin_to_equity": pd.Series(margin, index=cal),
            "top_market_risk_share": pd.Series(top_risk, index=cal), "total_costs": costs,
            "pnl_by_market": pd.DataFrame(pnl_mk, index=cal),
            "final_contracts": {r: (A[r]["spec"][0], N[r]) for r in roots}}


def min_capital_for_one_contract(shares_now: dict, prices: dict, scale: float, small: bool = True) -> dict:
    """Capital at which each market's current target rounds to at least one contract (target >= 0.5 contract)."""
    out = {}
    for r, x in shares_now.items():
        code, mult, _ = contract(r, small)
        if x == 0 or not np.isfinite(prices.get(r, np.nan)):
            continue
        out[r] = (code, 0.5 * prices[r] * mult / (abs(x) * scale))
    return out
