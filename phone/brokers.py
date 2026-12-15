"""Phone build only, packed as bot/brokers.py: the two constants bot/capital_com.py takes from bot/brokers.py, whose
pandas import is too big for the phone. tests/test_phone.py checks that they match the real ones."""
LIVE_ENV_VAR = "QTR_ENABLE_LIVE_TRADING"
LIVE_ENV_VALUE = "I_ACCEPT_REAL_MONEY_RISK"
