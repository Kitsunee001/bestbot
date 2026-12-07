# BestBot backtest: leverage and optimization

*Generated 2026-12-06T23:52:25+00:00 by `bestbot_core/backtest.py` (the method is pre-registered in its docstring). Backtests are not a forecast. Both strategies were developed on this data, so even the 2023–26 window has been seen; the paper test from 2026-12-07 is the real test. This is research, not investment advice.*

## What was optimized
- **1,056 combinations** (886 distinct portfolios). The grid varies four things:
  - the share of the account in bitcoin (0–100% in steps of 10%);
  - bitcoin leverage (1–20x);
  - US Tech 100 leverage (1–100x);
  - the US Tech 100 stop (on or off).
- **The signals themselves were not re-tuned.** Re-fitting them on data we've already studied would fit noise.
- **Each profile was chosen on 2015–2020 only,** then checked on 2021–22 and 2023–26.
- **Costs:** 1 bp per side on US Tech 100 and 10 bp on bitcoin, both multiplied by the leverage.
- **Overnight fee:** Capital.com's fee applies to leveraged bitcoin, on the full position, at (T-bill + 4%) a year.
- **Margin stop-outs:** a position closes when it loses half its margin, watched on minute data for US Tech 100.

## The profiles
| Profile | In bitcoin | Bitcoin leverage | US Tech 100 leverage | US Tech 100 stop |
|---|---|---|---|---|
| Conservative | 70% | 1:1 | 3:1 | 1 sigma |
| Balanced | 60% | 2:1 | 5:1 | 1 sigma |
| Aggressive | 100% | 3:1 | 1:1 | none |
| 1:1 reference | 50% | 1:1 | 1:1 | 1 sigma |

## Results by period (yearly growth, worst drop, Sharpe)
| Profile | 2015–20 (training) | 2021–22 (validation) | 2023–26 (out of sample) | $100 from 2015-06 |
|---|---|---|---|---|
| Conservative | +63.2%, -19%, 2.04 | +17.1%, -12%, 0.85 | +17.8%, -20%, 1.11 | $4,033 |
| Balanced | +123.2%, -34%, 1.94 | +31.5%, -22%, 0.89 | +27.7%, -38%, 0.98 | $40,157 |
| Aggressive | +326.4%, -80%, 1.91 | -9.5%, -73%, 0.29 | +38.2%, -56%, 0.83 | $967,492 |
| 1:1 reference | +42.3%, -15%, 2.00 | +10.3%, -9%, 0.73 | +12.3%, -14%, 1.11 | $1,381 |

## Risk across start dates (monthly starts 2015-06 to 2026-10, held to 2026-11)
| Profile | Starts that lost 50% at some point | Starts that lost 90% | Median yearly growth |
|---|---|---|---|
| Conservative | 0% | 0% | +20.8% |
| Balanced | 0% | 0% | +35.2% |
| Aggressive | 11% | 0% | +39.2% |
| 1:1 reference | 0% | 0% | +13.9% |

## Each strategy alone at each leverage (2015-06 to 2026-11)
| Strategy | Leverage | Yearly growth | Worst drop | $100 became | Starts that lost 90% |
|---|---|---|---|---|---|
| US Tech 100 (no stop) | 1:1 | +5.3% | -12% | $180 | 0% |
| US Tech 100 (no stop) | 2:1 | +10.1% | -23% | $302 | 0% |
| US Tech 100 (no stop) | 3:1 | +14.3% | -33% | $468 | 0% |
| US Tech 100 (no stop) | 5:1 | +21.1% | -50% | $910 | 0% |
| US Tech 100 (no stop) | 10:1 | +26.4% | -79% | $1,485 | 0% |
| US Tech 100 (no stop) | 20:1 | -11.9% | -97% | $23 | 25% |
| US Tech 100 (no stop) | 50:1 | -97.7% | -100% | wiped out | 98% |
| US Tech 100 (no stop) | 100:1 | -100.0% | -100% | wiped out | 98% |
| US Tech 100 (1-sigma stop) | 1:1 | +5.9% | -11% | $193 | 0% |
| US Tech 100 (1-sigma stop) | 2:1 | +11.4% | -22% | $345 | 0% |
| US Tech 100 (1-sigma stop) | 3:1 | +16.5% | -31% | $578 | 0% |
| US Tech 100 (1-sigma stop) | 5:1 | +25.2% | -48% | $1,333 | 0% |
| US Tech 100 (1-sigma stop) | 10:1 | +36.9% | -76% | $3,725 | 0% |
| US Tech 100 (1-sigma stop) | 20:1 | +15.1% | -96% | $507 | 14% |
| US Tech 100 (1-sigma stop) | 50:1 | -93.6% | -100% | wiped out | 97% |
| US Tech 100 (1-sigma stop) | 100:1 | -100.0% | -100% | wiped out | 98% |
| Bitcoin trend | 1:1 | +44.8% | -37% | $7,075 | 0% |
| Bitcoin trend | 2:1 | +84.9% | -64% | $118,356 | 0% |
| Bitcoin trend | 3:1 | +122.0% | -80% | $967,492 | 0% |
| Bitcoin trend | 5:1 | +77.2% | -98% | $72,199 | 1% |
| Bitcoin trend | 10:1 | -64.1% | -100% | wiped out | 86% |
| Bitcoin trend | 20:1 | -100.0% | -100% | wiped out | 96% |

## Read this before using leverage
- **Leverage multiplies losses as well as gains.** The worst drops above are what actually happened in the backtest, and a live drop can be deeper.
- **Your account may cap leverage.** EU retail accounts allow at most 20:1 on major indices and 2:1 on crypto.
- **Overnight fees:** bitcoin above 1:1 pays them every night; US Tech 100 pays none, because it is flat every night.
- **The profiles are chosen on 2015–2020.** How they did afterwards is the honest part of this report.
