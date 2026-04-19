import streamlit as st
from datamanager.prices import get_prices
from datamanager.quant_metrics import handle_quant_metrics, handle_yf_payload
from visuals.common import PALETTE, lighten
import plotly.graph_objects as go
from datetime import date, timedelta
import numpy as np
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed

@st.cache_data(ttl=3600, show_spinner=False)
def load_analysis_data(selected_ticker, competitors):

    competitor_tickers = [c["ticker"] for c in competitors]
    all_tickers = [selected_ticker] + competitor_tickers

    start_date = date.today() - timedelta(days=252)
    end_date = date.today()

    payloads = {}
    metrics = {}
    prices = {}

    def load_ticker_data(t):

        payload = handle_yf_payload(t)

        metric = None
        if payload:
            metric = handle_quant_metrics(t, payload)

        price = get_prices(t, start_date, end_date)
        if price is None:
            return t, payload, metric, None

        if price.empty:
            return t, payload, metric, price

        if t in price.columns:
            price = price[[t]].copy()

        return t, payload, metric, price

    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = [executor.submit(load_ticker_data, t) for t in all_tickers]

        for future in as_completed(futures):
            t, payload, metric, price = future.result()

            if payload:
                payloads[t] = payload

            if metric:
                metrics[t] = metric

            if price is not None:
                prices[t] = price

    for t, df in prices.items():
        if df is None or df.empty:
            continue

    return payloads, metrics, prices

@st.cache_data(ttl=3600, show_spinner=False)
def get_payload_cached(ticker: str):
    return handle_yf_payload(ticker)


@st.cache_data(ttl=3600, show_spinner=False)
def get_prices_cached(ticker: str, start, end):
    return get_prices(ticker, start, end)


@st.cache_data(ttl=3600, show_spinner=False)
def get_quant_metrics_cached(ticker: str):
    payload = get_payload_cached(ticker)
    return handle_quant_metrics(ticker, payload)

QUANT_LABELS = {
    "pe": "P/E Ratio",
    "ps": "P/S Ratio",
    "pb": "P/B Ratio",
    "ev": "Enterprise Value",
    "ev_ebitda": "EV / EBITDA",
    "ev_sales": "EV / Sales",
    "peg": "PEG Ratio",
    "fcf_yield": "FCF Yield",

    "revenue_yoy": "Revenue YoY",
    "ebitda_yoy": "EBITDA YoY",
    "net_income_yoy": "Net Income YoY",

    "gross_margin": "Gross Margin",
    "operating_margin": "Operating Margin",
    "net_margin": "Net Margin",
    "roe": "ROE",
    "roa": "ROA",
    "roic": "ROIC",

    "net_debt_ebitda": "Net Debt / EBITDA",
    "debt_to_equity": "Debt / Equity",

    "revenue": "Revenue",
    "ebitda": "EBITDA",
    "net_income": "Net Income",
    "fcf": "Free Cash Flow",
    "eps": "EPS",
}

def _period_to_quarter(df):
    if df is None:
        return df

    def convert(d):
        try:
            d = pd.to_datetime(d)
            q = (d.month - 1) // 3 + 1
            return f"{d.year} Q{q}"
        except:
            return d

    # cas 1 — dates dans index
    if isinstance(df.index, pd.DatetimeIndex) or isinstance(df.index[0], str):
        df = df.copy()
        df.index = df.index.map(convert)
        df.index.name = "period"
        return df

    # cas 2 — colonne period
    if "period" in df.columns:
        df = df.copy()
        df["period"] = df["period"].map(convert)

    return df

def _format_money(v):
    if v is None or pd.isna(v):
        return "—"

    v = float(v)
    abs_v = abs(v)

    if abs_v >= 1e12:
        return f"{v/1e12:.2f}T$"
    if abs_v >= 1e9:
        return f"{v/1e9:.2f}B$"
    if abs_v >= 1e6:
        return f"{v/1e6:.2f}M$"
    if abs_v >= 1e3:
        return f"{v/1e3:.2f}K$"

    return f"{v:.2f}"

