import streamlit as st
import pandas as pd

from datamanager.positions import load_positions, enrich_positions_with_sectors
from datamanager.prices import get_portfolio_prices
from datamanager.loaders import get_available_sectors
from visuals.dashboard import plot_sector_sunburst as prepare_sectors_and_plot
from visuals.simulations import build_simulated_positions, add_new_positions, get_last_prices


def run():
    st.markdown(
        """
        <style>
        div[data-baseweb="select"]       { max-width: 600px; }
        div[data-testid="stNumberInput"] { max-width: 600px; }
        div[data-testid="stDateInput"]   { max-width: 600px; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.title("Portfolio Simulations")

    positions = load_positions()
    positions = positions[positions["sell_date"].isna()].copy()

    if positions.empty:
        st.warning("No positions.")
        return

    end_date   = pd.Timestamp.today()
    start_date = end_date - pd.Timedelta(days=5)
    px         = get_portfolio_prices(start_date, end_date)

    if px.empty:
        st.warning("No prices.")
        return

    last_prices = get_last_prices(px)
    positions   = enrich_positions_with_sectors(px, positions)

    st.subheader("Adjust positions")
    sim_positions = build_simulated_positions(positions, last_prices)
    sim_positions = add_new_positions(sim_positions, positions)

    if sim_positions.empty:
        st.warning("No positions after simulation.")
        return

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Current allocation")
        prepare_sectors_and_plot(positions)
    with col2:
        st.subheader("Simulated allocation")
        prepare_sectors_and_plot(sim_positions)
