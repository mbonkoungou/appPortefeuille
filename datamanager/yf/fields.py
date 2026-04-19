"""
Listes de champs yfinance utilisés pour l'extraction des états financiers.
Source unique — tout changement de nomenclature yfinance se fait ici.
"""

INCOME_FIELDS = [
    "Total Revenue",
    "Gross Profit",
    "Operating Income",
    "EBITDA",
    "Net Income",
]

BALANCE_FIELDS = [
    "Total Assets",
    "Total Liabilities Net Minority Interest",
    "Stockholders Equity",
    "Net Debt",
    "Total Debt",
    "Cash And Cash Equivalents",
    "Total Current Assets",
    "Total Current Liabilities",
]

CASHFLOW_FIELDS = [
    "Operating Cash Flow",
    "Capital Expenditure",
    "Free Cash Flow",
]

# Champs retenus depuis yf.Ticker.get_info()
INFO_KEEP = [
    "enterpriseValue",
    "forwardPE",
    "trailingPE",
    "beta",
    "floatShares",
    "forwardEps",
    "trailingEps",
]

# Champs retenus depuis yf.Ticker.fast_info
FAST_KEEP = [
    "lastPrice",
    "marketCap",
    "shares",
    "currency",
    "exchange",
]
