# Iteration 39: new sources of alpha (research only)

*2026-12-18. Islam's "Iteration 36" brief; numbered 39 because 36-38 were used earlier that day. Nothing in this folder
is imported by BestBot's live code. Start with `FINAL_RESEARCH_REPORT.md`.*

**Result:** none of 28 pre-registered trading families passed; 3 are "promising, needs further testing" (two of them
add nothing over holding the index); bitcoin positioning data improves next-week volatility forecasts; macro surprises
are blocked by data; the intraday parts need the PC.

## Files
| File | What |
|---|---|
| `RESEARCH_PLAN.md` | the pre-registration (committed before any run) |
| `RESEARCH_LOG.md` | what was done, in order |
| `DATA_SOURCES.md`, `DATA_QUALITY_REPORT.md` | data used, refused, and its quality |
| `EXECUTION_OPTIMIZATION_REPORT.md` ... `BTC_CALENDAR_REPORT.md` | one report per module (1-8) |
| `PORTFOLIO_COMPARISON_REPORT.md`, `SMALL_ACCOUNT_FEASIBILITY.md` | the P7/P8 checks |
| `FINAL_RESEARCH_REPORT.md` | ranked table and conclusions |
| `lib/` | data loaders, cost model, engines, evaluation protocol, forecast tests |
| `scripts/` | one runnable script per module, plus summary, diagnostics and tables |
| `results/` | JSON results, `trials.jsonl` (every family, failures included), `tables/` (every configuration) |
| `tests/` | unit, look-ahead, cost and analyzer tests |

## Reproduce (from the repository root, Python 3.12 with `requirements.txt`)
```
python research/iteration_39/scripts/00_fetch_data.py --minute   # Yahoo + data.binance.vision, cached in data/
python research/iteration_39/scripts/01_data_quality.py
python research/iteration_39/scripts/m1_btc_execution.py
python research/iteration_39/scripts/m2_gap_reversal.py
python research/iteration_39/scripts/m3_european_session.py
python research/iteration_39/scripts/m5_bond_equity.py
python research/iteration_39/scripts/m6_btc_positioning.py
python research/iteration_39/scripts/m7_breadth.py
python research/iteration_39/scripts/m8_btc_calendar.py
python research/iteration_39/scripts/90_summary.py        # Holm over all families, verdicts, P7, P8
python research/iteration_39/scripts/91_diagnostics.py
python research/iteration_39/scripts/92_report_tables.py
python -m pytest research/iteration_39/tests -q
```
Delete `results/trials.jsonl` before a full re-run (each module appends its families). Yahoo's chart API rate-limits;
the loader waits and retries.

**On the PC (needs its files):**
```
python research/iteration_39/scripts/m1_order_log_report.py                      # logs/capital/orders.jsonl
python research/iteration_39/scripts/m1_order_log_report.py <phone orders.jsonl>
```
