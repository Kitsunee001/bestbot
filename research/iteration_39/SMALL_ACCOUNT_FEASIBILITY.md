# Small-account feasibility

*From `scripts/90_summary.py`. Minimum sizes come from the project's own files (SMALL_ACCOUNT.md and the 2026-12-18
notes): US Tech 100 0.001 contract, US 500 0.01 contract, bitcoin 0.0001 BTC. Prices are the last Yahoo closes
(^NDX 27,645.62, ^GSPC 7,286.35, BTC-USD 45,264.05 on 2026-12-18). Account settings are read, never changed: live
sizing uses `account_usd` = $20 (`config/bot.json`). No passing strategy exists, so this is for the three "promising"
families only, each assumed to get the whole account at 1:1 (the most generous case; at a 10% weight the minimum
account is ten times larger).*

| Candidate | Instrument | Minimum trade | Smallest account at 1:1 | $20 | $50 | $100 | $250 | $500 | $1,000 |
|---|---|---:|---:|---|---|---|---|---|---|
| F5.2-QQQ | US Tech 100 | $27.65 | $28 | no | yes | yes | yes | yes | yes |
| F5.2-SPY | US 500 | $72.86 | $73 | no | no | yes | yes | yes | yes |
| F8.4 | bitcoin | $4.53 | $5 | yes | yes | yes | yes | yes | yes |
| same at a 10% weight | US Tech 100 / US 500 / bitcoin | | $277 / $729 / $45 | | | | | | |

Other items per candidate:
- **Maximum loss:** no stop in any of them. F5.2 holds the index for weeks: worst OOS drawdown -20% (QQQ), -8% (SPY);
  worst single holding -4.3% / -0.5% in OOS, -14% / -12% for the neighbouring 21-day variant. F8.4 worst trade
  -8.6%.
- **Spread as a share of the expected profit:** F5.2-QQQ made about +13.7% a year from 13 holdings in four years, about +4% a
  holding, against 4 bp of round-trip spread (about 1% of it). Financing at (T-bill + 2.5%) a year on 37% of days costs
  about 2.5% a year, about a fifth of the gross. F8.4: about +0.5% a trade against 14.4 bp round trip (about 30%).
- **Overnight financing:** F5.2 pays it every night held (charged in the backtest even though the project's notes say
  Capital.com charges none at 1:1). F8.4 longs at 1:1 pay none; its shorts pay 0.06164% a night.
- **Can it be opened:** yes at the account sizes above; Capital.com offers all three instruments to retail accounts.
