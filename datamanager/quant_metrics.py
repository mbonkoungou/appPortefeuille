"""
Métriques quantitatives financières :
  - Calcul des ~15 ratios (valorisation, marges, croissance, levier)
  - Cache S3 avec TTL (15 jours)
  - Orchestration : handle_quant_metrics est le point d'entrée principal
"""
import json

from .aws_s3 import read_json_s3, s3_object_exists, write_string_s3
from .common import TTL_QUANT, is_expired, now_utc
from .yf import fetch_ticker_data


# ---------------------------------------------------------------------------
# Cache yfinance payload
# ---------------------------------------------------------------------------

def handle_yf_payload(ticker: str) -> dict:
    """Charge (ou rafraîchit) le payload yfinance brut avec cache S3 (TTL 5j)."""
    from .common import TTL
    key    = f"micro_payloads/{ticker}.json"
    cached = None

    if s3_object_exists(key):
        cached     = json.loads(read_json_s3(key))
        fetched_at = cached.get("fetched_at")
        if fetched_at and not is_expired(fetched_at, TTL):
            return cached["payload"]

    try:
        payload = fetch_ticker_data(ticker)
    except Exception as e:
        if cached:
            return cached["payload"]
        raise e

    write_string_s3(key, json.dumps({"fetched_at": now_utc().isoformat(), "payload": payload}))
    return payload


# ---------------------------------------------------------------------------
# Calcul des métriques
# ---------------------------------------------------------------------------

def handle_quant_metrics(ticker: str, payload: dict | None = None) -> dict:
    """Point d'entrée principal — retourne les métriques avec cache S3 (TTL 15j)."""
    key = f"quant_metrics/{ticker}.json"

    if s3_object_exists(key):
        cached = json.loads(read_json_s3(key))
        if not is_expired(cached.get("fetched_at"), ttl=TTL_QUANT):
            return cached["metrics"]

    if payload is None:
        payload = handle_yf_payload(ticker)

    metrics = compute_quant_metrics_from_payload(payload)
    write_string_s3(
        key,
        json.dumps({"fetched_at": now_utc().isoformat(), "metrics": metrics}),
    )
    return metrics


