# m8_btc_calendar: every configuration, net of costs

Sharpe training / validation / OOS; OOS return a year, worst drawdown, trades, win rate. **Bold** = the training-chosen pick.


## F8.1: hold bitcoin only over the weekend
Status **Rejected**; OOS p 0.072, Holm p 1.000, DSR 0.83; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return yes, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fri16-mon00 | 0.65 | -0.41 | 0.57 | +9.5% | -31.8% | 205 | +57.6% | -8.8% |
| **fri16-mon14** | 0.89 | -0.31 | 0.73 | +15.5% | -31.9% | 205 | +54.1% | -18.1% |
| sat00-mon00 | 0.32 | -0.28 | 0.30 | +3.7% | -30.6% | 205 | +52.7% | -8.7% |
| sat00-mon14 | 0.62 | -0.20 | 0.52 | +9.4% | -34.9% | 205 | +54.6% | -15.6% |

## F8.2: version B, but flat over the weekend
Status **Rejected**; OOS p 0.117, Holm p 1.000, DSR 0.88; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return yes, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val yes, overlay_beats_version_B_val_and_oos no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fri16-mon00 | 1.40 | 0.04 | 0.70 | +11.7% | -22.0% | 303 | +50.2% | -5.5% |
| fri16-mon14 | 1.36 | 0.08 | 0.68 | +10.6% | -22.7% | 303 | +50.5% | -5.5% |
| **sat00-mon00** | 1.52 | 0.27 | 0.67 | +11.8% | -23.7% | 303 | +51.2% | -7.8% |
| sat00-mon14 | 1.49 | 0.32 | 0.65 | +10.7% | -26.4% | 303 | +51.5% | -8.8% |

## F8.3: after a big Friday, trade the weekend
Status **Rejected**; OOS p 0.836, Holm p 1.000, DSR 0.10; checks: P1_training_sharpe_gt_0 no, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs no, P6_half_of_neighbors_positive_train_and_val no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| continue_k=1.0 | -0.32 | 0.19 | -0.38 | -4.0% | -22.3% | 59 | +45.8% | -4.4% |
| continue_k=1.5 | -0.47 | -0.59 | -0.08 | -0.9% | -19.3% | 34 | +52.9% | -4.4% |
| reverse_k=1.0 | -0.18 | -0.76 | -0.32 | -3.4% | -21.7% | 59 | +45.8% | -7.1% |
| **reverse_k=1.5** | -0.02 | 0.20 | -0.43 | -3.5% | -22.3% | 34 | +41.2% | -5.5% |

## F8.4: the weekend's move predicts Monday
Status **Promising, needs further testing**; OOS p 0.225, Holm p 1.000, DSR 0.26; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return yes, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val yes

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| follow_k=0.0 | 0.11 | 0.33 | 0.53 | +9.2% | -40.4% | 205 | +47.8% | -8.6% |
| **follow_k=1.0** | 0.57 | 0.86 | 0.37 | +3.5% | -21.2% | 28 | +50.0% | -8.6% |
| fade_k=0.0 | -0.70 | -0.77 | -1.42 | -26.7% | -76.5% | 205 | +46.8% | -9.8% |
| fade_k=1.0 | -0.77 | -1.03 | -0.60 | -6.8% | -34.2% | 28 | +46.4% | -9.6% |

## F8.5: hold bitcoin only in one session each day
Status **Rejected**; OOS p 1.000, Holm p 1.000, DSR 0.00; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return no, P5_oos_sharpe_gt_0_at_2x_costs no, P6_half_of_neighbors_positive_train_and_val no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| asia_00-08 | -1.46 | -1.53 | -2.42 | -42.0% | -89.0% | 1430 | +45.9% | -9.5% |
| europe_08-13 | -1.22 | -1.41 | -1.70 | -26.1% | -71.3% | 1430 | +47.6% | -5.5% |
| **us_13-21** | 0.02 | -1.29 | -1.56 | -43.5% | -91.5% | 1430 | +46.5% | -8.5% |
| late_21-24 | -0.54 | -1.38 | -2.34 | -30.1% | -76.8% | 1430 | +46.7% | -4.7% |
