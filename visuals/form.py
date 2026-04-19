"""
Composants visuels de la page Form — Streamlit + Plotly.
Aucune logique métier ici : les calculs sont dans datamanager/portfolio.py.
"""
from __future__ import annotations

import pandas as pd
import plotly.express as pxpress
import streamlit as st

from datamanager.loaders import get_sectors_etf as get_sectors_ETF
from datamanager.forms import list_forms, load_form
from datamanager.aws_s3 import delete_object_s3
from visuals.portfolio import build_sector_ticker_color_map
from visuals.dashboard import plot_sector_sunburst


# ---------------------------------------------------------------------------
# Helpers données
# ---------------------------------------------------------------------------

def get_etf_for_sector(secteur: str) -> dict | None:
    try:
        df = get_sectors_ETF()
        if df is None or df.empty:
            return None
        match = df[df["Secteur"].str.lower() == secteur.lower()]
        if match.empty:
            return None
        row = match.iloc[0]
        return {"ticker": row["Ticker"], "name": row["Nom ETF"]}
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Graphiques
# ---------------------------------------------------------------------------

def plot_sector_pie_simple(positions: pd.DataFrame, selected_sector) -> object | None:
    if positions.empty or "secteur_base" not in positions.columns:
        st.info("Pas de données à afficher.")
        return None
    df = (
        positions[positions["secteur_base"] == selected_sector]
        .groupby("ticker")["value_today"]
        .sum()
        .reset_index()
    )
    ticker_colors = build_sector_ticker_color_map(positions).get(selected_sector, {})
    fig = pxpress.sunburst(
        df, path=["ticker"], values="value_today",
        color="ticker", color_discrete_map=ticker_colors,
    )
    fig.update_traces(
        texttemplate="%{label}<br>%{percentRoot:.2%}", textinfo="label+text",
        root_color="#000000",
        hovertemplate="%{label}<br>%{value:,.0f} CAD<br>Pct total: %{percentRoot:.2%}<extra></extra>",
    )
    st.plotly_chart(fig, use_container_width=True)
    return fig


def render_ticker_charts_achat(
    selected_ticker, selected_name, comparable_ticker,
    comparable_name, etf_ticker, etf_name,
):
    from app.TickerAnalysis import load_analysis_data, plot_competitors_timeseries, display_pe_metrics

    competitors = []
    if comparable_ticker:
        competitors.append({"ticker": comparable_ticker, "name": comparable_name or comparable_ticker})
    if etf_ticker:
        competitors.append({"ticker": etf_ticker, "name": etf_name or etf_ticker})
    payloads, _, prices = load_analysis_data(selected_ticker, competitors)
    st.subheader("Performance relative")
    fig_price = plot_competitors_timeseries(selected_ticker, selected_name, competitors, prices)
    st.subheader("P/E")
    pe_data = display_pe_metrics(
        selected_ticker, selected_name, competitors, prices, payloads, etf_ticker=etf_ticker,
    )
    return fig_price, pe_data


def render_ticker_charts_vente(selected_ticker, selected_name, etf_ticker, etf_name):
    from app.TickerAnalysis import load_analysis_data, plot_competitors_timeseries, display_pe_metrics

    competitors = []
    if etf_ticker:
        competitors.append({"ticker": etf_ticker, "name": etf_name or etf_ticker})
    payloads, _, prices = load_analysis_data(selected_ticker, competitors)
    st.subheader("Performance relative")
    fig_price = plot_competitors_timeseries(selected_ticker, selected_name, competitors, prices)
    st.subheader("P/E")
    pe_data = display_pe_metrics(
        selected_ticker, selected_name, competitors, prices, payloads, etf_ticker=etf_ticker,
    )
    return fig_price, pe_data


def render_simulation_impact(
    positions_enriched: pd.DataFrame,
    simulated_positions: pd.DataFrame,
    secteur: str,
    beta_live: float | None,
) -> tuple:
    """
    Affiche la section impact portefeuille post-trade.
    Retourne (fig_sector_current, fig_sector_post).
    """
    with st.container(border=True):
        st.markdown("#### Impact portefeuille (post-trade)")
        if beta_live is not None:
            st.metric("Beta portefeuille (post-trade)", f"{beta_live:.2f}")
        else:
            st.caption("Beta non disponible (données insuffisantes sur la période).")

        st.markdown("**Allocation géographique / actifs**")
        col1, col2 = st.columns(2)
        with col1:
            st.caption("Actuelle")
            plot_sector_sunburst(positions_enriched)
        with col2:
            st.caption("Post-trade")
            plot_sector_sunburst(simulated_positions)

        st.markdown("**Allocation par secteur**")
        col3, col4 = st.columns(2)
        with col3:
            st.caption("Actuelle")
            fig_sector_current = plot_sector_pie_simple(positions_enriched, secteur)
        with col4:
            st.caption("Post-trade")
            fig_sector_post = plot_sector_pie_simple(simulated_positions, secteur)

    return fig_sector_current, fig_sector_post


