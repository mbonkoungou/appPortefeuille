"""
Couche transport yfinance — aucune logique métier, aucun appel S3.
Deux responsabilités :
  1. fetch_prices      : télécharge des prix de clôture pour un ou plusieurs tickers.
  2. fetch_ticker_data : construit le payload fondamental complet d'un ticker.
"""
from __future__ import annotations

from datetime import timedelta

import numpy as np
import pandas as pd
import yfinance as yf

from .fields import (
    BALANCE_FIELDS,
    CASHFLOW_FIELDS,
    FAST_KEEP,
    INCOME_FIELDS,
    INFO_KEEP,
)


# ---------------------------------------------------------------------------
# Prix
# ---------------------------------------------------------------------------

def fetch_prices(tickers: list[str], start, end) -> pd.DataFrame:
    """
    Télécharge les prix de clôture (auto-adjusted) pour une liste de tickers.

    Retourne un DataFrame dont les colonnes sont les tickers et l'index est
    de type DatetimeIndex. Renvoie un DataFrame vide si yfinance ne répond pas.
    """
    ticker_str = " ".join(tickers)

    data = yf.download(
        tickers=ticker_str,
        start=start,
        end=pd.Timestamp(end) + timedelta(days=1),
        auto_adjust=True,
        progress=False,
        threads=False,
    )

    if data.empty:
        return pd.DataFrame()

    if isinstance(data.columns, pd.MultiIndex):
        return data["Close"].copy()

    col = tickers[0]
    return data.rename(columns={"Close": col})[[col]]


# ---------------------------------------------------------------------------
# Données fondamentales
# ---------------------------------------------------------------------------

def fetch_ticker_data(ticker: str) -> dict:
    """
    Construit le payload fondamental d'un ticker via yfinance.
    Lève une exception si yfinance échoue — la gestion du cache est à la charge
    de l'appelant (ex. financial_datamanager.handle_yf_payload).
    """
    return _build_yf_payload_safe(ticker)


# ---------------------------------------------------------------------------
# Helpers privés
# ---------------------------------------------------------------------------

def _build_yf_payload_safe(ticker: str) -> dict:
    t = yf.Ticker(ticker)

    fast: dict = {}
    try:
        fast_raw = getattr(t, "fast_info", {}) or {}
        for k in FAST_KEEP:
            try:
                fast[k] = fast_raw.get(k)
            except Exception:
                fast[k] = None
    except Exception:
        fast = {}

    info: dict = {}
    try:
        info_raw = t.get_info() or {}
        info = _filter_fields(info_raw, INFO_KEEP)
    except Exception:
        info = {}

    financials           = t.financials
    balance_sheet        = t.balance_sheet
    cashflow             = t.cashflow
    quarterly_financials = t.quarterly_financials
    quarterly_cashflow   = t.quarterly_cashflow

    income_annual   = _extract_yearly(financials,    INCOME_FIELDS)
    balance_annual  = _extract_yearly(balance_sheet, BALANCE_FIELDS)
    cashflow_annual = _extract_yearly(cashflow,      CASHFLOW_FIELDS)
    income_q        = _extract_periodic(quarterly_financials, INCOME_FIELDS)
    cashflow_q      = _extract_periodic(quarterly_cashflow,   CASHFLOW_FIELDS)

    price      = fast.get("lastPrice")
    shares     = fast.get("shares") or info.get("sharesOutstanding")
    market_cap = fast.get("marketCap")
    currency   = fast.get("currency") or info.get("currency")
    exchange   = fast.get("exchange") or info.get("exchange")

    forward_eps  = info.get("forwardEps")
    trailing_eps = info.get("trailingEps")
    trailing_pe  = info.get("trailingPE")
    beta         = info.get("beta")

    payload = {
        "ticker": ticker,
        "profile": {
            "currency": currency,
            "exchange": exchange,
        },
        "market_data": {
            "price": price,
            "shares_outstanding": shares,
        },
        "valuation": {
            "market_cap": market_cap,
            "trailing_eps": trailing_eps,
            "forward_eps": forward_eps,
            "trailing_pe": trailing_pe,
            "beta": beta,
        },
        "financials_summary": {
            "income_statement": income_annual,
            "balance_sheet": balance_annual,
            "cashflow": cashflow_annual,
        },
        "financials_quarterly": {
            "income_statement": income_q,
            "cashflow": cashflow_q,
        },
    }

    payload = _clean_dict(payload)
    payload = _stringify_keys(payload)
    payload = _to_json_safe(payload)
    return payload


def _to_json_safe(obj):
    if obj.__class__.__name__ == "FastInfo":
        return {str(k): _to_json_safe(v) for k, v in dict(obj).items()}
    return obj


def _filter_fields(d: dict, keep: list) -> dict:
    if not d:
        return {}
    return {k: d.get(k) for k in keep if k in d}


def _extract_yearly(df: pd.DataFrame | None, fields: list) -> dict | None:
    if df is None or df.empty:
        return None
    out: dict = {}
    for col in df.columns:
        year = str(col)[:4]
        row  = df[col]
        data = {f: row.get(f) for f in fields if f in row and row.get(f) is not None}
        if data:
            out[year] = data
    return out or None


def _extract_periodic(df: pd.DataFrame | None, fields: list) -> dict | None:
    if df is None or df.empty:
        return None
    out: dict = {}
    for col in df.columns:
        period = str(col)[:10]
        row    = df[col]
        data   = {f: row.get(f) for f in fields if f in row and row.get(f) is not None}
        if data:
            out[period] = data
    return out or None


def _clean_dict(d: dict) -> dict:
    out: dict = {}
    for k, v in d.items():
        if isinstance(v, dict):
            v = _clean_dict(v)
            if not v:
                continue
        if v is None:
            continue
        if isinstance(v, float) and np.isnan(v):
            continue
        if isinstance(v, (list, tuple, set)) and len(v) == 0:
            continue
        if isinstance(v, pd.Series) and v.empty:
            continue
        if isinstance(v, pd.DataFrame) and v.empty:
            continue
        out[k] = v
    return out


def _stringify_keys(obj):
    if isinstance(obj, dict):
        return {str(k): _stringify_keys(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_stringify_keys(v) for v in obj]
    return obj
