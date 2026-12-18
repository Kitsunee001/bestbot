# m6_btc_positioning: every configuration, net of costs

Sharpe training / validation / OOS; OOS return a year, worst drawdown, trades, win rate. **Bold** = the training-chosen pick.


## F6.A: version B goes flat after crowded-long days
Status **Rejected**; OOS p 0.335, Holm p 1.000, DSR 0.62; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val yes, overlay_beats_version_B_val_and_oos no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| q=0.8_H=3 | 0.66 | 1.94 | 0.30 | +3.8% | -20.8% | NA | NA | NA |
| q=0.8_H=7 | 0.65 | 2.03 | 0.27 | +3.2% | -20.8% | NA | NA | NA |
| q=0.9_H=3 | 0.53 | 1.70 | 0.30 | +3.8% | -20.8% | NA | NA | NA |
| **q=0.9_H=7** | 0.69 | 1.70 | 0.27 | +3.2% | -20.8% | NA | NA | NA |

## F6.B: buy bitcoin after a leverage flush
Status **Rejected**; OOS p 0.213, Holm p 1.000, DSR 0.79; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return yes, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val yes

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **q=0.1_H=3** | 0.07 | -0.61 | 0.48 | +1.5% | -2.8% | 2 | +50.0% | -0.2% |
| q=0.1_H=7 | -0.03 | -0.19 | 0.35 | +1.5% | -4.4% | 2 | +50.0% | -1.9% |
| q=0.2_H=3 | 0.03 | 1.38 | -0.34 | -5.4% | -28.2% | 8 | +37.5% | -20.4% |
| q=0.2_H=7 | 0.03 | 1.51 | -0.05 | -2.3% | -30.0% | 7 | +42.9% | -11.4% |
