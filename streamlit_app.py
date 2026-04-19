import streamlit as st
from app import Dashboard, Form, Portfolio, MacroAnalysis, MicroAnalysis, Simulations, TechnicalAnalysis, QuantAnalysis, HoldingAnalysis, Transaction
from visuals.common import sidebar_common, logout_button
from datamanager.aws_s3 import *
import pathlib
from authentication.auth_ui import require_authentication
import os

if "page" not in st.session_state:
    st.session_state.page = "Dashboard"

if "nav_control" not in st.session_state:
    st.session_state.nav_control = st.session_state.page

IS_DEV = os.getenv("STREAMLIT_ENV", "prod") == "dev"

if not IS_DEV:
    require_authentication()

if "roles" in st.session_state and "admin" not in st.session_state.roles:
    st.write("Votre compte n'a pas été validé et vous n'avez pas accès au dashboard, veuillez envoyer une demande au pôle investissement pour recevoir l'accès.")
    st.stop()

st.set_page_config(page_title="Polyfinances Dashboard", layout="wide")

def load_css(file_path):
    with open(file_path) as f:
        st.html(f"<style>{f.read()}</style>")
    
css_path = pathlib.Path("assets/styles.css")
load_css(css_path)

pages = {
    "Dashboard": Dashboard.run,
    "Micro Analysis": MicroAnalysis.run,
    "Portfolio Analysis": Portfolio.run,
    "Holding Analysis": HoldingAnalysis.run,
    "Forms": Form.run,
    "Transactions": Transaction.run,
    "Portfolio Simulations": Simulations.run,
}

nav_items = list(pages.keys())

selection = st.segmented_control(
    "Navigation",
    options=nav_items,
    key="nav_control",
    label_visibility="collapsed",
)

logout_button()

# Logic
if selection is None or selection not in nav_items:
    selection = st.session_state.page

if selection != st.session_state.page:
    st.session_state.page = selection


# Sidebar
sidebar_common()

# Page rendering
pages[st.session_state.page]()

