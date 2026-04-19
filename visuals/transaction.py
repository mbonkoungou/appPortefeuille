"""
Composants visuels de la page Transactions — Streamlit uniquement.
Aucune logique métier ici : les appels S3 et rebuilds sont dans datamanager/.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st
from datetime import date

from datamanager.transactions import add_transaction
from datamanager.positions import (
    enrich_positions_with_sectors,
    rebuild_positions_from_transactions,
    save_positions_and_sector,
)
from datamanager.loaders import get_available_sectors


# ---------------------------------------------------------------------------
# Sélecteurs réutilisables
# ---------------------------------------------------------------------------

def select_tsx_stock(
    tsx_df: pd.DataFrame,
    positions: pd.DataFrame,
    title: str = "Titre à acheter",
    pre_selected_ticker: str | None = None,
    remove_portfolio_tickers: bool = True,
) -> pd.Series | None:
    df = tsx_df.copy()
    if remove_portfolio_tickers:
        df = df[~df["ticker"].isin(set(positions["ticker"]))]
    if df.empty:
        return None

    df["_label"] = df["ticker"] + " — " + df["name"]
    options       = df["_label"].tolist()

    default_index = None
    if pre_selected_ticker is not None:
        match = df[df["ticker"] == pre_selected_ticker]
        if not match.empty:
            default_index = options.index(match["_label"].iloc[0])

    selected = st.selectbox(title, options=options, index=default_index, placeholder="Rechercher...")
    if selected is None:
        return None
    return df.loc[df["_label"] == selected].iloc[0]


def select_ticker_to_sell(positions: pd.DataFrame) -> pd.Series | None:
    active = positions[positions["sell_date"].isna()].copy()
    if active.empty:
        st.warning("Aucune position active.")
        return None

    grouped = active.groupby(["ticker", "name"])["quantity"].sum().reset_index()
    grouped["_label"] = grouped["ticker"] + " — " + grouped["name"]

    selected = st.selectbox(
        "Titre à vendre",
        options=grouped["_label"].tolist(),
        index=None,
        placeholder="Rechercher...",
    )
    if selected is None:
        return None
    return grouped.loc[grouped["_label"] == selected].iloc[0]


# ---------------------------------------------------------------------------
# Liste des transactions avec annulation
# ---------------------------------------------------------------------------

def render_transaction_list(transactions: pd.DataFrame) -> bool:
    """
    Affiche les transactions 2026+ avec un bouton X par ligne.
    Retourne True si le formulaire de création doit s'afficher.
    """
    if not st.session_state.get("show_tx_form", False):
        if st.button("Créer une transaction"):
            st.session_state["show_tx_form"] = True
            st.rerun()

    df = transactions.copy()
    if not df.empty and "Trade Date" in df.columns:
        df["_date_sort"] = pd.to_datetime(df["Trade Date"], dayfirst=True, errors="coerce")
        df = df[df["_date_sort"].dt.year >= 2026]
        df = df.sort_values("_date_sort", ascending=False).reset_index(drop=True)

    if df.empty:
        st.info("Aucune transaction enregistrée pour 2026.")
        return st.session_state.get("show_tx_form", False)

    st.subheader("Transactions")

    for _, row in df.iterrows():
        tx_id  = row.get("tx_id", "")
        action = str(row.get("Action", "")).upper()
        qty    = row.get("Quantity", "")
        price  = row.get("Price", "")

        action_color = "green" if action == "BUY" else "red"
        price_str = f"{float(price):.2f} CAD" if pd.notna(price) and str(price).strip() != "" else "—"
        qty_str   = f"{abs(float(qty)):.0f}"  if pd.notna(qty)   and str(qty).strip()   != "" else "—"

        with st.container(border=True):
            col1, col2, col3, col4, col5, col_del = st.columns([2, 3, 1, 1, 2, 1])
            col1.markdown(f"**{row.get('Trade Date', '')}**")
            col2.markdown(f"{row.get('Name', '')} `{row.get('Ticker', '')}`")
            col3.markdown(f":{action_color}[**{action}**]")
            col4.write(qty_str)
            col5.write(price_str)
            with col_del:
                if st.button("X", key=f"del_tx_{tx_id}", help="Annuler cette transaction"):
                    st.session_state[f"confirm_cancel_{tx_id}"] = True
                    st.rerun()

        if st.session_state.get(f"confirm_cancel_{tx_id}", False):
            from datamanager.transactions import cancel_transaction
            st.warning(
                f"Annuler **{action} {qty_str} x {row.get('Ticker', '')}** "
                f"du {row.get('Trade Date', '')} ? "
                f"Les positions seront reconstruites depuis le log."
            )
            c1, c2 = st.columns(2)
            with c1:
                if st.button("Confirmer", key=f"confirm_yes_{tx_id}"):
                    try:
                        cancel_transaction(tx_id)
                        st.session_state.pop(f"confirm_cancel_{tx_id}", None)
                        st.success("Transaction annulée.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Erreur : {e}")
            with c2:
                if st.button("Annuler", key=f"confirm_no_{tx_id}"):
                    st.session_state.pop(f"confirm_cancel_{tx_id}", None)
                    st.rerun()

    return st.session_state.get("show_tx_form", False)


# ---------------------------------------------------------------------------
# Formulaire de création
# ---------------------------------------------------------------------------

def render_transaction_form(positions: pd.DataFrame, tsx_df: pd.DataFrame) -> None:
    with st.container(border=True):
        st.markdown("#### Nouvelle transaction")

        col_back, _ = st.columns([1, 5])
        with col_back:
            if st.button("← Retour"):
                st.session_state["show_tx_form"] = False
                st.rerun()

        st.markdown("""
        <style>
        div[data-baseweb="select"]       { max-width: 600px; }
        div[data-testid="stNumberInput"] { max-width: 600px; }
        div[data-testid="stDateInput"]   { max-width: 600px; }
        </style>
        """, unsafe_allow_html=True)

        action = st.radio("Type", ["Acheter", "Vendre"], horizontal=True)

        if action == "Acheter":
            _render_buy_form(positions, tsx_df)
        else:
            _render_sell_form(positions)


def _render_buy_form(positions: pd.DataFrame, tsx_df: pd.DataFrame) -> None:
    selected = select_tsx_stock(tsx_df, positions, remove_portfolio_tickers=False)
    if selected is None:
        return

    ticker   = selected["ticker"]
    name     = selected["name"]
    quantity = st.number_input("Quantité", min_value=1, step=1)
    avg_cost = st.number_input("Prix d'achat par unité", min_value=0.0, step=0.01)

    enriched = enrich_positions_with_sectors(None, positions)
    sectors  = get_available_sectors(enriched)
    sector   = st.selectbox("Secteur", options=sectors, key=f"sector_{ticker}")
    buy_date = st.date_input("Date d'achat", value=date.today())

    if st.button("Confirmer achat"):
        add_transaction(
            trade_date=buy_date, name=name, ticker=ticker,
            action="BUY", quantity=quantity, price=avg_cost,
        )
        new_positions = rebuild_positions_from_transactions()
        save_positions_and_sector(new_positions, sector, ticker, name)
        st.success("Achat enregistré.")
        st.session_state["show_tx_form"] = False
        st.rerun()


def _render_sell_form(positions: pd.DataFrame) -> None:
    selected = select_ticker_to_sell(positions)
    if selected is None:
        return

    ticker    = selected["ticker"]
    name      = selected["name"]
    total_qty = positions[
        (positions["ticker"] == ticker) & (positions["sell_date"].isna())
    ]["quantity"].sum()

    sell_qty   = st.number_input("Quantité à vendre", min_value=1, max_value=int(total_qty), step=1)
    sell_price = st.number_input("Prix de vente par unité", min_value=0.0, step=0.01)
    sell_date  = st.date_input("Date de vente", value=date.today())

    if st.button("Confirmer vente"):
        add_transaction(
            trade_date=sell_date, name=name, ticker=ticker,
            action="SELL", quantity=sell_qty, price=sell_price,
        )
        new_positions = rebuild_positions_from_transactions()
        save_positions_and_sector(new_positions)
        st.success("Vente enregistrée.")
        st.session_state["show_tx_form"] = False
        st.rerun()
