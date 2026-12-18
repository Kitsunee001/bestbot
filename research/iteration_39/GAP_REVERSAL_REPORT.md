# Module 2: overnight gap reversal

**Verdict: Rejected (5 families, 20 configurations). Large gaps don't reverse in a way that survives costs. What the
data does show is that the US session tends to rise after large gaps in either direction, which is not a reversal of
up-gaps and is too weak to trade.**

1. **Hypothesis:** an unusually large overnight move partly reverses after the 09:30 open.
2. **Why new:** previous work tested gap *continuation* and used the gap as a filter on US Tech 100 momentum; this
   trades against the gap.
3-5. **Data:** QQQ (US Tech 100 underlying) and SPY (US 500), Yahoo daily, 1999-03 .. 2026-12, dividend-adjusted
   opens. Limits: ETF, not CFD; no intraday bars, so experiments C, D and G (enter after the first 5/15/30 minutes
   fail or reverse) **need the PC's minute data**.
6. **Rules:** z = gap / sd of the previous 20 daily returns. F2.1 short at the open when z > k; F2.2 long when
   z < -k; F2.3 fade either side only when the previous VIX close > 20. Exit at the 16:00 close. k = 0.5, 1, 1.5, 2.
7-8. **Trials:** 5 families, 20 configurations.
9-11. **Results (pick by training Sharpe; all configurations in `results/tables/m2_gap_reversal.md`):**

| Family | Pick | Train | Val | OOS | OOS trades | Status |
|---|---|---:|---:|---:|---:|---|
| F2.1-QQQ fade up-gaps | k=2.0 | -0.15 | 0.03 | 0.31 | 7 | Rejected (training < 0) |
| F2.2-QQQ fade down-gaps | k=0.5 | 0.15 | -0.31 | -0.12 | 153 | Rejected |
| F2.3-QQQ fade in stress | k=2.0 | 0.12 | -0.07 | 0.32 | 6 | Rejected |
| F2.1-SPY | k=2.0 | 0.20 | 0.06 | -0.35 | 5 | Rejected |
| F2.2-SPY | k=1.0 | 0.26 | 0.02 | 0.05 | 63 | Rejected |

   **What the gap buckets show** (QQQ, all years, mean open-to-close): after z < -1.5 about +18 to +21 bp (t < 1);
   after z > 1 about +8 to +13 bp (t up to 1.5). Correlation of z with the session's move is -0.01 to -0.05 in every
   period. Up-gaps do not reverse; down-gaps bounce a little, not reliably.
12. **Costs:** 2 bp a side, no financing (flat by the close). At 2x costs every pick is negative or near zero out of
    sample.
13. **Capital.com:** US Tech 100 trades from about $28 at 1:1, US 500 from $73. Moot: nothing passed.
14. **Significance:** best Holm-adjusted p = 1.00.
15-16. **Drawdowns, regimes:** stress-only fades (VIX > 20) traded 6 times in the OOS years; too few to say anything.
17. **Stability:** the down-gap picks sit next to configurations with the opposite validation sign.
18. **Portfolio:** not evaluated (nothing reached "promising").
19-20. **Decision:** Rejected. Independence from the live gap filter: every |z| > 1 gap is also beyond the live 0.12%
    threshold, so a reversal rule would fire on exactly the days the live filter lets momentum trades through; with the
    minute data on the PC, the one remaining question is whether "the first 30 minutes failed to continue" (C/D/G)
    changes this. Don't repeat the daily version.
