"""Performance statistics. All return inputs are simple daily returns, net of costs."""
from __future__ import annotations

import numpy as np
import pandas as pd


def drawdown(returns: pd.Series) -> pd.Series:
    w = (1.0 + returns.fillna(0.0)).cumprod()
    return w / w.cummax().clip(lower=1.0) - 1.0      # the starting value is the first peak


def max_dd_duration(returns: pd.Series) -> int:
    """Longest stretch (in bars) spent below a previous equity peak."""
    dd = drawdown(returns).values
    longest = cur = 0
    for x in dd:
        cur = cur + 1 if x < 0 else 0
        longest = max(longest, cur)
    return int(longest)


def max_consecutive(x: np.ndarray) -> int:
    best = cur = 0
    for v in x:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return int(best)


def sharpe(returns: pd.Series, rf: pd.Series | float = 0.0, ppy: int = 252) -> float:
    ex = (returns - (rf if np.isscalar(rf) else rf.reindex(returns.index).fillna(0.0))).dropna()
    sd = ex.std()
    return float(ex.mean() / sd * np.sqrt(ppy)) if sd > 0 else np.nan


def perf_stats(returns: pd.Series, rf: pd.Series | None = None, ppy: int = 252,
               trades: pd.DataFrame | None = None, weights: pd.DataFrame | None = None,
               turnover: pd.Series | None = None, costs: pd.Series | None = None,
               equity: pd.Series | None = None) -> dict:
    r = returns.dropna()
    rf_ = (rf.reindex(r.index).fillna(0.0) if rf is not None else pd.Series(0.0, index=r.index))
    n = len(r)
    years = n / ppy
    growth = float((1.0 + r).prod())
    ex = r - rf_
    downside = np.sqrt(np.mean(np.minimum(ex.values, 0.0) ** 2))
    dd = drawdown(r)
    monthly = (1.0 + r).groupby([r.index.year, r.index.month]).prod() - 1.0
    yearly = (1.0 + r).groupby(r.index.year).prod() - 1.0
    cagr = growth ** (1.0 / years) - 1.0 if years > 0 else np.nan
    out = {
        "start": r.index[0].date(), "end": r.index[-1].date(), "years": round(years, 2),
        "total_return": growth - 1.0,
        "cagr": cagr,
        "ann_vol": float(r.std() * np.sqrt(ppy)),
        "sharpe": float(ex.mean() / ex.std() * np.sqrt(ppy)) if ex.std() > 0 else np.nan,
        "sortino": float(ex.mean() * ppy / (downside * np.sqrt(ppy))) if downside > 0 else np.nan,
        "max_drawdown": float(dd.min()),
        "max_dd_duration_days": max_dd_duration(r),
        "calmar": float(cagr / abs(dd.min())) if dd.min() < 0 else np.nan,
        "worst_day": float(r.min()),
        "worst_month": float(monthly.min()),
        "best_year": float(yearly.max()),
        "worst_year": float(yearly.min()),
        "pct_positive_months": float((monthly > 0).mean()),
        "skew": float(r.skew()),
        "excess_kurtosis": float(r.kurt()),
    }
    if weights is not None:
        g = weights.abs().sum(axis=1).reindex(r.index)
        out["avg_gross_exposure"] = float(g.mean())
        out["time_in_market"] = float((g > 0.01).mean())
    if turnover is not None:
        out["annual_turnover"] = float(turnover.reindex(r.index).fillna(0).mean() * ppy)
    if costs is not None and equity is not None:
        c = (costs / equity.shift(1).fillna(equity.iloc[0])).reindex(r.index).fillna(0)
        out["annual_cost_drag"] = float(c.mean() * ppy)
    if trades is not None:
        out.update(trade_stats(trades, years))
    return out


def trade_stats(trades: pd.DataFrame, years: float | None = None) -> dict:
    if trades is None or trades.empty:
        return {"n_trades": 0}
    t = trades[trades["exit_reason"] != "open_at_end"]
    if t.empty:
        return {"n_trades": 0}
    pr = t["return_on_equity"].values
    wins, losses = pr[pr > 0], pr[pr <= 0]
    gross_win, gross_loss = wins.sum(), -losses.sum()
    rm = t["r_multiple"].replace([np.inf, -np.inf], np.nan).dropna()
    t_sorted = t.sort_values("exit_date")
    out = {
        "n_trades": int(len(t)),
        "trades_per_year": float(len(t) / years) if years else np.nan,
        "win_rate": float((pr > 0).mean()),
        "avg_win_pct_equity": float(wins.mean()) if len(wins) else 0.0,
        "avg_loss_pct_equity": float(losses.mean()) if len(losses) else 0.0,
        "payoff_ratio": float(wins.mean() / -losses.mean()) if len(wins) and len(losses) and losses.mean() < 0 else np.nan,
        "profit_factor": float(gross_win / gross_loss) if gross_loss > 0 else np.inf,
        "expectancy_pct_equity": float(pr.mean()),
        "expectancy_R": float(rm.mean()) if len(rm) else np.nan,
        "avg_holding_days": float(t["bars"].mean()),
        "median_holding_days": float(t["bars"].median()),
        "max_consecutive_losses": max_consecutive((t_sorted["return_on_equity"] <= 0).values),
        "stop_exits_pct": float((t["exit_reason"] == "stop").mean()),
        "take_profit_exits_pct": float((t["exit_reason"] == "take_profit").mean()),
    }
    return out


def yearly_returns(returns: pd.Series) -> pd.Series:
    r = returns.dropna()
    return (1.0 + r).groupby(r.index.year).prod() - 1.0


def format_stats(stats: dict) -> dict:
    pct = {"total_return", "cagr", "ann_vol", "max_drawdown", "worst_day", "worst_month",
           "best_year", "worst_year", "pct_positive_months", "avg_gross_exposure",
           "time_in_market", "win_rate", "avg_win_pct_equity", "avg_loss_pct_equity",
           "expectancy_pct_equity", "stop_exits_pct", "annual_cost_drag", "annual_turnover"}
    out = {}
    for k, v in stats.items():
        if isinstance(v, (float, np.floating)):
            out[k] = f"{v:.2%}" if k in pct else f"{v:.2f}"
        else:
            out[k] = v
    return out
