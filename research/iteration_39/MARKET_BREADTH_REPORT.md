# Module 7: market breadth and internal strength

**Verdict: Rejected (4 families, 16 configurations). Constituent breadth is blocked by data. ETF breadth gave no
reliable timing, and breakouts with *weak* equal-weight breadth did better than with strong breadth in 2023-26, the
opposite of hypothesis B.**

1. **Hypotheses:** A/B breakouts fail without breadth and continue with it; C equal-weight vs cap-weight divergence
   predicts the index; D semiconductor strength predicts US Tech 100.
2. **Why new:** no breadth measure had been tested; Donchian breakouts were tested as a plain strategy (iteration 11),
   never conditioned on breadth.
3-5. **Data:** RSP (S&P 500 equal weight, 2003), QQQE (Nasdaq-100 equal weight, 2012), SMH (semiconductors, 2000),
   SPY, QQQ. **Blocked:** advance/decline, % above VWAP, new highs/lows and up/down volume need point-in-time
   constituent lists with delisted stocks, which aren't freely available; today's constituents were **not** used as a
   substitute. ETFs are traded funds, so they carry no survivorship bias of their own. QQQE's short history leaves
   training at 2012-2020.
6. **Rules** (weekly, long or flat, financing charged): F7.1 hold when the equal-weight ETF's h-day return minus the
   index's is > 0 ("strong") or < 0 ("weak"), h = 21, 63; F7.2 the same with SMH minus QQQ; F7.3 after QQQ closes at
   a 63-day high, hold 5 or 10 days only when QQQE - QQQ over 21 or 63 days is > 0. Extra rule written in advance: the
   pick must beat buy-and-hold in OOS.
9-11. **Results:**

| Family | Pick | Train | Val | OOS | Buy-and-hold OOS | Status |
|---|---|---:|---:|---:|---:|---|
| F7.1-SPY (RSP - SPY) | strong h=63 | 0.51 | -0.02 | 0.39 | 0.74 | Rejected |
| F7.1-QQQ (QQQE - QQQ) | strong h=63 | 0.81 | 0.06 | 0.51 | 0.90 | Rejected (below buy-and-hold) |
| F7.2 semis (SMH - QQQ) | strong h=63 | 0.36 | -0.24 | 0.98 | 0.90 | Rejected (validation) |
| F7.3 breakout + strong breadth | 63d, hold 10 | 0.80 | -0.22 | 0.18 | | Rejected |
| same breakouts, weak breadth (reported, not a trial) | 63d, hold 10 | 0.42 | -0.18 | 0.92 | | |

   All configurations: `results/tables/m7_breadth.md`.
12-14. **Costs** 2 bp a side plus financing; best Holm p 0.34 (F7.2, which failed validation anyway).
15-17. Signs flip between periods for every family except "weak breadth" variants, which were the opposite of the
    hypothesis; no stable neighbourhood.
18. **Portfolio:** not evaluated. **Q4:** breadth gave no better filtering than the stress filters rejected in
    iteration 35.
19-20. **Decision:** Rejected. A real breadth study needs a constituent database (for example a paid survivorship-
    free stock dataset); don't repeat ETF-ratio timing.