def _format_dataframe_money(df: pd.DataFrame):
    return df.map(_format_money)

def _build_comparable_table(payloads: dict, statement_key: str):
    """
    payloads:
        {
            "ATD.TO": payload,
            "WMT": payload
        }
    """

    rows = {}

    for ticker, payload in payloads.items():

        fin = payload.get("financials_summary", {})
        statement = fin.get(statement_key)

        latest = _latest_annual_row(statement)
        if not latest:
            continue

        for field, value in latest.items():
            rows.setdefault(field, {})[ticker] = value

    if not rows:
        return None

    return pd.DataFrame(rows).T

def _latest_annual_row(fin_dict: dict):
    if not fin_dict:
        return None

    years = sorted(fin_dict.keys())
    return fin_dict[years[-1]]

def _load_peer_payloads(peer_tickers: list[str]) -> dict:
    out = {}

    for t in peer_tickers:
        try:
            payload = handle_yf_payload(t)
            if payload:
                out[t] = payload
        except Exception:
            pass

    return out

def display_micro_with_peers(payload: dict, peer_tickers: list[str], payloads: dict):
    pd.options.display.float_format = "{:,.2f}".format

    if not payload:
        st.warning("Payload vide")
        return

    ticker = payload.get("ticker", "Unknown")

    st.header(f"Micro Financials — {ticker}")

    # -------------------------
    # valuation
    # -------------------------
    st.subheader("Valuation")

    val = payload.get("valuation", {})
    mc = val.get("market_cap")

    st.metric("Market Cap", _format_money(mc))

    # -------------------------
    # peers load
    # -------------------------
    peer_payloads = {
        t: payloads[t]
        for t in peer_tickers
        if t in payloads
    }

    all_payloads = {
        ticker: payload,
        **peer_payloads
    }

    # -------------------------
    # income comparable
    # -------------------------
    st.subheader("Income Statement (Latest Year - Comparable)")

    df_income = _build_comparable_table(
        all_payloads,
        "income_statement"
    )

    if df_income is not None and not df_income.empty:
        df_income = _format_dataframe_money(df_income.T)
        st.dataframe(df_income)

    # -------------------------
    # balance comparable
    # -------------------------
    st.subheader("Balance Sheet (Latest Year - Comparable)")

    df_balance = _build_comparable_table(
        all_payloads,
        "balance_sheet"
    )

    if df_balance is not None and not df_balance.empty:
        df_balance = _format_dataframe_money(df_balance.T)
        st.dataframe(df_balance)

    # -------------------------
    # cashflow comparable
    # -------------------------
    st.subheader("Cashflow (Latest Year - Comparable)")

    df_cf = _build_comparable_table(
        all_payloads,
        "cashflow"
    )

    if df_cf is not None and not df_cf.empty:
        df_cf = _format_dataframe_money(df_cf.T)
        st.dataframe(df_cf)

    # -------------------------
    # quarterly ticker only
    # -------------------------
    st.subheader("Quarterly Financials (Ticker only)")

    q_fin = payload.get("financials_quarterly", {})

    income_q = _dict_to_df(q_fin.get("income_statement"))
    cashflow_q = _dict_to_df(q_fin.get("cashflow"))
    
    income_q = _period_to_quarter(income_q)
    cashflow_q = _period_to_quarter(cashflow_q)

    if income_q is not None:
        income_q = _format_dataframe_money(income_q)

    if cashflow_q is not None:
        cashflow_q = _format_dataframe_money(cashflow_q)

    _safe_display_df(income_q, "**Income Statement (Quarterly)**")
    _safe_display_df(cashflow_q, "**Cash Flow (Quarterly)**")

def _format_pct(v):
    if v is None:
        return "—"
    return f"{v * 100:.2f}%"


def _format_num(v):
    if v is None:
        return "—"
    return f"{v:.2f}"

def _dict_to_df(d: dict):
    """Convert nested dict {period: {field: value}} to DataFrame."""
    if not d:
        return None
    df = pd.DataFrame(d).T
    df.index.name = "period"
    return df


