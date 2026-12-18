"""Render every configuration of every family (all periods) as markdown tables: results/tables/<module>.md.
OOS figures for non-picked configurations are shown for transparency only; they chose nothing."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import evaluate as E  # noqa: E402

MODULES = ["m2_gap_reversal", "m3_european_session", "m5_bond_equity", "m6_btc_positioning", "m7_breadth",
           "m8_btc_calendar"]


def f(x, pct=False):
    if x is None or x != x:
        return "NA"
    return f"{x:+.1%}" if pct else f"{x:.2f}"


if __name__ == "__main__":
    summ = {r["family"]: r for r in json.loads((E.RESULTS / "summary.json").read_text())["table"]}
    (E.RESULTS / "tables").mkdir(exist_ok=True)
    for m in MODULES:
        j = json.loads((E.RESULTS / f"{m}.json").read_text())
        lines = [f"# {m}: every configuration, net of costs\n",
                 "Sharpe training / validation / OOS; OOS return a year, worst drawdown, trades, win rate. "
                 "**Bold** = the training-chosen pick.\n"]
        for fam in j["families"]:
            s = summ[fam["family"]]
            lines += [f"\n## {fam['family']}: {fam['hypothesis']}",
                      f"Status **{s['status']}**; OOS p {s['oos_p']:.3f}, Holm p {s['holm_p']:.3f}, "
                      f"DSR {f(s['dsr'])}; checks: " + ", ".join(f"{k} {'yes' if v else 'no'}" for k, v in fam["checks"].items()),
                      "", "| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |",
                      "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
            for n, c in fam["configs"].items():
                o = c["out_of_sample"]
                name = f"**{n}**" if n == fam["pick"] else n
                lines.append(f"| {name} | {f(c['training'].get('sharpe'))} | {f(c['validation'].get('sharpe'))} | "
                             f"{f(o.get('sharpe'))} | {f(o.get('cagr'), True)} | {f(o.get('max_drawdown'), True)} | "
                             f"{o.get('n_trades', 'NA')} | {f(o.get('win_rate'), True) if 'win_rate' in o else 'NA'} | "
                             f"{f(o.get('worst_trade'), True) if 'worst_trade' in o else 'NA'} |")
        (E.RESULTS / "tables" / f"{m}.md").write_text("\n".join(lines) + "\n")
    print("ok")