# ---------------------------------------------------------------------------
# Liste des formulaires
# ---------------------------------------------------------------------------

def render_form_list(draft_key_fn) -> bool:
    """
    Affiche la liste des formulaires existants avec boutons Ouvrir / Supprimer.
    Retourne True si le formulaire de création/édition doit s'afficher.
    draft_key_fn : callable(form_key) → str   (passé depuis app/Form.py)
    """
    if not st.session_state.get("show_form", False):
        if st.button("Créer un nouveau formulaire"):
            for k in ("loaded_form", "loaded_form_key", "_figs",
                      "comparable_ticker", "comparable_name",
                      "_autosave_msg", "_last_direction"):
                st.session_state.pop(k, None)
            st.session_state["show_form"] = True
            st.rerun()

    try:
        forms = list_forms()
    except Exception as e:
        st.warning(f"Impossible de charger les formulaires : {e}")
        forms = []

    if forms and not st.session_state.get("show_form", False):
        st.subheader("Formulaires existants")
        df_forms = pd.DataFrame(forms)
        df_forms["last_modified"] = pd.to_datetime(
            df_forms["last_modified"]
        ).dt.strftime("%Y-%m-%d %H:%M")
        df_forms = df_forms.sort_values("last_modified", ascending=False).reset_index(drop=True)

        for _, row in df_forms.iterrows():
            form_data = {}
            try:
                form_data = load_form(row["key"])
            except Exception:
                pass

            qty   = form_data.get("transaction", {}).get("quantite")
            prix_ = (
                form_data.get("transaction", {}).get("prix_vente")
                or form_data.get("transaction", {}).get("prix")
            )
            direction_label = form_data.get("direction", "achat")
            prix_label = "Prix de vente" if direction_label == "vente" else "Prix"

            qty_str  = f"{float(qty):,.0f} actions" if qty   is not None else "—"
            prix_str = f"{float(prix_):,.2f} $"      if prix_ is not None else "—"

            with st.container(border=True):
                col_name, col_qty, col_prix, col_type, col_date, col_open, col_del = st.columns(
                    [3, 1.5, 1.5, 1.5, 1.5, 1, 1]
                )
                with col_name:
                    label = (
                        f"### {row['ticker']} — {row['name']}"
                        if row.get("name") else f"### {row['ticker']}"
                    )
                    st.markdown(label)
                    st.caption(f"Analyste : {row.get('analyste', '—')}")
                with col_qty:
                    st.markdown("**Quantité**")
                    st.write(qty_str)
                with col_prix:
                    st.markdown(f"**{prix_label}**")
                    st.write(prix_str)
                with col_type:
                    st.markdown("**Type**")
                    st.write(row.get("type", "—"))
                with col_date:
                    st.markdown("**Date**")
                    st.write(row.get("date", "—"))
                with col_open:
                    if st.button("Ouvrir", key=f"load_{row['key']}"):
                        for k in ("_figs", "comparable_ticker", "comparable_name",
                                  "_autosave_msg", "_last_direction"):
                            st.session_state.pop(k, None)
                        st.session_state["loaded_form"]     = form_data
                        st.session_state["loaded_form_key"] = row["key"]
                        st.session_state["show_form"]       = True
                        dk = draft_key_fn(row["key"])
                        if dk not in st.session_state:
                            st.session_state[dk] = form_data
                        st.rerun()
                with col_del:
                    if st.button("X", key=f"del_{row['key']}", help="Supprimer"):
                        st.session_state[f"confirm_del_{row['key']}"] = True
                        st.rerun()

                if st.session_state.get(f"confirm_del_{row['key']}", False):
                    st.warning(f"Supprimer **{row['ticker']}** ({row.get('date', '')}) ?")
                    c1, c2 = st.columns(2)
                    with c1:
                        if st.button("Confirmer", key=f"confirm_yes_{row['key']}"):
                            try:
                                delete_object_s3(row["key"])
                                st.session_state.pop(f"confirm_del_{row['key']}", None)
                                st.success("Formulaire supprimé.")
                                st.rerun()
                            except Exception as e:
                                st.error(f"Erreur : {e}")
                    with c2:
                        if st.button("Annuler", key=f"confirm_no_{row['key']}"):
                            st.session_state.pop(f"confirm_del_{row['key']}", None)
                            st.rerun()

                st.markdown(
                    f"<span style='color:gray;font-size:13px;'>Modifié le {row['last_modified']}</span>",
                    unsafe_allow_html=True,
                )

    elif not st.session_state.get("show_form", False):
        st.info("Aucun formulaire existant.")

    return st.session_state.get("show_form", False)
