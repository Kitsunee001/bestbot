# m5_bond_equity: every configuration, net of costs

Sharpe training / validation / OOS; OOS return a year, worst drawdown, trades, win rate. **Bold** = the training-chosen pick.


## F5.1-QQQ: hold the index when bond momentum is positive
Status **Rejected**; OOS p 0.049, Holm p 1.000, DSR 0.89; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return yes, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val yes, M5_beats_buy_and_hold_and_own_momentum_oos no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **SHY_h=21** | 0.64 | -0.12 | 0.72 | +12.7% | -26.4% | 16 | +50.0% | -13.8% |
| SHY_h=63 | 0.62 | -0.02 | 1.19 | +24.1% | -23.5% | 8 | +75.0% | -10.1% |
| SHY_h=126 | 0.57 | 0.02 | 0.78 | +14.8% | -24.1% | 3 | +100.0% | +1.6% |
| SHY_h=252 | 0.60 | 0.37 | 0.69 | +12.9% | -24.1% | 3 | +100.0% | +2.6% |
| IEF_h=21 | 0.59 | 0.52 | 0.90 | +14.7% | -24.2% | 28 | +60.7% | -14.0% |
| IEF_h=63 | 0.57 | 0.66 | 1.04 | +16.7% | -27.9% | 15 | +80.0% | -5.2% |
| IEF_h=126 | 0.49 | 0.52 | 1.25 | +19.0% | -13.6% | 11 | +81.8% | -1.5% |
| IEF_h=252 | 0.53 | -0.12 | 0.53 | +7.7% | -24.3% | 6 | +83.3% | -0.2% |
| TLT_h=21 | 0.54 | 0.64 | 0.88 | +13.4% | -17.6% | 26 | +57.7% | -11.0% |
| TLT_h=63 | 0.49 | 0.17 | 0.61 | +8.5% | -23.9% | 17 | +58.8% | -6.8% |
| TLT_h=126 | 0.45 | 0.18 | 0.65 | +6.7% | -12.9% | 10 | +70.0% | -3.9% |
| TLT_h=252 | 0.59 | 0.75 | 0.27 | +2.8% | -21.5% | 10 | +60.0% | -9.0% |

## F5.2-QQQ: hold the index after the yield curve steepens / flattens
Status **Promising, needs further testing**; OOS p 0.019, Holm p 0.513, DSR 0.93; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return yes, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val yes, M5_beats_buy_and_hold_and_own_momentum_oos yes

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| steepening_h=21 | 0.30 | -0.71 | 0.36 | +4.2% | -17.4% | 26 | +50.0% | -10.6% |
| steepening_h=63 | 0.23 | -0.43 | 0.32 | +3.7% | -20.0% | 12 | +58.3% | -10.6% |
| steepening_h=126 | 0.35 | -0.35 | 0.29 | +3.7% | -25.8% | 10 | +50.0% | -5.6% |
| flattening_h=21 | 0.54 | 0.29 | 0.87 | +13.1% | -23.5% | 26 | +61.5% | -14.0% |
| **flattening_h=63** | 0.62 | 0.06 | 0.91 | +13.7% | -20.0% | 13 | +69.2% | -4.3% |
| flattening_h=126 | 0.54 | -0.05 | 1.23 | +14.0% | -8.9% | 11 | +81.8% | -2.3% |

## F5.1-SPY: hold the index when bond momentum is positive
Status **Rejected**; OOS p 0.046, Holm p 1.000, DSR 0.87; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 no, P3_oos_sharpe_and_return yes, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val yes, M5_beats_buy_and_hold_and_own_momentum_oos no

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **SHY_h=21** | 0.53 | -0.00 | 0.68 | +9.0% | -21.9% | 16 | +62.5% | -7.5% |
| SHY_h=63 | 0.39 | 0.27 | 1.09 | +16.0% | -19.5% | 8 | +87.5% | -3.7% |
| SHY_h=126 | 0.40 | 0.18 | 0.76 | +10.8% | -19.7% | 3 | +100.0% | +0.3% |
| SHY_h=252 | 0.43 | 0.44 | 0.66 | +9.1% | -19.7% | 3 | +100.0% | +2.1% |
| IEF_h=21 | 0.49 | 0.88 | 0.89 | +10.8% | -20.5% | 28 | +64.3% | -12.2% |
| IEF_h=63 | 0.39 | 0.76 | 0.93 | +11.3% | -21.3% | 15 | +86.7% | -6.5% |
| IEF_h=126 | 0.31 | 0.60 | 1.28 | +14.9% | -8.8% | 11 | +90.9% | -1.4% |
| IEF_h=252 | 0.36 | 0.24 | 0.58 | +6.6% | -20.2% | 6 | +100.0% | +0.3% |
| TLT_h=21 | 0.43 | 0.93 | 0.80 | +8.9% | -12.2% | 26 | +61.5% | -8.1% |
| TLT_h=63 | 0.34 | 0.58 | 0.62 | +6.9% | -17.0% | 17 | +64.7% | -4.3% |
| TLT_h=126 | 0.29 | 0.42 | 0.79 | +6.0% | -8.1% | 10 | +80.0% | -0.9% |
| TLT_h=252 | 0.39 | 0.79 | 0.25 | +2.1% | -18.1% | 10 | +40.0% | -5.9% |

## F5.2-SPY: hold the index after the yield curve steepens / flattens
Status **Promising, needs further testing**; OOS p 0.024, Holm p 0.624, DSR 0.88; checks: P1_training_sharpe_gt_0 yes, P2_validation_sharpe_gt_0 yes, P3_oos_sharpe_and_return yes, P5_oos_sharpe_gt_0_at_2x_costs yes, P6_half_of_neighbors_positive_train_and_val yes, M5_beats_buy_and_hold_and_own_momentum_oos yes

| Config | Train | Val | OOS | OOS / yr | OOS max DD | OOS trades | OOS win rate | OOS worst trade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| steepening_h=21 | 0.06 | -0.51 | 0.30 | +2.6% | -11.7% | 26 | +50.0% | -8.7% |
| steepening_h=63 | 0.09 | -0.21 | 0.22 | +1.7% | -12.9% | 12 | +66.7% | -8.7% |
| steepening_h=126 | 0.11 | -0.12 | 0.32 | +3.5% | -20.6% | 10 | +70.0% | -3.2% |
| flattening_h=21 | 0.49 | 0.55 | 0.68 | +7.5% | -19.5% | 26 | +65.4% | -11.9% |
| flattening_h=63 | 0.50 | 0.29 | 0.77 | +8.7% | -14.0% | 13 | +84.6% | -0.5% |
| **flattening_h=126** | 0.54 | 0.20 | 0.89 | +6.9% | -8.3% | 11 | +72.7% | -2.4% |
