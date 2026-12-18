# Portfolio comparison

*From `scripts/90_summary.py` and `scripts/91_diagnostics.py`. Benchmark: the part of frozen BestBot that can be
recomputed in the cloud, the bitcoin trend version B sleeve at 1:1 with Capital.com's 7.2 bp a side, via BestBot's own
engine (`bestbot_core.engines`, unchanged). The US Tech 100 bracket sleeve (40% live) needs the PC's minute data, so
its correlation with any candidate is **not measured** here.*

Only families that reached "promising" are combined (90% benchmark + 10% candidate, daily rebalanced, 2023-26 OOS;
index candidates earn nothing on weekends).

| Candidate | Corr. with benchmark | Candidate on benchmark's worst 5% days | Benchmark Sharpe | Mix Sharpe | p (mix not better) | Return a year: benchmark -> mix | Worst drop: benchmark -> mix |
|---|---:|---:|---:|---:|---:|---|---|
| F5.2-QQQ curve flattening | 0.08 | -13.6 bp | 0.98 | 1.05 | 0.04 | 19.9% -> 19.5% | -21.4% -> -19.9% |
| F5.2-SPY curve flattening | 0.10 | -11.6 bp | 0.98 | 1.02 | 0.03 | 19.9% -> 18.8% | -21.4% -> -18.8% |
| F8.4 Monday follows weekend | 0.12 | 0.0 bp | 0.98 | 1.00 | 0.34 | 19.9% -> 18.4% | -21.4% -> -19.3% |
| *reference: 10% buy-and-hold QQQ* | | | 0.98 | **1.06** | | 19.9% -> 20.1% | -21.4% -> -19.1% |
| *reference: 10% buy-and-hold SPY* | | | 0.98 | 1.03 | | 19.9% -> 19.3% | -21.4% -> -19.0% |

**Reading:** every candidate lowers the portfolio's return and slightly lowers its worst drop, which is what any
low-correlation slice does. The F5.2 rules improve the mix no more than a plain index slice would, so their timing
adds nothing at the portfolio level. F8.4 adds nothing. Both F5.2 candidates also lose on the benchmark's worst
days (no tail protection).

**Not measured (needs the PC):** correlation of daily returns and of trade outcomes with the US Tech 100 sleeve,
exposure overlap with it (both F5.2 rules hold US Tech 100 / US 500 overnight while the live sleeve trades the same
index intraday), and the effect on BESTBOT+ as a whole. Extra capital/margin: at 1:1 none beyond the position; at
Capital.com's 5% index margin, a $28 US Tech 100 minimum needs $1.40 of margin.
