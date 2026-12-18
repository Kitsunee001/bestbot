# Module 3: European session effects

**Verdict: Rejected (8 trading families, 30 configurations). One small, consistent pattern: the DAX's opening gap
is slightly negatively correlated with the US session that follows (-0.03 to -0.07 in every period), but trading
it doesn't clear costs (best OOS Sharpe 0.18). The DAX open adds a little to forecasting how much the US session
moves in 2023-26, but not in 2021-22, so that fails too.**

1. **Hypothesis:** what Europe (and Asia) does before New York opens predicts the US session.
2. **Why new:** iteration 35 tested bitcoin's overnight move as a filter; no European or Asian signal had been tested.
3-5. **Data:** DAX (^GDAXI) daily open/close (Frankfurt 09:00 / 17:30, Europe/Berlin), Nikkei 225 (Tokyo), QQQ and
   SPY. Dates are matched by calendar date: the Frankfurt open is 02:00-04:00 New York and Tokyo's close 01:00-02:00
   in every DST combination, always before 09:30 New York, so no constant UTC offset is assumed. Days with either
   market shut, or a stale DAX open, are skipped. **Limits:** no intraday European or CFD bars, so European-session
   momentum, breakouts and failed breakouts inside the session **need the PC's CFD minute data**.
6. **Rules:** z_e = DAX open / previous DAX close - 1, over the sd of the 20 previous DAX returns. US trades are QQQ or
   SPY open-to-close.
   - F3.1 trade with the DAX gap when |z_e| > k; F3.2 against it; k = 0.5, 1, 1.5.
   - F3.3 when the DAX and US gaps disagree (both |z| > 0.5): follow Europe or follow the US gap.
   - F3.4 Nikkei same-date return z beyond 0.5 or 1: momentum or reversal.
   - V3 volatility: |DAX gap| and the DAX's previous-day range added to QQQ's 20-day sd and |US gap| to forecast
     |open-to-close|.
7-8. **Trials:** 8 trading families (30 configurations) plus 2 forecasts.
9-11. **Results** (all configurations in `results/tables/m3_european_session.md`):

| Family | Pick | Train | Val | OOS | OOS trades | Status |
|---|---|---:|---:|---:|---:|---|
| F3.1-QQQ with Europe | k=1.5 | -0.56 | -0.23 | -0.38 | 33 | Rejected |
| F3.2-QQQ against Europe | k=1.5 | 0.49 | 0.12 | 0.18 | 33 | Rejected (OOS < 0.30) |
| F3.3-QQQ divergence | follow US gap | 0.27 | 0.74 | -0.11 | 19 | Rejected |
| F3.4-QQQ Nikkei | reversal k=1 | -0.09 | -1.16 | -0.01 | 303 | Rejected |
| F3.1-SPY | k=1.5 | -0.32 | -0.09 | -0.41 | 33 | Rejected |
| F3.2-SPY | k=1.5 | 0.23 | -0.07 | 0.17 | 33 | Rejected |
| F3.3-SPY | follow US gap | 0.18 | 1.15 | -0.15 | 23 | Rejected |
| F3.4-SPY | reversal k=1 | -0.18 | -1.61 | -0.01 | 303 | Rejected |

   Volatility forecast (R-squared base -> with the DAX; Diebold-Mariano p): QQQ validation 0.128 -> 0.102 (worse),
   OOS 0.074 -> 0.100 (p 0.007); SPY validation 0.147 -> 0.125 (worse), OOS 0.101 -> 0.141 (p 0.011). **Fails**: it
   must be better in both periods.
12. **Costs:** 2 bp a side, no financing. 13. **Capital.com:** as module 2. 14. **Significance:** best Holm p = 1.00.
15-17. The against-Europe family (F3.2) is the only one positive in all three periods for QQQ (0.49 / 0.12 / 0.18) and
    its neighbours agree in sign, but the size is about a third of what costs allow.
18. **Portfolio:** not evaluated. **Q3 (information for the US Tech 100 strategy):** can't be answered without the
    PC's minute data; the negative correlation suggests that a large DAX gap in the trade's direction is, if anything,
    a mild warning, which is the opposite of how the live gap filter reads the US gap.
19-20. **Decision:** Rejected. Worth one more look only with intraday CFD data (European-hours momentum), not again on
    daily bars.
