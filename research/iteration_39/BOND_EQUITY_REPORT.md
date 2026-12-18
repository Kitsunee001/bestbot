# Module 5: bond-to-equity relationships

**Verdict: no incremental information found. Bond momentum (F5.1) fails validation. The yield-curve rule (F5.2,
"hold the index after the curve flattened") reaches "promising" by the mechanical rules but fails the multiple-
testing correction, and a plain 10% buy-and-hold slice improves the portfolio as much. The regressions find no bond or
yield variable that predicts the next month's index return beyond the index's own momentum.**

1. **Hypothesis:** bond returns or yield changes over 1 day to 12 months carry information about later index returns.
2. **Why new:** iteration 35 used falling bond prices to *skip* US Tech 100 intraday trades. This tests bond and curve
   signals as their own weekly timing rule for holding the index, and checks them against the index's own momentum.
3-5. **Data:** QQQ, SPY; SHY (1-3y), IEF (7-10y), TLT (20y+), from 2002-07-30; yields ^IRX (13-week), ^FVX, ^TNX,
   ^TYX; ZN=F. **Limit:** no 2-year yield (Treasury site refused); SHY and ZT=F stand in for the short end, stated as
   such.
6. **Rules:** decided at each week's last close, held the next week, long or flat, with financing on every night held.
   - F5.1 hold when the bond ETF's h-day return > 0, bond in SHY/IEF/TLT, h = 21, 63, 126, 252 (12 configurations).
   - F5.2 hold after the 10y - 13-week spread steepened or flattened over h = 21, 63, 126 (6 configurations).
   - Extra rule written in advance: the pick must beat buy-and-hold and the index's own h-day momentum rule in OOS.
7-8. **Trials:** 4 families, 36 configurations; 96 regressions (information).
9-11. **Results:**

| Family | Pick | Train | Val | OOS | OOS / yr | OOS max DD | In market | Holm p | Status |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| F5.1-QQQ bond momentum | SHY h=21 | 0.64 | -0.12 | 0.72 | +12.7% | -26% | NA | 1.00 | Rejected (validation) |
| F5.1-SPY | SHY h=21 | 0.53 | -0.00 | 0.68 | +9.0% | -22% | NA | 1.00 | Rejected (validation) |
| F5.2-QQQ curve | flattening h=63 | 0.62 | 0.06 | 0.91 | +13.7% | -20% | 37% | 0.51 | Promising, needs further testing |
| F5.2-SPY curve | flattening h=126 | 0.54 | 0.20 | 0.89 | +6.9% | -8% | 34% | 0.62 | Promising, needs further testing |
| buy-and-hold QQQ (same costs) | | 0.61 | -0.30 | 0.90 | +18.5% | -24% | 100% | | benchmark |
| buy-and-hold SPY | | 0.40 | 0.05 | 0.74 | +10.9% | -20% | 100% | | benchmark |

   F5.1's other configurations look much better OOS (IEF h=126: 1.25) than its training pick; that is exactly the
   pattern the protocol exists to ignore. All 48 configurations are in `results/tables/m5_bond_equity.md`.
   **Regressions:** of 48 bond and yield variables per index, none has |t| > 2 on training for QQQ except IEF's
   21-day return (t 2.00); for SPY only SHY's 12-month return (t -2.08, and it makes the OOS forecast 17% worse). 16 of
   48 (QQQ) and 17 of 48 (SPY) improve the OOS forecast over own momentum: about what chance gives.
12. **Costs:** 2 bp a side; financing (T-bill + 2.5%)/360 a night when held. At 2x costs F5.2 stays positive OOS.
13. **Capital.com:** US Tech 100 from about $28, US 500 from $73 at 1:1 (`SMALL_ACCOUNT_FEASIBILITY.md`).
14. **Significance:** F5.2 OOS p 0.019 (QQQ) and 0.024 (SPY) before correction; 0.51 and 0.62 after Holm over 28
    families. DSR 0.93 / 0.88 (probability of a true Sharpe above the best expected by luck among its 6 trials).
15-16. **Regimes:** F5.2 was out of the market for most of 2022 (validation 0.06 vs buy-and-hold -0.30), which is
    where its edge comes from; it caught 74% of QQQ's 2023-26 return while invested 37% of the time.
17. **Stability:** "flattening" is positive in all three periods at every horizon for both indices; "steepening" is
    weak everywhere. That is the only consistent thing in the module.
18. **Portfolio:** 90% bitcoin trend + 10% F5.2-QQQ: OOS Sharpe 0.98 -> 1.05 (paired bootstrap p 0.04). But 10% plain
    buy-and-hold QQQ gives 1.06: the gain is equity exposure, not timing.
19-20. **Decision:** **Promising by the rules, but no edge over simply holding the index in the portfolio test**.
    Not worth adding. Worth re-testing only with a real 2-year yield and pre-2002 data (curve rules on ^TNX/^IRX
    can go back to the 1990s with SPY), as a fresh pre-registered test of "flattening" only.
