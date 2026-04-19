import streamlit as st

from datamanager.loaders import load_competitors_portfolio
from datamanager.positions import load_positions
from visuals.analysis import select_active_position, render_ticker_analysis


def run():
    st.title("Analyse d'un titre du portefeuille")

    positions = load_positions()

    selected = select_active_position(positions)
    if selected is None:
        return

    ticker      = str(selected["ticker"])
    name        = str(selected["name"])
    competitors = load_competitors_portfolio().get(ticker, [])

    render_ticker_analysis(ticker, name, competitors, in_portfolio=True)
