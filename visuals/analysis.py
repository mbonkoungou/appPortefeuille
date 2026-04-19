"""
Composants visuels partagés entre MicroAnalysis et HoldingAnalysis.
Aucune logique métier : les appels LLM et données arrivent via datamanager/.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st


# ---------------------------------------------------------------------------
# Sélecteur de position active (HoldingAnalysis)
# ---------------------------------------------------------------------------

def select_active_position(positions: pd.DataFrame) -> pd.Series | None:
    if positions.index.name is not None:
        df         = positions.reset_index()
        ticker_col = positions.index.name
    else:
        df         = positions.copy()
        ticker_col = "ticker"

    df = df[df["sell_date"].isna()]
    if df.empty:
        st.warning("Aucune position active.")
        return None

    df["_label"] = df[ticker_col] + " — " + df["name"]

    st.markdown(
        "<style>div[data-baseweb='select'] { max-width: 600px; }</style>",
        unsafe_allow_html=True,
    )

    selected_label = st.selectbox(
        "Sélectionner un titre",
        options=df["_label"].tolist(),
        index=None,
        placeholder="Rechercher par ticker ou nom d'entreprise...",
    )
    if selected_label is None:
        return None
    return df.loc[df["_label"] == selected_label].iloc[0]


# ---------------------------------------------------------------------------
# Rendu d'analyse — commun aux deux pages
# ---------------------------------------------------------------------------

def render_ticker_analysis(
    ticker: str,
    name: str,
    competitors: list,
    in_portfolio: bool,
) -> None:
    """
    Orchestre le rendu complet d'analyse pour un titre.
    competitors : liste de dicts [{ticker, name}, ...]
    in_portfolio : True  → HoldingAnalysis (hold / vendre)
                   False → MicroAnalysis   (acheter / passer)
    """
    from datamanager.claude_manager import ClaudeManager, run_claude_analysis
    from app.TickerAnalysis import (
        display_response_contents,
        load_analysis_data,
        plot_competitors_timeseries,
        plot_competitors_pe_timeseries,
        display_micro_with_peers,
        display_quant_metrics,
        display_stock_beta_section,
    )

    peer_tickers = [c["ticker"] for c in competitors]
    claude       = ClaudeManager()

    # ---- Phase lourde : LLM + fetch données --------------------------------
    with st.spinner("Analyse en cours..."):
        analysis = run_claude_analysis(
            claude=claude,
            ticker=ticker,
            competitors=peer_tickers,
            in_portfolio=in_portfolio,
            company_name=name,
        )

        payloads, metrics, prices = load_analysis_data(ticker, competitors)

    payload        = payloads.get(ticker)
    ticker_metrics = metrics.get(ticker)

    # ---- Rendu texte LLM ---------------------------------------------------
    try:
        st.subheader(f"Analyse microéconomique du titre : {name} ({ticker})")
        display_response_contents(analysis)
    except Exception:
        st.error("Erreur parsing JSON Claude")
        st.code(analysis)
        st.stop()

    # ---- Graphiques --------------------------------------------------------
    st.subheader("Competitor returns")
    plot_competitors_timeseries(ticker, name, competitors, prices)
    plot_competitors_pe_timeseries(ticker, name, competitors, prices, payloads)
    display_micro_with_peers(payload, peer_tickers=peer_tickers, payloads=payloads)
    display_quant_metrics(ticker_metrics)

    if not in_portfolio and ticker in prices:
        display_stock_beta_section(prices[ticker])
