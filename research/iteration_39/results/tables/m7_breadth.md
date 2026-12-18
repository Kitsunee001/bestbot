# m7_breadth: every configuration, net of costs

Sharpe training / validation / OOS; OOS return a year, worst drawdown, trades, win rate. **Bold** = the training-chosen pick.


## F7.1-SPY: hold SPY by equal-weight minus cap-weight momentum
Status **Rejected**; OOS p 0.165, Holm p 1.000, DSR 0.65; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return yes, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val yes, M7_beats_buy_and_hold_oos no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| strong_h=21 | 0.35 | -0.30 | 0.42 | +4.5% | -18.1% | 21 | +76.2% | -11.6% |
| **strong_h=63** | 0.51 | -0.02 | 0.39 | +3.9% | -14.0% | 10 | +80.0% | -4.9% |
| weak_h=21 | 0.21 | 0.57 | 0.62 | +5.6% | -10.6% | 20 | +60.0% | -4.8% |
| weak_h=63 | 0.08 | 0.11 | 0.66 | +6.5% | -14.2% | 9 | +66.7% | -8.1% |

## F7.1-QQQ: hold QQQ by equal-weight minus cap-weight momentum
Status **Rejected**; OOS p 0.108, Holm p 1.000, DSR 0.78; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return yes, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val no, M7_beats_buy_and_hold_oos no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| strong_h=21 | 0.54 | -0.56 | -0.09 | -2.8% | -28.7% | 18 | +50.0% | -14.2% |
| **strong_h=63** | 0.81 | 0.06 | 0.51 | +6.6% | -16.4% | 12 | +75.0% | -4.6% |
| weak_h=21 | 0.70 | 0.34 | 1.49 | +21.5% | -11.5% | 17 | +70.6% | -5.4% |
| weak_h=63 | 0.61 | -0.62 | 0.75 | +10.9% | -17.6% | 11 | +72.7% | -9.8% |

## F7.2: hold QQQ by semiconductors minus QQQ momentum
Status **Rejected**; OOS p 0.012, Holm p 0.336, DSR 0.94; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return yes, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val no, M7_beats_buy_and_hold_oos yes

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| strong_h=21 | 0.08 | -0.19 | 0.98 | +12.9% | -14.4% | 22 | +59.1% | -6.8% |
| **strong_h=63** | 0.36 | -0.24 | 0.98 | +14.2% | -14.2% | 12 | +66.7% | -2.5% |
| weak_h=21 | 0.21 | -0.25 | 0.34 | +4.4% | -23.7% | 23 | +65.2% | -8.9% |
| weak_h=63 | -0.05 | -0.20 | 0.30 | +3.5% | -22.3% | 12 | +83.3% | -11.6% |

## F7.3: after a 63-day-high breakout in QQQ, hold only when breadth is strong
Status **Rejected**; OOS p 0.223, Holm p 1.000, DSR 0.40; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val yes, M7_beats_buy_and_hold_oos no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| rel_h=21_hold=5 | 0.15 | 0.08 | 0.05 | +0.1% | -8.3% | 6 | +66.7% | -4.6% |
| rel_h=21_hold=10 | 0.66 | 0.54 | 0.25 | +0.9% | -8.7% | 6 | +66.7% | -7.1% |
| rel_h=63_hold=5 | 0.43 | -0.43 | 0.19 | +0.6% | -4.8% | 4 | +50.0% | -0.7% |
| **rel_h=63_hold=10** | 0.80 | -0.22 | 0.18 | +0.7% | -4.9% | 3 | +66.7% | -0.7% |
