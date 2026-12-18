"""Stage 7-8: Holm correction over every trading family, final verdicts, portfolio check (P8) against the
cloud-computable BestBot benchmark (bitcoin trend version B at 1:1, 45% weight as live), and the small-account
check (P7). Run after the module scripts: python research/iteration_39/scripts/90_summary.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import btc as B, data as D, evaluate as E  # noqa: E402
from qtr.montecarlo import stationary_bootstrap_idx  # noqa: E402

MODULES = ["m2_gap_reversal", "m3_european_session", "m5_bond_equity", "m6_btc_positioning", "m7_breadth",
           "m8_btc_calendar"]
# Capital.com minimums from the project (SMALL_ACCOUNT.md and the 2026-12-18 notes): US Tech 100 0.001 contract,
# US 500 0.01 contract, bitcoin 0.0001. Notional = minimum x the latest price.
MIN_UNITS = {"QQQ": ("US Tech 100", 0.001, "^NDX"), "SPY": ("US 500", 0.01, "^GSPC"), "BTC": ("bitcoin", 0.0001, "BTC-USD")}
ACCOUNTS = (20, 50, 100, 250, 500, 1000)


def market_of(fid: str) -> str:
    return "QQQ" if "QQQ" in fid or fid.startswith(("F7.2", "F7.3")) else "SPY" if "SPY" in fid else "BTC"


def extra_ok(checks: dict) -> bool:
    return all(v for k, v in checks.items() if not k.startswith("P"))


def portfolio(fid: str, bench: pd.Series) -> dict:
    """OOS: 90% benchmark + 10% candidate vs the benchmark alone, on calendar days (index candidates earn 0 on
    weekends). Also daily correlation and the candidate's mean on the benchmark's worst 5% of days."""
    c = pd.read_csv(Path(__file__).resolve().parents[1] / "data" / "series" / f"{fid}.csv", index_col=0,
                    parse_dates=True)["r"]
    c.index = c.index.tz_localize(None) if c.index.tz is not None else c.index
    a, b = E.SPLIT["out_of_sample"] if not fid.startswith("F6") else E.POSITIONING_SPLIT["out_of_sample"]
    idx = bench.loc[a:b].index
    cc, bb = c.reindex(idx).fillna(0.0), bench.loc[a:b]
    mix = 0.9 * bb + 0.1 * cc
    s_b, s_m = E.stats(bb, ppy=365), E.stats(mix, ppy=365)
    worst = bb <= bb.quantile(0.05)
    rng = np.random.default_rng(E.SEED)
    diffs = []
    for _ in range(1000):
        ii = stationary_bootstrap_idx(len(idx), 10, rng)
        x, y = mix.values[ii], bb.values[ii]
        diffs.append(x.mean() / x.std() - y.mean() / y.std())
    return {"corr_daily": float(cc.corr(bb)), "candidate_mean_on_benchmark_worst_5pct_days_bp": float(cc[worst].mean() * 1e4),
            "benchmark_oos_sharpe": s_b["sharpe"], "mix_oos_sharpe": s_m["sharpe"],
            "benchmark_oos_cagr": s_b["cagr"], "mix_oos_cagr": s_m["cagr"],
            "benchmark_maxdd": s_b["max_drawdown"], "mix_maxdd": s_m["max_drawdown"],
            "p_mix_not_better": float(np.mean(np.array(diffs) <= 0)),
            "P8_does_not_lower_sharpe": bool(s_m["sharpe"] >= s_b["sharpe"])}


def small_account(market: str, weight: float) -> dict:
    name, unit, px_sym = MIN_UNITS[market]
    px = float(D.yahoo_daily(px_sym)["close"].iloc[-1])
    min_notional = unit * px
    return {"instrument": name, "minimum_units": unit, "price_used": round(px, 2),
            "minimum_notional_usd": round(min_notional, 2), "weight_assumed": weight,
            "smallest_account_at_1to1": round(min_notional / weight, 0),
            "tradable": {str(a): bool(a * weight >= min_notional) for a in ACCOUNTS}}


if __name__ == "__main__":
    fams = []
    for m in MODULES:
        j = json.loads((E.RESULTS / f"{m}.json").read_text())
        for f in j["families"]:
            f["module"] = m
            fams.append(f)
    hp = E.holm({f["family"]: f["oos_p_value"] for f in fams})
    tb = B.trend_b()
    bench = B.sleeve(tb)
    rows = []
    for f in fams:
        f["holm_p"] = hp[f["family"]]
        v = E.verdict(f, f["holm_p"])
        if not extra_ok(f["checks"]):
            v = "Rejected"
        mk = market_of(f["family"])
        f["small_account"] = small_account(mk, 1.0)
        if v != "Rejected":
            f["portfolio"] = portfolio(f["family"], bench)
            if v.startswith("Passed") and not (f["portfolio"]["P8_does_not_lower_sharpe"]
                                               and f["small_account"]["smallest_account_at_1to1"] <= 1000):
                v = "Promising, needs further testing"
            elif v.startswith("Passed"):
                v = "Passed"
        f["status"] = v
        o = f["configs"][f["pick"]]["out_of_sample"]
        rows.append({"family": f["family"], "module": f["module"], "hypothesis": f["hypothesis"], "pick": f["pick"],
                     "n_configs": f["n_configs"],
                     "train_sharpe": f["configs"][f["pick"]]["training"].get("sharpe"),
                     "val_sharpe": f["configs"][f["pick"]]["validation"].get("sharpe"),
                     "oos_sharpe": o.get("sharpe"), "oos_cagr": o.get("cagr"), "oos_maxdd": o.get("max_drawdown"),
                     "oos_trades": o.get("n_trades"), "oos_exposure": o.get("exposure"),
                     "oos_p": f["oos_p_value"], "holm_p": f["holm_p"],
                     "dsr": (f.get("dsr_oos_vs_trials") or {}).get("deflated_sharpe_prob"), "status": v})
    tab = pd.DataFrame(rows).sort_values(["status", "oos_sharpe"], ascending=[True, False])
    E.save("summary", {"n_trading_families": len(fams), "n_configurations": int(sum(f["n_configs"] for f in fams)),
                       "table": tab.to_dict("records"),
                       "promising_detail": {f["family"]: {"portfolio": f.get("portfolio"), "small_account": f["small_account"],
                                                          "checks": f["checks"]}
                                            for f in fams if f["status"] != "Rejected"}})
    pd.set_option("display.width", 250)
    print(tab[["family", "pick", "train_sharpe", "val_sharpe", "oos_sharpe", "oos_cagr", "oos_trades", "oos_p", "holm_p", "dsr", "status"]]
          .round(3).to_string(index=False))
    for f in fams:
        if f["status"] != "Rejected":
            print(f["family"], json.dumps(f.get("portfolio"), default=str), f["small_account"]["smallest_account_at_1to1"])
