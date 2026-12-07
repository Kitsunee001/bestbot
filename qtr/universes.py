"""Instrument universes. Chosen ex-ante as the oldest, most liquid flagship ETF per
asset class (not by past performance). Robustness universes are tested separately."""

# Main research universe: 12 asset-class ETFs (equities, rates, credit, real estate,
# commodities, gold, US dollar). Assets enter point-in-time once they have history.
MAIN = {
    "SPY": "US large-cap equities",
    "IWM": "US small-cap equities",
    "EFA": "Developed ex-US equities",
    "EEM": "Emerging-market equities",
    "IYR": "US real estate (REITs)",
    "TLT": "US Treasuries 20y+",
    "IEF": "US Treasuries 7-10y",
    "LQD": "US investment-grade corporates",
    "TIP": "US inflation-linked Treasuries",
    "GLD": "Gold",
    "DBC": "Diversified commodities",
    "UUP": "US dollar index (long USD)",
}

SECTORS = ["XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY"]

COUNTRIES = ["EWA", "EWC", "EWD", "EWG", "EWH", "EWI", "EWJ", "EWL", "EWN",
             "EWP", "EWQ", "EWS", "EWU", "EWW", "EWZ", "EWT", "EWY"]

CRYPTO = ["BTC-USD", "ETH-USD"]