def _safe_dict(d):
    """Retourne dict vide si None."""
    return d if isinstance(d, dict) else {}


def _safe_display_df(df, title: str):
    """Affiche dataframe seulement si valide."""
    if df is None:
        return
    if hasattr(df, "empty") and df.empty:
        return

    st.markdown(title)
    st.dataframe(df)

def display_quant_metrics(metrics: dict):
    if not metrics:
        return

    st.header("Quant Metrics")

    sections = [
        ("valuation", "Valuation"),
        ("growth", "Growth"),
        ("profitability", "Profitability"),
        ("leverage", "Leverage"),
        ("ttm", "TTM"),
    ]

    for key, title in sections:

        block = metrics.get(key)
        if not block:
            continue

        st.subheader(title)

        cols = st.columns(3)
        i = 0

        for k, v in block.items():

            label = QUANT_LABELS.get(k, k)

            # formatting dynamique
            if key == "growth" or "margin" in k or "yield" in k:
                value = _format_pct(v)

            elif key == "ttm" and k != "eps":
                value = _format_money(v)

            elif k == "ev":
                value = _format_money(v)

            else:
                value = _format_num(v)

            cols[i % 3].metric(label, value)
            i += 1 

def render_swot(swot: dict):
    if not swot:
        return

    def to_list(items):
        return "".join(f"<li>{x}</li>" for x in items)

    html = f"""
<style>
.swot-grid {{
    display:grid;
    grid-template-columns:1fr 1fr;
    grid-template-rows:auto auto;
    gap:0;
    margin-top:20px;
}}

.swot-cell {{
    padding:22px;
    min-height:180px;
}}

.swot-title {{
    text-align:center;
    font-size:20px;
    font-weight:600;
    margin-bottom:12px;
}}

.swot-cell ul {{
    margin-left:18px;
}}

.swot-top-left {{
    border-right:1px solid rgba(255,255,255,0.2);
    border-bottom:1px solid rgba(255,255,255,0.2);
}}

.swot-top-right {{
    border-bottom:1px solid rgba(255,255,255,0.2);
}}

.swot-bottom-left {{
    border-right:1px solid rgba(255,255,255,0.2);
}}

.swot-bottom-right {{
}}

</style>

<h2>6. ANALYSE FFOM (SWOT)</h2>

<div class="swot-grid">

<div class="swot-cell swot-top-left">
<div class="swot-title">Forces</div>
<ul>
{to_list(swot["forces"])}
</ul>
</div>

<div class="swot-cell swot-top-right">
<div class="swot-title">Opportunités</div>
<ul>
{to_list(swot["opportunites"])}
</ul>
</div>

<div class="swot-cell swot-bottom-left">
<div class="swot-title">Faiblesses</div>
<ul>
{to_list(swot["faiblesses"])}
</ul>
</div>

<div class="swot-cell swot-bottom-right">
<div class="swot-title">Menaces</div>
<ul>
{to_list(swot["menaces"])}
</ul>
</div>

</div>
"""

    st.markdown(html, unsafe_allow_html=True)

import html
import streamlit as st


def render_paragraph(text: str):
    # Render text without markdown interpretation
    st.markdown(
        f"<div style='white-space: pre-wrap; line-height:1.6;'>{html.escape(text)}</div>",
        unsafe_allow_html=True
    )


def display_response_contents(data):
    sections = data["sections"]

    st.markdown("---")

    st.markdown("## 1. Résumé exécutif")
    render_paragraph(sections["executive_summary"])

    st.markdown("## 2. Profil de l’entreprise")
    render_paragraph(sections["company_profile"])

    st.markdown("## 3. Qualité financière")
    render_paragraph(sections["financial_quality"])

    st.markdown("## 4. Analyse concurrentielle")
    render_paragraph(sections["competitive_analysis"])

    st.markdown("## 5. Secteur & environnement")
    render_paragraph(sections["sector_environment"])

    render_swot(sections["swot"])

    st.markdown("## 7. Risques principaux")
    for r in sections["risks"]:
        render_paragraph(f"- {r}")

    st.markdown("## 8. Sentiment de marché")
    render_paragraph(sections["market_sentiment"])

    st.markdown("## 9. Conclusion investissement")
    render_paragraph(sections["investment_conclusion"])

