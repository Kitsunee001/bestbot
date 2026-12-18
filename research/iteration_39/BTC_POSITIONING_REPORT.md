# Module 6: bitcoin derivatives positioning

**Verdict: no trading signal (both families rejected). One real finding: positioning data improves the forecast of
next-week bitcoin volatility out of sample (R-squared 0.715 -> 0.742, Diebold-Mariano p < 0.001), driven by funding
and the long/short ratio. That passes the pre-registered forecast test but is not a return source on its own.**

1. **Hypotheses:** A crowded longs precede weaker returns; B leverage flushes precede rebounds; C positioning changes
   how version B performs; D positioning predicts volatility.
2. **Why new:** the earlier crypto work was a funding *carry* trade (collecting funding). This uses funding, open
   interest, basis and the long/short ratio as information.
3-5. **Data:** Binance USD-M BTCUSDT funding (8-hourly, 2020-01..), open interest and long/short ratio (5-minute,
   2020-09..), perpetual and spot daily closes. Coverage starts in 2020, so the split is training 2020-09..2022,
   validation 2023-01..2024-06, OOS 2024-07..2026-11 (pre-registered). **Limits:** one exchange (Binance has the
   largest share of BTC perpetual open interest but not all of it); funding capped at +/-0.30%; no liquidation
   history; 2.3 years of training.
6. **Rules (thresholds are training percentiles, frozen):**
   - F6.A version B goes flat for H days after a day with 7-day return and funding both above their q-th percentile
     and open interest up over 7 days (q = 0.8, 0.9; H = 3, 7).
   - F6.B long bitcoin for H days after 3-day return and 3-day open-interest change both below their q-th percentile
     with negative funding (q = 0.1, 0.2; H = 3, 7).
   - V6 next-7-day log realised variance (hourly) on HAR (1, 7, 30 days) plus funding, |funding|, 7-day open-interest
     change, basis, long/short ratio.
7-8. **Trials:** 2 families, 8 configurations; 1 forecast; plus feature-by-feature checks (information).
9-11. **Results:**

| | Train | Val | OOS | Status |
|---|---:|---:|---:|---|
| version B alone (benchmark, same engine) | 1.19 | 1.70 | 0.38 | |
| F6.A crowded-long exit, pick q=0.9 H=7 | 0.69 | 1.70 | 0.27 | Rejected (worse than B in training and OOS) |
| F6.B flush buy, pick q=0.1 H=3 | 0.07 | -0.61 | 0.48 | Rejected (validation < 0; 2 events OOS) |

   Events are rare: crowded days q=0.9: 18 / 0 / 1 (training / validation / OOS); flushes q=0.1: 2 / 1 / 2. No
   reliable post-liquidation effect can be measured on so few cases.
   **C (trend confirmation):** when version B holds bitcoin, the next day's return by funding tercile was +28 / +8 / +15
   bp in training (low / mid / high), +8 / +15 / +14 in validation and +1 / +2 / +35 in OOS (25 days in the top
   tercile). No stable ordering. With open interest falling over 7 days, B's next day averaged more than with it
   rising in all three periods (+24 vs +7, +21 vs +6, +10 vs -3 bp). That is consistent, but it wasn't a pre-registered
   rule and it's small; it is listed as a hypothesis for a later iteration.
   **D (volatility):**

| | R-squared HAR | with positioning | MSE ratio | DM p |
|---|---:|---:|---:|---:|
| training | 0.511 | 0.549 | 0.92 | 0.02 |
| validation | 0.629 | 0.647 | 0.95 | 0.004 |
| OOS | 0.715 | 0.742 | 0.90 | <0.001 |

   One feature at a time (MSE ratio vs HAR, validation / OOS): |funding| 0.96 / 0.98, funding 0.97 / 0.98, long/short
   ratio 0.98 / 0.91, basis 0.99 / 0.96, open-interest change 1.00 / 1.00 (no help).
12. **Costs:** 7.2 bp a side, 1:1, no overnight fee. 13. **Capital.com:** bitcoin from about $5 (0.0001 BTC).
14. **Significance:** F6.A Holm p 1.00, F6.B 1.00. 15-17. Too few events for regime or stability claims.
18. **Portfolio:** none (no trading rule survived). The volatility forecast could size the bitcoin sleeve, but adaptive
    sizing was rejected in iteration 35 (p = 0.46), so it is **not** proposed as a sizing rule.
19-20. **Decision:** trading signals **Rejected**; volatility forecast **Passed as a forecast** (information). Use: risk
    reporting (expected weekly swing), or a pre-registered test of whether it improves the existing stop or margin
    warnings. Weekend vs weekday: |funding| is about the same (1.15 vs 1.21 bp); realised volatility on weekends is
    0.81x weekdays.
