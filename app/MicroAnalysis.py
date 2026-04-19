import streamlit as st

from datamanager.loaders import load_competitors, load_tsx_stocks
from datamanager.positions import load_positions
from visuals.transaction import select_tsx_stock
from visuals.analysis import render_ticker_analysis


def run():
    st.title("Analyse microéconomique — Nouveau titre TSX")

    positions = load_positions()
    tsx_df    = load_tsx_stocks()

    selected = select_tsx_stock(
        tsx_df, positions,
        title="Sélectionner un titre TSX",
        remove_portfolio_tickers=True,
    )
    if selected is None:
        return

    ticker      = str(selected["ticker"])
    name        = str(selected["name"])
    competitors = load_competitors(ticker)

    render_ticker_analysis(ticker, name, competitors, in_portfolio=False)
