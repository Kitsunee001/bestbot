# m2_gap_reversal: every configuration, net of costs

Sharpe training / validation / OOS; OOS return a year, worst drawdown, trades, win rate. **Bold** = the training-chosen pick.


## F2.1-QQQ: fade positive gaps (short at the open)
Status **Rejected**; OOS p 0.248, Holm p 1.000, DSR 0.61; checks: P1_training_sharpe_gt_0 no, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| k=0.5 | -0.49 | -0.29 | 0.22 | +1.5% | -13.3% | 215 | +47.0% | -2.6% |
| k=1.0 | -0.52 | -0.08 | 0.42 | +1.9% | -3.9% | 68 | +50.0% | -1.9% |
| k=1.5 | -0.24 | -0.03 | 0.41 | +1.5% | -2.8% | 18 | +38.9% | -1.4% |
| **k=2.0** | -0.15 | 0.03 | 0.31 | +0.3% | -1.3% | 7 | +42.9% | -0.9% |

## F2.2-QQQ: fade negative gaps (long at the open)
Status **Rejected**; OOS p 0.609, Holm p 1.000, DSR 0.39; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs no, P6_half_of_neighbors_positive_train_and_val yes

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **k=0.5** | 0.15 | -0.31 | -0.12 | -1.2% | -13.3% | 153 | +51.0% | -5.3% |
| k=1.0 | 0.11 | 0.40 | 0.02 | -0.0% | -10.0% | 56 | +51.8% | -3.6% |
| k=1.5 | 0.14 | 0.71 | -0.27 | -0.8% | -6.2% | 17 | +52.9% | -3.5% |
| k=2.0 | 0.11 | 0.21 | 0.03 | +0.0% | -2.9% | 7 | +42.9% | -1.3% |

## F2.3-QQQ: fade either side, only when VIX > 20
Status **Rejected**; OOS p 0.248, Holm p 1.000, DSR 0.61; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| k=0.5 | -0.12 | -0.43 | 0.30 | +1.9% | -9.3% | 81 | +49.4% | -3.6% |
| k=1.0 | -0.32 | 0.24 | 0.48 | +2.3% | -8.6% | 28 | +46.4% | -3.6% |
| k=1.5 | -0.04 | 0.53 | 0.55 | +2.0% | -2.3% | 13 | +46.2% | -1.3% |
| **k=2.0** | 0.12 | -0.07 | 0.32 | +0.5% | -1.5% | 6 | +50.0% | -1.3% |

## F2.1-SPY: fade positive gaps (short at the open)
Status **Rejected**; OOS p 0.774, Holm p 1.000, DSR 0.04; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs no, P6_half_of_neighbors_positive_train_and_val no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| k=0.5 | -0.74 | -0.49 | -0.11 | -0.8% | -7.4% | 225 | +44.9% | -2.1% |
| k=1.0 | -0.60 | 0.31 | 0.41 | +1.5% | -3.6% | 53 | +49.1% | -1.8% |
| k=1.5 | -0.33 | 0.67 | 0.72 | +2.2% | -1.1% | 16 | +62.5% | -0.7% |
| **k=2.0** | 0.20 | 0.06 | -0.35 | -0.1% | -0.7% | 5 | +60.0% | -0.4% |

## F2.2-SPY: fade negative gaps (long at the open)
Status **Rejected**; OOS p 0.449, Holm p 1.000, DSR 0.31; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs no, P6_half_of_neighbors_positive_train_and_val yes

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| k=0.5 | -0.37 | -0.62 | 0.13 | +0.5% | -7.8% | 152 | +52.6% | -3.6% |
| **k=1.0** | 0.26 | 0.02 | 0.05 | +0.1% | -7.1% | 63 | +52.4% | -3.6% |
| k=1.5 | 0.10 | 0.15 | -0.06 | -0.2% | -5.1% | 17 | +47.1% | -3.6% |
| k=2.0 | 0.17 | -0.42 | -0.16 | -0.2% | -2.9% | 7 | +42.9% | -1.6% |
