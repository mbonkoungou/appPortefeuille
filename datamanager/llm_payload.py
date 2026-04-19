"""
Construction du payload enrichi pour Claude :
  - Élagage du payload yfinance brut (garder uniquement le signal utile)
  - Ajout des métriques quantitatives calculées
  - Point d'entrée : build_enriched_payload_for_llm(ticker)
"""
from .quant_metrics import handle_quant_metrics, handle_yf_payload


def build_enriched_payload_for_llm(ticker: str) -> dict:
    """Orchestre fetch yf + métriques quant + élagage → dict prêt pour Claude."""
    payload      = handle_yf_payload(ticker)
    quant_metrics = handle_quant_metrics(ticker, payload)
    pruned        = prune_payload_for_llm(payload)
    return {**pruned, "quant_metrics": quant_metrics}


def prune_payload_for_llm(payload: dict) -> dict:
    """Réduit le payload brut : 3 ans de financials annuels, 4 trimestres, signal utile uniquement."""
    if not isinstance(payload, dict):
        return {}

    out = {"ticker": payload.get("ticker")}

    for key in ("profile", "market_data", "valuation"):
        val = payload.get(key)
        if isinstance(val, dict) and val:
            out[key] = val

    fin = _safe_get(payload, "financials_summary")
    if isinstance(fin, dict):
        income   = _filter_income(_slice_years(_safe_get(fin, "income_statement"), 3))
        cashflow = _filter_cashflow(_slice_years(_safe_get(fin, "cashflow"), 3))
        balance  = _filter_balance(_slice_years(_safe_get(fin, "balance_sheet"), 1))

        out["financials_annual"] = {
            "income":   income,
            "cashflow": cashflow,
            "balance":  balance,
        }

    q_fin = _slice_quarters(_safe_get(payload, "financials_quarterly", "income_statement"), 4)
    if isinstance(q_fin, dict):
        q_clean = {
            period: {k: vals[k] for k in ("Total Revenue", "EBITDA", "Net Income") if k in vals}
            for period, vals in q_fin.items()
            if isinstance(vals, dict)
        }
        if q_clean:
            out["financials_quarterly"] = q_clean

    return out


# ---------------------------------------------------------------------------
# Filtres par état financier
# ---------------------------------------------------------------------------

def _filter_income(d: dict | None) -> dict | None:
    if not isinstance(d, dict):
        return None
    return {
        year: {k: vals[k] for k in ("Total Revenue", "EBITDA", "Net Income") if k in vals}
        for year, vals in d.items()
        if isinstance(vals, dict)
    }


def _filter_cashflow(d: dict | None) -> dict | None:
    if not isinstance(d, dict):
        return None
    return {
        year: {"Free Cash Flow": vals["Free Cash Flow"]}
        for year, vals in d.items()
        if isinstance(vals, dict) and "Free Cash Flow" in vals
    }


def _filter_balance(d: dict | None) -> dict | None:
    if not isinstance(d, dict):
        return None
    keep = ("Net Debt", "Total Debt", "Cash And Cash Equivalents", "Stockholders Equity")
    return {
        year: {k: vals[k] for k in keep if k in vals}
        for year, vals in d.items()
        if isinstance(vals, dict)
    }


# ---------------------------------------------------------------------------
# Helpers dict
# ---------------------------------------------------------------------------

def _safe_get(d, *keys):
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _slice_years(d: dict, max_years: int) -> dict | None:
    if not isinstance(d, dict):
        return None
    try:
        years = sorted(d.keys(), reverse=True)[:max_years]
        return {y: d[y] for y in years if y in d}
    except Exception:
        return None


def _slice_quarters(d: dict, max_q: int) -> dict | None:
    if not isinstance(d, dict):
        return None
    try:
        qs = sorted(d.keys(), reverse=True)[:max_q]
        return {q: d[q] for q in qs if q in d}
    except Exception:
        return None
