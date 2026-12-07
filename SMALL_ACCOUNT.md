# A $20 account: what each path did (2021–2026)

*From `bestbot_core/small_account.py` (written before the run; diagnostic, nothing tuned). Positions are rounded down to Capital.com's minimum lots: 0.001 US Tech 100 contract (about $26.91 today) and 0.0001 bitcoin (about $4.63). Only the 2021–2026 data the profiles weren't chosen on is used. The windows overlap, so they aren't independent. This is research, not investment advice.*

## After 1 year (59 monthly starts)
| Path | Median ending value | Bad case (10th pct) | Good case (90th pct) | Ended below $20 | Fell to $10 at some point |
|---|---|---|---|---|---|
| cash (paper first) | $20.00 | $20.00 | $20.00 | 0% | 0% |
| bitcoin trend only, 1:1 | $21.99 | $18.79 | $27.75 | 24% | 0% |
| conservative | $22.53 | $19.09 | $25.86 | 14% | 0% |
| balanced | $24.97 | $19.30 | $32.32 | 15% | 0% |
| aggressive (over EU cap) | $21.57 | $12.75 | $43.93 | 46% | 10% |
| 1:1 reference | $21.37 | $19.43 | $23.48 | 15% | 0% |

## After 3 years (35 monthly starts)
| Path | Median ending value | Bad case (10th pct) | Good case (90th pct) | Ended below $20 | Fell to $10 at some point |
|---|---|---|---|---|---|
| cash (paper first) | $20.00 | $20.00 | $20.00 | 0% | 0% |
| bitcoin trend only, 1:1 | $29.53 | $26.81 | $33.62 | 0% | 0% |
| conservative | $31.89 | $28.82 | $33.24 | 0% | 0% |
| balanced | $46.71 | $36.02 | $51.83 | 0% | 0% |
| aggressive (over EU cap) | $38.48 | $29.07 | $60.43 | 0% | 29% |
| 1:1 reference | $25.09 | $22.29 | $26.22 | 0% | 0% |

## Does the small size hurt? Median ending value per $20 started
| Path | 1 year, $20 account | 1 year, $100 account | 3 years, $20 account | 3 years, $100 account |
|---|---|---|---|---|
| cash (paper first) | $20.00 | $20.00 | $20.00 | $20.00 |
| bitcoin trend only, 1:1 | $21.99 | $22.05 | $29.53 | $31.64 |
| conservative | $22.53 | $22.84 | $31.89 | $35.05 |
| balanced | $24.97 | $25.37 | $46.71 | $50.84 |
| aggressive (over EU cap) | $21.57 | $20.77 | $38.48 | $38.99 |
| 1:1 reference | $21.37 | $22.14 | $25.09 | $28.75 |

## The US Tech 100 minimum
- In the 1-year windows, the conservative path skipped about 43 trading sessions a year with a signal, because its US Tech 100 position was smaller than one minimum lot. The 1:1 reference skipped about 126.
## For scale
At each path's 3-year median pace, starting from $20 with no money added:

| Path | Yearly pace | Years to reach $100 | Years to reach $1,000 |
|---|---|---|---|
| bitcoin trend only, 1:1 | +13.9% | 12 | 30 |
| conservative | +16.8% | 10 | 25 |
| balanced | +32.7% | 6 | 14 |
| aggressive (over EU cap) | +24.4% | 7 | 18 |
| 1:1 reference | +7.8% | 21 | 52 |

These are past medians over overlapping windows, not a forecast.
