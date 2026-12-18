"""Pre-registered cost model (RESEARCH_PLAN.md section 3). All values are fractions of notional."""
from __future__ import annotations

import pandas as pd

INDEX_SIDE = 2.0e-4          # US Tech 100 / US 500, each side
INDEX_FEE_SPREAD = 0.025     # overnight financing = benchmark + 2.5% a year (assumption), /360 per calendar night
BTC_SIDE = 7.2e-4            # Capital.com bitcoin spread, each side
BTC_SHORT_NIGHT = 0.0006164  # Capital.com published crypto overnight rate, charged on shorts


def index_night_fee(rf_annual: pd.Series, nights: pd.Series, side: pd.Series) -> pd.Series:
    """Financing for a position held over `nights` calendar nights. side: +1 long, -1 short, 0 flat."""
    long_fee = (rf_annual + INDEX_FEE_SPREAD) / 360.0
    short_fee = (INDEX_FEE_SPREAD - rf_annual).clip(lower=0.0) / 360.0
    return (side > 0) * long_fee * nights + (side < 0) * short_fee * nights
