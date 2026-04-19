"""
Composants visuels de la page Simulations — Streamlit uniquement.
Aucune logique métier ici : les calculs de simulation sont dans les helpers ci-dessous.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st
import yfinance as yf

from datamanager.loaders import load_tsx_stocks, get_available_sectors


# ---------------------------------------------------------------------------
# Helpers prix
# ---------------------------------------------------------------------------

def get_live_price(ticker: str) -> float | None:
    try:
        t = yf.Ticker(ticker)
        fast = getattr(t, "fast_info", {}) or {}
        price = fast.get("lastPrice")
        if price is not None:
            return float(price)
        hist = t.history(period="1d")
        if not hist.empty:
            return float(hist["Close"].iloc[-1])
    except Exception:
        pass
    return None


def get_last_prices(px: pd.DataFrame) -> pd.Series:
    return px.iloc[-1]


# ---------------------------------------------------------------------------
# Composants visuels
# ---------------------------------------------------------------------------

def build_simulated_positions(base_positions: pd.DataFrame, last_prices: pd.Series) -> pd.DataFrame:
    """
    Affiche les positions avec des inputs sell/all et retourne le DataFrame simulé.
    """
    sim_rows = []

    for _, row in base_positions.iterrows():
        ticker       = row["ticker"]
        name         = row["name"]
        base_qty     = row["quantity"]
        price        = last_prices.get(ticker, 0)
        current_value = base_qty * price

        with st.container():
            col1, col2, col3, col4 = st.columns([3, 1.5, 1.5, 1])
            with col1:
                st.markdown(f"**{name} ({ticker})**")
                st.markdown(
                    f"<span style='font-size:0.9rem;'>{base_qty:.2f} shares</span>",
                    unsafe_allow_html=True,
                )
            with col2:
                st.markdown("**Price**")
                st.write(f"{price:,.2f} CAD")
            with col3:
                st.markdown("**Value**")
                st.write(f"{current_value:,.2f} CAD")
            with col4:
                sell_all = st.checkbox("All", key=f"all_{ticker}")

            sell_qty = st.number_input(
                label="",
                min_value=0.0,
                max_value=float(base_qty),
                value=0.0,
                key=f"sell_{ticker}",
            )
            st.divider()

        final_qty = 0 if sell_all else base_qty - sell_qty
        if final_qty <= 0:
            continue

        sim_rows.append({
            "ticker":      ticker,
            "name":        name,
            "quantity":    final_qty,
            "value_today": final_qty * price,
            "avg_cost":    row.get("avg_cost", price),
            "buy_date":    row.get("buy_date"),
            "sell_date":   None,
            "secteur_base": row.get("secteur_base"),
            "leaf_name":   ticker,
        })

    return pd.DataFrame(sim_rows)


def add_new_positions(sim_df: pd.DataFrame, enriched_positions: pd.DataFrame) -> pd.DataFrame:
    st.subheader("Add position")

    tsx = load_tsx_stocks()
    tsx["_label"] = tsx["ticker"] + " — " + tsx["name"]

    selected = st.selectbox(
        "Select TSX stock",
        options=tsx["_label"],
        index=None,
        key="select_ticker",
    )
    if selected is None:
        return sim_df

    row    = tsx[tsx["_label"] == selected].iloc[0]
    ticker = row["ticker"]
    name   = row["name"]

    qty = st.number_input("Quantity", min_value=0.0, value=0.0, key=f"qty_{ticker}")

    sectors = get_available_sectors(enriched_positions)
    sector  = st.selectbox("Sector", options=sectors, key=f"sector_{ticker}")

    if st.button("Add position", key=f"add_{ticker}"):
        if qty <= 0:
            st.warning("Enter a quantity")
            return sim_df

        price = get_live_price(ticker)
        if price is None:
            st.warning("Price not available")
            return sim_df

        new_row = pd.DataFrame([{
            "ticker":      ticker,
            "name":        name,
            "quantity":    qty,
            "value_today": qty * price,
            "avg_cost":    price,
            "buy_date":    pd.Timestamp.today(),
            "sell_date":   None,
            "secteur_base": sector,
            "leaf_name":   ticker,
        }])
        sim_df = pd.concat([sim_df, new_row], ignore_index=True)

    return sim_df
