"""
Package datamanager.yf — transport yfinance.
Re-exporte l'API publique pour que `from datamanager.yf import fetch_prices` fonctionne.
"""
from .loader import fetch_prices, fetch_ticker_data
from .fields import (
    INCOME_FIELDS,
    BALANCE_FIELDS,
    CASHFLOW_FIELDS,
    INFO_KEEP,
    FAST_KEEP,
)

__all__ = [
    "fetch_prices",
    "fetch_ticker_data",
    "INCOME_FIELDS",
    "BALANCE_FIELDS",
    "CASHFLOW_FIELDS",
    "INFO_KEEP",
    "FAST_KEEP",
]