def plot_competitors_timeseries(selected_ticker, selected_name, competitors, prices):

    competitor_tickers = [c["ticker"] for c in competitors]  # peut être []
    all_tickers = [selected_ticker] + competitor_tickers
    print(prices)
    frames = []
    for ticker in all_tickers:
        price = prices.get(ticker)
        if price is None or price.empty:
            continue
        series = price.iloc[:, 0]
        series.name = ticker
        frames.append(series)

    prices_df = pd.concat(frames, axis=1) if frames else pd.DataFrame()

    if prices_df.empty:
        st.warning("Prix indisponible pour ce titre.")
        return

    prices_df.index = pd.to_datetime(prices_df.index)
    prices_df = prices_df.sort_index().bfill()

    df_perf = prices_df / prices_df.iloc[0] - 1

    if selected_ticker not in df_perf.columns:
        st.warning("Prix indisponible pour le ticker principal.")
        return

    flat = df_perf.values[~np.isnan(df_perf.values)]
    if flat.size == 0:
        y_min, y_max = 0.0, 1.0
    else:
        y_min, y_max = float(flat.min()), float(flat.max())

    pad = 0.005 * (y_max - y_min) if y_max > y_min else 1.0

    fig = go.Figure()

    base = PALETTE["primary"]
    glow = lighten(base, factor=1.7)
    COMP_COLORS = ["#2563EB", "#F59E0B", "#10B981", "#A855F7"]

    date_str = df_perf.index.strftime("%d %b %Y")
    hover = "%{fullData.name}: %{y:.2%}<extra></extra>"

    # Glow principal
    fig.add_trace(go.Scatter(
        x=date_str,
        y=df_perf[selected_ticker],
        showlegend=False,
        line=dict(color=glow, width=10),
        opacity=0.25,
        hoverinfo="skip",
    ))

    # Ligne principale
    fig.add_trace(go.Scatter(
        x=date_str,
        y=df_perf[selected_ticker],
        name=f"{selected_name} ({selected_ticker})",
        line=dict(color=base, width=4),
        hovertemplate=hover,
    ))

    # Compétiteurs / comparable (liste peut être vide)
    for i, comp in enumerate(competitors):
        t = comp["ticker"]
        name = comp["name"]
        if t not in df_perf.columns:
            continue
        fig.add_trace(go.Scatter(
            x=date_str,
            y=df_perf[t],
            name=f"{name} ({t})",
            line=dict(color=COMP_COLORS[i % len(COMP_COLORS)], width=2),
            hovertemplate=hover,
        ))

    fig.update_layout(
        height=450,
        hovermode="x unified",
        margin=dict(l=40, r=40, t=20, b=40),
        yaxis=dict(range=[y_min - pad, y_max + pad], tickformat=".0%"),
        xaxis=dict(type="category", rangeslider=dict(visible=False)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hoverlabel=dict(bgcolor="rgba(17,24,39,0.95)", bordercolor="rgba(255,255,255,0.05)"),
    )
    fig.update_xaxes(tickmode="auto", nticks=10)

    st.plotly_chart(
        fig,
        width="stretch",
        config={
            "displaylogo": False,
            "modeBarButtonsToRemove": ["zoomIn2d", "zoomOut2d", "autoScale2d"],
        },
    )

    return fig 

def _compute_pe_stats(ticker: str, prices: dict, payloads: dict) -> dict | None:
    """
    Calcule PE actuel et PE moyen sur 3 mois pour un ticker.
    Retourne {"current": float, "avg_3m": float} ou None.
    """
    price_df = prices.get(ticker)
    payload  = payloads.get(ticker)
 
    if price_df is None or price_df.empty or not payload:
        return None
 
    series = price_df.iloc[:, 0]
    pe_series = compute_pe_timeseries_from_prices(series, payload)
 
    if pe_series is None or pe_series.empty:
        return None
 
    pe_series.index = pd.to_datetime(pe_series.index)
    pe_series = pe_series.sort_index().dropna()
 
    if pe_series.empty:
        return None
 
    pe_current = float(pe_series.iloc[-1])
 
    cutoff_3m = pe_series.index[-1] - pd.DateOffset(months=3)
    pe_3m = pe_series[pe_series.index >= cutoff_3m]
    pe_avg_3m = float(pe_3m.mean()) if not pe_3m.empty else None
 
    return {"current": pe_current, "avg_3m": pe_avg_3m}
 
 
def display_pe_metrics(
    selected_ticker: str,
    selected_name: str,
    competitors: list,
    prices: dict,
    payloads: dict,
    etf_ticker: str | None = None,
) -> dict:
    """
    Affiche PE actuel + PE moyen 3 mois via st.metric pour le ticker principal
    et chaque compétiteur — l'ETF de référence (etf_ticker) est exclu.
 
    Retourne un dict structuré pour le PDF :
    {
      ticker: {"name": str, "current": float|None, "avg_3m": float|None},
      ...
    }
    """
    all_entries = [{"ticker": selected_ticker, "name": selected_name}] + [
        c for c in competitors if c["ticker"] != etf_ticker
    ]
    pe_results = {}
 
    for entry in all_entries:
        t    = entry["ticker"]
        name = entry["name"]
        stats = _compute_pe_stats(t, prices, payloads)
        pe_results[t] = {
            "name":    name,
            "current": stats["current"]  if stats else None,
            "avg_3m":  stats["avg_3m"]   if stats else None,
        }
 
    if not pe_results:
        st.warning("P/E indisponible.")
        return {}
 
    # Affichage en colonnes (max 4 par ligne)
    entries = list(pe_results.items())
    chunk_size = 4
    for i in range(0, len(entries), chunk_size):
        chunk = entries[i:i + chunk_size]
        cols  = st.columns(len(chunk))
        for col, (t, info) in zip(cols, chunk):
            current = f"{info['current']:.1f}x" if info["current"] is not None else "—"
            avg_3m  = f"{info['avg_3m']:.1f}x"  if info["avg_3m"]  is not None else "—"
            with col:
                st.markdown(f"**{info['name']} ({t})**")
                st.metric("P/E actuel",      current)
                st.metric("P/E moy. 3 mois", avg_3m)
 
    return pe_results

def plot_competitors_pe_timeseries(
    selected_ticker,
    selected_name,
    competitors,
    prices,
    payloads,
):

    all_tickers = [selected_ticker] + [c["ticker"] for c in competitors]

    pe_frames = []

    for ticker in all_tickers:
        price_df = prices.get(ticker)
        payload = payloads.get(ticker)

        if price_df is None or price_df.empty or not payload:
            continue

        series = price_df.iloc[:, 0]

        pe_series = compute_pe_timeseries_from_prices(
            price_series=series,
            payload=payload,
        )

        if pe_series is None or pe_series.empty:
            continue

        pe_series.name = ticker
        pe_frames.append(pe_series)

    pe_df = pd.concat(pe_frames, axis=1) if pe_frames else pd.DataFrame()

    if pe_df.empty:
        st.warning("Impossible de calculer le P/E.")
        return

    pe_df.index = pd.to_datetime(pe_df.index)
    pe_df = pe_df.sort_index().bfill()

    if selected_ticker not in pe_df.columns:
        st.warning("P/E indisponible pour le ticker principal.")
        return

    # -------------------------
    # Plot
    # -------------------------
    flat = pe_df.values[~np.isnan(pe_df.values)]
    y_min, y_max = float(flat.min()), float(flat.max())
    pad = 0.02 * (y_max - y_min) if y_max > y_min else 1.0

    fig = go.Figure()

    base = PALETTE["primary"]
    glow = lighten(base, factor=1.7)
    COMP_COLORS = ["#2563EB", "#F59E0B", "#10B981", "#A855F7"]

    dates = pe_df.index  # ✅ vrai axe temps
    hover = "%{fullData.name}: %{y:.2f}<extra></extra>"

    # Glow principal
    fig.add_trace(go.Scatter(
        x=dates,
        y=pe_df[selected_ticker],
        showlegend=False,
        line=dict(color=glow, width=10),
        opacity=0.25,
        hoverinfo="skip",
    ))

    # Ligne principale
    fig.add_trace(go.Scatter(
        x=dates,
        y=pe_df[selected_ticker],
        name=f"{selected_name} ({selected_ticker})",
        line=dict(color=base, width=4),
        hovertemplate=hover,
    ))

    # Compétiteurs
    for i, comp in enumerate(competitors):
        t = comp["ticker"]
        name = comp["name"]

        if t not in pe_df.columns:
            continue

        fig.add_trace(go.Scatter(
            x=dates,
            y=pe_df[t],
            name=f"{name} ({t})",
            line=dict(color=COMP_COLORS[i % len(COMP_COLORS)], width=2),
            hovertemplate=hover,
        ))

    fig.update_layout(
        height=450,
        hovermode="x unified",
        margin=dict(l=40, r=40, t=20, b=40),
        yaxis=dict(range=[y_min - pad, y_max + pad], title="P/E Ratio"),
        xaxis=dict(
            type="date",              # ✅ FIX CRUCIAL
            tickformat="%b %Y",       # ex: Jan 2026
            rangeslider=dict(visible=False),
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1
        ),
    )

    fig.update_xaxes(nticks=10)

    st.plotly_chart(fig, width="stretch")

    return fig 

def compute_pe_timeseries_from_prices(price_series, payload):
    if price_series is None or price_series.empty:
        return None

    try:
        eps = payload.get("valuation", {}).get("trailing_eps")

        if eps is None or eps <= 0:
            return None

    except Exception:
        return None

    pe = price_series / eps

    return pe.replace([np.inf, -np.inf], np.nan)

def compute_single_stock_beta(prices, index_map, start_date, end_date):
    import statsmodels.api as sm

    rf_annual = 0.04
    rf_daily = (1 + rf_annual) ** (1 / 252) - 1

    # returns du titre
    r_i = prices.iloc[:, 0].pct_change().dropna()

    results = {}

    for label, ticker in index_map.items():
        bench_prices = get_prices(ticker, start_date, end_date)
        if bench_prices.empty:
            continue

        r_m = bench_prices.iloc[:, 0].pct_change()

        df_reg = pd.concat([r_i, r_m], axis=1).dropna()
        df_reg.columns = ["asset", "market"]

        # fenêtre fixe 1 an
        df_reg = df_reg.tail(252)

        if len(df_reg) < 30:
            continue

        y = df_reg["asset"] - rf_daily
        X = df_reg["market"] - rf_daily
        X = sm.add_constant(X)

        model = sm.OLS(y, X).fit()

        beta = model.params.iloc[1]
        r2 = model.rsquared

        results[label] = (beta, r2)

    return results

def display_stock_beta_section(prices, ticker=None, start_date=None, end_date=None):
    """
    prices: DataFrame OU dict[ticker -> DataFrame]
    ticker: requis si prices est un dict
    """

    st.subheader("Sensibilité au marché (Beta)")

    # ---- gérer dict vs DataFrame ----
    if isinstance(prices, dict):
        if ticker is None or ticker not in prices:
            st.info("Ticker invalide pour les données de prix.")
            return
        prices = prices[ticker]

    if prices is None or prices.empty:
        st.info("Pas de données de prix.")
        return

    if start_date is None:
        start_date = prices.index.min()
    if end_date is None:
        end_date = prices.index.max()

    index_map = {
        "S&P 500": "^GSPC",
        "TSX": "^GSPTSE",
    }

    betas = compute_single_stock_beta(
        prices,
        index_map,
        start_date=start_date,
        end_date=end_date,
    )

    if not betas:
        st.info("Pas assez de données pour calculer le beta.")
        return

    cols = st.columns(len(betas))

    for i, (label, (beta, r2)) in enumerate(betas.items()):
        cols[i].metric(
            f"Beta vs {label}",
            f"{beta:.2f}",
            delta=f"R²: {r2:.2f}"
        )