def compute_quant_metrics_from_payload(payload: dict) -> dict:
    fast      = payload.get("fast_info", {})
    info      = payload.get("info", {})
    fin       = payload.get("financials_summary", {})
    income    = fin.get("income_statement", {})
    balance   = fin.get("balance_sheet", {})
    cashflow  = fin.get("cashflow", {})
    q_fin     = payload.get("financials_quarterly", {})
    income_q  = q_fin.get("income_statement", {})
    cashflow_q = q_fin.get("cashflow", {})
    market    = payload.get("market_data", {})
    valuation = payload.get("valuation", {})

    price      = market.get("price")
    shares     = market.get("shares_outstanding")
    market_cap = valuation.get("market_cap")

    # Annual → TTM override
    revenue          = _latest_year(income,   "Total Revenue")
    ebitda           = _latest_year(income,   "EBITDA")
    net_income       = _latest_year(income,   "Net Income")
    gross_profit     = _latest_year(income,   "Gross Profit")
    operating_income = _latest_year(income,   "Operating Income")
    equity           = _latest_year(balance,  "Stockholders Equity")
    total_assets     = _latest_year(balance,  "Total Assets")
    total_debt       = _latest_year(balance,  "Total Debt")
    cash             = _latest_year(balance,  "Cash And Cash Equivalents")
    net_debt         = _latest_year(balance,  "Net Debt")
    fcf              = _latest_year(cashflow, "Free Cash Flow")

    revenue    = _ttm_from_quarterly(income_q,  "Total Revenue")   or revenue
    ebitda     = _ttm_from_quarterly(income_q,  "EBITDA")          or ebitda
    net_income = _ttm_from_quarterly(income_q,  "Net Income")      or net_income
    fcf        = _ttm_from_quarterly(cashflow_q, "Free Cash Flow") or fcf

    # EV
    ev = None
    if market_cap:
        if net_debt is not None:
            ev = market_cap + net_debt
        elif total_debt is not None and cash is not None:
            ev = market_cap + total_debt - cash

    # EPS / PE
    eps_ttm    = net_income / shares if (net_income and shares) else None
    pe         = (price / eps_ttm) if (price and eps_ttm) else None
    pe         = _fallback(pe, fast, info, "trailingPE")

    forward_eps = valuation.get("forward_eps")
    forward_pe  = (price / forward_eps) if (price and forward_eps) else None
    forward_pe  = _fallback(forward_pe, fast, info, "forwardPE")

    # Multiples
    ev_ebitda = _fallback(ev / ebitda if (ev and ebitda) else None, fast, info, "enterpriseToEbitda")
    ev_sales  = _fallback(ev / revenue if (ev and revenue) else None, fast, info, "enterpriseToRevenue")
    ps        = _fallback(market_cap / revenue if (market_cap and revenue) else None, fast, info, "priceToSalesTrailing12Months")
    pb        = _fallback(market_cap / equity  if (market_cap and equity)  else None, fast, info, "priceToBook")
    fcf_yield = fcf / market_cap if (fcf and market_cap) else None

    # Marges
    gross_margin     = _fallback(gross_profit     / revenue if (gross_profit and revenue)     else None, fast, info, "grossMargins")
    operating_margin = _fallback(operating_income / revenue if (operating_income and revenue) else None, fast, info, "operatingMargins")
    net_margin       = _fallback(net_income       / revenue if (net_income and revenue)       else None, fast, info, "profitMargins")
    roe  = _fallback(net_income / equity       if (net_income and equity)       else None, fast, info, "returnOnEquity")
    roa  = _fallback(net_income / total_assets if (net_income and total_assets) else None, fast, info, "returnOnAssets")

    # Levier
    net_debt_ebitda = net_debt / ebitda   if (net_debt and ebitda) else None
    debt_to_equity  = total_debt / equity if (total_debt and equity) else None

    # ROIC
    nopat           = operating_income * 0.75 if operating_income else None
    invested_cap    = (total_debt + equity - cash) if (total_debt and equity and cash) else None
    roic            = _fallback(nopat / invested_cap if (nopat and invested_cap) else None, fast, info, "returnOnCapital")

    # Croissance
    revenue_yoy    = _fallback(_yoy_growth(income, "Total Revenue"), fast, info, "revenueGrowth")
    ebitda_yoy     = _yoy_growth(income, "EBITDA")
    net_income_yoy = _fallback(_yoy_growth(income, "Net Income"), fast, info, "earningsGrowth")
    peg            = pe / (net_income_yoy * 100) if (pe and net_income_yoy) else None

    return _clean_dict({
        "valuation":    {"pe": pe, "forward_pe": forward_pe, "ps": ps, "pb": pb, "ev": ev,
                         "ev_ebitda": ev_ebitda, "ev_sales": ev_sales, "peg": peg, "fcf_yield": fcf_yield},
        "growth":       {"revenue_yoy": revenue_yoy, "ebitda_yoy": ebitda_yoy, "net_income_yoy": net_income_yoy},
        "profitability": {"gross_margin": gross_margin, "operating_margin": operating_margin,
                          "net_margin": net_margin, "roe": roe, "roa": roa, "roic": roic},
        "leverage":     {"net_debt_ebitda": net_debt_ebitda, "debt_to_equity": debt_to_equity},
        "ttm":          {"revenue": revenue, "ebitda": ebitda, "net_income": net_income, "fcf": fcf, "eps": eps_ttm},
    })


# ---------------------------------------------------------------------------
# Helpers financiers
# ---------------------------------------------------------------------------

def _latest_year(d: dict, field: str):
    if not d:
        return None
    years = sorted(d.keys(), key=int)
    return d[years[-1]].get(field)


def _ttm_from_quarterly(d: dict, field: str):
    if not d or len(d) < 4:
        return None
    qs   = sorted(d.keys())[-4:]
    vals = [d[q].get(field) for q in qs]
    return sum(vals) if all(v is not None for v in vals) else None


def _yoy_growth(d: dict, field: str):
    if not d or len(d) < 2:
        return None
    years = sorted(d.keys(), key=int)
    last, prev = d[years[-1]].get(field), d[years[-2]].get(field)
    return (last / prev - 1) if (last is not None and prev) else None


def _fallback(value, fast: dict, info: dict, *keys):
    if value is not None:
        return value
    for k in keys:
        v = fast.get(k) if fast else None
        if v is not None:
            return v
        v = info.get(k) if info else None
        if v is not None:
            return v
    return None


def _clean_dict(d: dict) -> dict:
    import numpy as np
    import pandas as pd
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            v = _clean_dict(v)
            if not v:
                continue
        if v is None:
            continue
        if isinstance(v, float) and np.isnan(v):
            continue
        if isinstance(v, (list, tuple, set)) and not v:
            continue
        if isinstance(v, (pd.Series, pd.DataFrame)) and v.empty:
            continue
        out[k] = v
    return out
