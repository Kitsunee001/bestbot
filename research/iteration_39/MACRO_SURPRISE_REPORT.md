# Module 4: macroeconomic surprise trading

**Status: Blocked by unavailable data. Nothing was backtested, and no proxy was substituted.**

## Why it can't be done honestly from here
A surprise is actual minus the consensus that was known *before* the release. That needs, for each CPI, payrolls,
PCE, ISM and retail-sales release: the release timestamp, the point-in-time consensus, the first-published actual
and previous values, and intraday prices around 08:30 / 10:00 / 14:00 New York.

| Need | Where it exists | Reachable here? |
|---|---|---|
| Point-in-time consensus | Bloomberg, Refinitiv/LSEG, Trading Economics (paid); some calendar sites (terms forbid scraping) | No |
| First-release actuals and release dates | ALFRED (St Louis Fed), BLS, BEA | No: fred.stlouisfed.org, api.stlouisfed.org, bls.gov refused by the network |
| Fed decision dates and times | federalreserve.gov | No (refused); BestBot's `events.py` holds only 2027 dates |
| Intraday index prices around releases | The PC's licensed US Tech 100 minute data | Not in the cloud |

## What was considered and turned down
- **Reaction-only tests on daily bars** (does the release day's move continue the next day?) need the release dates,
  which aren't reachable either. Guessing them from rules such as "payrolls on the first Friday" is wrong often enough
  (holidays, shutdowns, the 2025 delays) to be a silent proxy, so it wasn't done.
- **Using revised values from any source:** excluded by the brief.

## What would unlock it, cheapest first
1. Allow fred.stlouisfed.org / api.stlouisfed.org in the cloud environment: ALFRED vintages give first-release values
   and release dates. That allows reaction-based tests (hypotheses A, B, D) without consensus, on the PC's minute data.
2. A paid point-in-time calendar with consensus (Trading Economics API or similar), for the real surprise tests
   (C, E, F).
3. Run on the PC, where the minute data is, with 5 / 15 / 30 / 60-minute and end-of-session horizons and spreads
   widened for the first minutes after a release (Capital.com spreads widen at 08:30; the order log would show by how
   much).

Hypotheses and pass rules stay as in `RESEARCH_PLAN.md`, so a later iteration can run them without changing them.
