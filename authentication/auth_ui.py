"""
Gestion de l'authentification Cognito dans Streamlit.
Orchestration du flux OAuth et rendu de la page de login.
La logique OAuth pure est dans authentication.cognito.
"""
import streamlit as st
from authentication.cognito import exchange_code_for_token, decode_token, build_login_url


def require_authentication() -> None:
    """
    Vérifie l'authentification et stoppe l'exécution si l'utilisateur
    n'est pas connecté (affiche la page de login à la place).
    À appeler en tout début de streamlit_app.py.
    """
    cfg = st.secrets["cognito"]

    if "authenticated" not in st.session_state:
        st.session_state.authenticated = False

    # ── 1. Callback OAuth : échange du code contre les tokens ────────────────
    code = st.query_params.get("code")
    if isinstance(code, list):
        code = code[0]

    if code and not st.session_state.get("oauth_done"):
        st.session_state.oauth_done = True

        tokens = exchange_code_for_token(code, cfg)
        if tokens is None:
            st.error("Erreur lors de l'échange du code OAuth.")
            st.stop()

        id_token = tokens.get("id_token")
        if not id_token:
            st.stop()

        decoded = decode_token(id_token)
        st.session_state.user          = decoded
        st.session_state.roles         = decoded.get("cognito:groups", [])
        st.session_state.authenticated = True

        st.query_params.clear()
        st.query_params["auth"] = id_token
        st.rerun()

    # ── 2. Token persisté en query param (survit aux rerenders) ─────────────
    token = st.query_params.get("auth")
    if isinstance(token, list):
        token = token[0]

    if token and not st.session_state.authenticated:
        try:
            decoded = decode_token(token)
            st.session_state.user          = decoded
            st.session_state.roles         = decoded.get("cognito:groups", [])
            st.session_state.authenticated = True
        except Exception:
            st.query_params.clear()

    # ── 3. Non authentifié : afficher la page de login ───────────────────────
    if not st.session_state.authenticated:
        _render_login_page(build_login_url(cfg))
        st.stop()


def _render_login_page(login_url: str) -> None:
    """Rendu de la page de login (Cognito Hosted UI)."""
    st.set_page_config(layout="centered")
    st.markdown("<div style='height: 10vh'></div>", unsafe_allow_html=True)

    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown(
            "<div style='font-size:3.2rem;font-weight:700;text-align:center;'>Polyfinances</div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            "<div style='font-size:1.8rem;font-weight:400;text-align:center;'>Pôle Investissement</div>",
            unsafe_allow_html=True,
        )
        st.markdown("<div style='height:2rem'></div>", unsafe_allow_html=True)
        st.markdown(
            "<div style='font-size:1.2rem;text-align:center;'>"
            "Outil quantitatif d'analyse financière destiné à "
            "l'exploration macro, micro et aux stratégies d'investissement."
            "</div>",
            unsafe_allow_html=True,
        )
        st.markdown("<div style='height:3rem'></div>", unsafe_allow_html=True)
        st.markdown(
            "<div style='font-size:1.6rem;font-weight:600;text-align:center;'>"
            "Authentification requise</div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            "<div style='font-size:1.1rem;text-align:center;'>"
            "Connectez-vous pour accéder au dashboard."
            "</div>",
            unsafe_allow_html=True,
        )
        st.markdown("<div style='height:1.5rem'></div>", unsafe_allow_html=True)
        st.link_button("Se connecter", login_url, width="stretch")
