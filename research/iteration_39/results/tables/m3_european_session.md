# m3_european_session: every configuration, net of costs

Sharpe training / validation / OOS; OOS return a year, worst drawdown, trades, win rate. **Bold** = the training-chosen pick.


## F3.1-QQQ: trade the US session in the direction of the DAX opening gap
Status **Rejected**; OOS p 0.775, Holm p 1.000, DSR 0.16; checks: P1_training_sharpe_gt_0 no, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs no, P6_half_of_neighbors_positive_train_and_val no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| k=0.5 | -0.76 | -1.12 | -0.65 | -8.1% | -39.8% | 328 | +47.3% | -12.2% |
| k=1.0 | -0.67 | -0.25 | -0.73 | -6.4% | -26.1% | 104 | +46.2% | -12.2% |
| **k=1.5** | -0.56 | -0.23 | -0.38 | -1.3% | -9.4% | 33 | +48.5% | -3.7% |

## F3.2-QQQ: trade the US session against the DAX opening gap
Status **Rejected**; OOS p 0.336, Holm p 1.000, DSR 0.57; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val yes

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| k=0.5 | 0.28 | 0.58 | 0.09 | +0.4% | -20.5% | 328 | +48.5% | -4.8% |
| k=1.0 | 0.46 | 0.01 | 0.49 | +3.8% | -13.1% | 104 | +50.0% | -3.0% |
| **k=1.5** | 0.49 | 0.12 | 0.18 | +0.5% | -5.5% | 33 | +48.5% | -1.6% |

## F3.3-QQQ: Europe and US gaps disagree: follow one of them
Status **Rejected**; OOS p 0.588, Holm p 1.000, DSR 0.24; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs no, P6_half_of_neighbors_positive_train_and_val no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| follow_europe | -0.37 | -0.85 | -0.04 | -0.1% | -3.4% | 19 | +47.4% | -1.7% |
| **follow_us_gap** | 0.27 | 0.74 | -0.11 | -0.3% | -4.8% | 19 | +52.6% | -3.5% |

## F3.4-QQQ: Nikkei's same-date return predicts the US session
Status **Rejected**; OOS p 0.487, Holm p 1.000, DSR 0.38; checks: P1_training_sharpe_gt_0 no, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs no, P6_half_of_neighbors_positive_train_and_val no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| momentum_k=0.5 | -0.24 | -0.01 | -0.61 | -9.0% | -47.0% | 541 | +47.5% | -12.2% |
| momentum_k=1.0 | -0.36 | 0.68 | -0.53 | -6.4% | -40.0% | 303 | +47.5% | -12.2% |
| reversal_k=0.5 | -0.37 | -0.69 | -0.18 | -3.4% | -26.3% | 541 | +49.2% | -5.3% |
| **reversal_k=1.0** | -0.09 | -1.16 | -0.01 | -0.8% | -19.1% | 303 | +47.5% | -5.3% |

## F3.1-SPY: trade the US session in the direction of the DAX opening gap
Status **Rejected**; OOS p 0.808, Holm p 1.000, DSR 0.14; checks: P1_training_sharpe_gt_0 no, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs no, P6_half_of_neighbors_positive_train_and_val no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| k=0.5 | -0.51 | -1.20 | -0.74 | -7.2% | -34.6% | 328 | +48.8% | -11.2% |
| k=1.0 | -0.43 | -0.37 | -0.68 | -5.0% | -22.9% | 104 | +46.2% | -11.2% |
| **k=1.5** | -0.32 | -0.09 | -0.41 | -1.2% | -8.4% | 33 | +42.4% | -3.1% |

## F3.2-SPY: trade the US session against the DAX opening gap
Status **Rejected**; OOS p 0.334, Holm p 1.000, DSR 0.53; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val yes

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| k=0.5 | -0.06 | 0.46 | 0.04 | -0.1% | -19.8% | 328 | +46.6% | -3.6% |
| k=1.0 | 0.19 | 0.04 | 0.39 | +2.6% | -14.0% | 104 | +50.0% | -2.4% |
| **k=1.5** | 0.23 | -0.07 | 0.17 | +0.4% | -5.2% | 33 | +54.5% | -1.6% |

## F3.3-SPY: Europe and US gaps disagree: follow one of them
Status **Rejected**; OOS p 0.604, Holm p 1.000, DSR 0.25; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs no, P6_half_of_neighbors_positive_train_and_val no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| follow_europe | -0.32 | -1.29 | -0.05 | -0.1% | -5.1% | 23 | +43.5% | -1.5% |
| **follow_us_gap** | 0.18 | 1.15 | -0.15 | -0.4% | -3.3% | 23 | +56.5% | -2.4% |

## F3.4-SPY: Nikkei's same-date return predicts the US session
Status **Rejected**; OOS p 0.479, Holm p 1.000, DSR 0.36; checks: P1_training_sharpe_gt_0 no, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs no, P6_half_of_neighbors_positive_train_and_val no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| momentum_k=0.5 | -0.37 | 0.13 | -0.82 | -9.1% | -41.8% | 541 | +47.7% | -11.2% |
| momentum_k=1.0 | -0.47 | 0.96 | -0.66 | -6.3% | -32.6% | 303 | +46.9% | -11.2% |
| reversal_k=0.5 | -0.54 | -1.08 | -0.18 | -2.5% | -19.2% | 541 | +47.1% | -4.3% |
| **reversal_k=1.0** | -0.18 | -1.61 | -0.01 | -0.5% | -14.7% | 303 | +47.2% | -4.3% |
