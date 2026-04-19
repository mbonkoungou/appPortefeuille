import streamlit as st

from datamanager.positions import load_positions
from datamanager.transactions import load_transactions
from datamanager.loaders import load_tsx_stocks
from visuals.transaction import render_transaction_list, render_transaction_form


def run():
    st.title("Transaction")

    if "show_tx_form" not in st.session_state:
        st.session_state["show_tx_form"] = False

    positions    = load_positions()
    tsx_df       = load_tsx_stocks()
    transactions = load_transactions()

    show_form = render_transaction_list(transactions)

    if show_form:
        st.divider()
        render_transaction_form(positions, tsx_df)
