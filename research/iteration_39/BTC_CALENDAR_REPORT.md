# Module 8: bitcoin weekend and calendar effects

**Verdict: no tradable calendar effect passes. One family ("follow the weekend's move on Monday") is positive in
every period and reaches "promising", but its out-of-sample edge is small (Sharpe 0.37, +3.5% a year on the money
used, 28 trades in four years) and nowhere near significant after correction (Holm p 1.00). The robust fact is about
risk, not return: bitcoin's weekends are about 25-40% calmer than weekdays in every period.**

1. **Hypotheses:** returns or volatility differ by weekday, weekend, hour or session; weekends continue or reverse
   big Fridays; Monday follows or fades the weekend.
2. **Why new:** only turn-of-the-month had been tested on bitcoin (iteration 36, rejected; not repeated here).
3-5. **Data:** Binance BTCUSDT hourly, 2017-08 .. 2026-11 (170 missing hours earn zero). UTC throughout. Capital.com
   quotes bitcoin through the weekend; its weekend spread was never recorded, so the same 7.2 bp a side is assumed
   (**limit**: if weekend spreads are wider, every weekend rule is overstated). Binance volume is used as the
   liquidity proxy.
6. **Rules:** F8.1 long only over the weekend (Fri 16:00 or Sat 00:00 to Mon 00:00 or Mon 14:00); F8.2 version B but
   flat in those windows; F8.3 after Friday's return beyond 1 or 1.5 sd, trade the weekend with or against it; F8.4
   follow or fade the weekend's move on Monday (beyond 0 or 1 sd); F8.5 hold only in one session a day. Shorts pay
   0.06164% a night.
7-8. **Trials:** 5 families, 20 configurations, plus the descriptive tables.
9-11. **Results:**

| Family | Pick | Train | Val | OOS | OOS / yr | OOS trades | Holm p | Status |
|---|---|---:|---:|---:|---:|---:|---:|---|
| F8.1 weekend long | Fri 16 - Mon 14 | 0.89 | -0.31 | 0.73 | +15.5% | 205 | 1.00 | Rejected (validation) |
| F8.2 version B without weekends | Sat 00 - Mon 00 | 1.52 | 0.27 | 0.67 | +11.8% | 303 | 1.00 | Rejected: worse than B (1.73 / 0.34 / 0.99) |
| F8.3 after a big Friday | reverse, 1.5 sd | -0.02 | 0.20 | -0.43 | -3.5% | 34 | 1.00 | Rejected |
| F8.4 Monday follows the weekend | follow, 1 sd | 0.57 | 0.86 | 0.37 | +3.5% | 28 | 1.00 | **Promising, needs further testing** |
| F8.5 one session a day | US 13-21 UTC | 0.02 | -1.29 | -1.56 | -43.5% | 1,430 | 1.00 | Rejected (costs) |
| buy and hold (same engine) | | 1.11 | -0.02 | 0.94 | | | | benchmark |

   F8.4's grid: "follow" is positive in every period at both thresholds (0 sd: 0.11 / 0.33 / 0.53); "fade" is negative
   everywhere (-0.70 / -0.77 / -1.42 at 0 sd). The direction is consistent; the size is small and it's in the market
   4% of days.
   **Descriptive (mean daily return by weekday, bp, HAC t):** no weekday is significant in all periods. Monday was
   +64 (t 1.85) in training, +3 in validation, +39 (t 1.96) in OOS; Thursday was negative in all three (-25, -10,
   -35). With 7 weekdays x 3 periods, one or two t-stats near 2 are expected by chance. **Weekend minus weekday mean:**
   -9.7, +0.6, +0.2 bp: no weekend return effect. **Weekend volatility / weekday volatility:** 0.74, 0.61, 0.61.
   Binance volume on Saturday and Sunday is the lowest of the week.
12. **Costs:** daily session trading (F8.5) pays 14.4 bp a day and loses 40%+ a year: costs alone rule out intraday
    bitcoin timing at Capital.com's spread.
13. **Capital.com:** bitcoin from about $5 (0.0001 BTC at about $45,000). F8.4 shorts pay the overnight fee.
14. **Significance:** F8.4 OOS p 0.23 before correction. 15-16. F8.4 makes most of its money in validation (2021-22).
17. **Stability:** the follow/fade split is stable; the threshold is not (k=0 better OOS, k=1 better in training).
18. **Portfolio:** 90% version B + 10% F8.4: OOS Sharpe 0.98 -> 1.00 (p 0.34), return 19.9% -> 18.4% a year. Not an
    improvement worth the complexity.
19-20. **Decision:** F8.4 **Promising, needs further testing**, only as a forward paper observation if ever; it isn't
    a candidate to add. Never repeat: session-by-session bitcoin timing (F8.5) and skipping weekends in version B
    (F8.2).
