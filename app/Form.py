import streamlit as st
from datetime import date, datetime
import pandas as pd
import time as time_module

from datamanager.portfolio import (
    compute_nav_and_values,
    compute_returns,
    compute_poids_actuel,
    compute_poids_cible,
    simulate_position_change,
    compute_portfolio_beta,
)
from datamanager.positions import enrich_positions_with_sectors, load_positions
from datamanager.loaders import get_available_sectors, load_tsx_stocks
from datamanager.prices import get_portfolio_prices, get_prices
from datamanager.forms import save_form
from datamanager.aws_s3 import upload_pdf_s3, get_pdf_presigned_url
from visuals.transaction import select_tsx_stock
from visuals.form import (
    get_etf_for_sector,
    plot_sector_pie_simple,
    render_ticker_charts_achat,
    render_ticker_charts_vente,
    render_simulation_impact,
    render_form_list,
)
from app.generate_investment_pdf import generate_investment_pdf

AUTOSAVE_TTL = 35  # secondes entre deux sauvegardes S3

start_date   = pd.Timestamp.today() - pd.Timedelta(days=365)
end_date     = pd.Timestamp.today()
cash_balance = 0
include_cash = True
benchmark    = "^GSPTSE"


# ---------------------------------------------------------------------------
# Autosave helpers
# ---------------------------------------------------------------------------

def _draft_key(form_key: str | None) -> str:
    return f"draft_{form_key}" if form_key else "draft_new"


def _load_draft(form_key: str | None) -> dict:
    return st.session_state.get(_draft_key(form_key), {})


def _save_draft(form_key: str | None, data: dict) -> None:
    st.session_state[_draft_key(form_key)] = data


def _maybe_autosave_s3(form_key: str | None, ticker: str | None, data: dict) -> None:
    ts_key = f"_autosave_ts_{_draft_key(form_key)}"
    now    = time_module.time()
    if now - st.session_state.get(ts_key, 0) < AUTOSAVE_TTL or not ticker:
        return
    try:
        save_form(ticker, data, key=form_key)
        st.session_state[ts_key]          = now
        st.session_state["_autosave_msg"] = (
            f"Sauvegarde auto à {pd.Timestamp.now().strftime('%H:%M:%S')}"
        )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Helpers dict safe
# ---------------------------------------------------------------------------

def _num(d: dict, *keys, default: float = 0.0) -> float:
    val = d
    for k in keys:
        if not isinstance(val, dict):
            return default
        val = val.get(k)
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _str(d: dict, *keys, default: str = "") -> str:
    val = d
    for k in keys:
        if not isinstance(val, dict):
            return default
        val = val.get(k)
    return "" if val is None else str(val)


def _bool(d: dict, *keys, default: bool = False) -> bool:
    val = d
    for k in keys:
        if not isinstance(val, dict):
            return default
        val = val.get(k)
    return default if val is None else bool(val)


# ---------------------------------------------------------------------------
# Helpers métier locaux
# ---------------------------------------------------------------------------

def build_px_sim(px: pd.DataFrame, ticker: str) -> pd.DataFrame:
    new_prices = get_prices(ticker, start_date, end_date)
    px_sim = px.copy()
    if not new_prices.empty:
        px_sim[ticker] = new_prices.iloc[:, 0]
    return px_sim


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run():
    for key, default in [
        ("show_form",       False),
        ("loaded_form",     None),
        ("loaded_form_key", None),
        ("_figs",           {}),
    ]:
        if key not in st.session_state:
            st.session_state[key] = default

    st.title("Recommandation d'investissement")

    if not render_form_list(_draft_key):
        return

    form_key  = st.session_state.get("loaded_form_key")
    pre_saved = st.session_state.get("loaded_form") or {}
    draft     = _load_draft(form_key) or pre_saved

    col_back, col_msg = st.columns([1, 5])
    with col_back:
        if st.button("← Retour aux formulaires"):
            for k in ("show_form", "loaded_form", "loaded_form_key", "_figs",
                      "comparable_ticker", "comparable_name",
                      "_autosave_msg", "_last_direction"):
                st.session_state.pop(k, None)
            st.session_state["show_form"] = False
            st.rerun()
    with col_msg:
        if st.session_state.get("_autosave_msg"):
            st.caption(st.session_state["_autosave_msg"])

    # ---- Données de base ----
    positions = load_positions()
    tsx_df    = load_tsx_stocks()
    px        = get_portfolio_prices(start_date, end_date)
    positions_enriched = enrich_positions_with_sectors(px, positions)
    last_prices = px.iloc[-1]
    positions_enriched["value_today"] = (
        positions_enriched["ticker"].map(last_prices).fillna(0)
        * positions_enriched["quantity"]
    )

    # =========================================================================
    # SECTION 1 — Titre & direction
    # =========================================================================
    with st.container(border=True):
        st.markdown("#### Titre & type de transaction")

        pre_tx_type   = _str(draft, "transaction", "type", default="Achat")
        pre_direction = "vente" if pre_tx_type in ("Vente", "Réduction") else "achat"

        direction = st.radio(
            "Direction",
            options=["achat", "vente"],
            index=0 if pre_direction == "achat" else 1,
            format_func=lambda x: "Achat / Renforcement" if x == "achat" else "Vente / Réduction",
            horizontal=True,
            key="sim_direction",
        )

        last_direction = st.session_state.get("_last_direction")
        if last_direction is not None and last_direction != direction:
            st.session_state.pop("comparable_ticker", None)
            st.session_state.pop("comparable_name", None)
        st.session_state["_last_direction"] = direction

        pre_ticker = _str(draft, "societe", "ticker") or None

        if direction == "achat":
            selected_stock = select_tsx_stock(
                tsx_df, positions, title="Titre à acheter",
                pre_selected_ticker=pre_ticker, remove_portfolio_tickers=False,
            )
        else:
            active_pos = positions_enriched[positions_enriched["sell_date"].isna()].copy()
            if active_pos.empty:
                st.warning("Aucune position active à vendre.")
                selected_stock = None
            else:
                active_pos["_label"] = active_pos["ticker"] + " — " + active_pos["name"]
                options     = active_pos["_label"].tolist()
                default_idx = None
                if pre_ticker:
                    matches     = [i for i, o in enumerate(options) if o.startswith(pre_ticker)]
                    default_idx = matches[0] if matches else None
                selected_label = st.selectbox(
                    "Titre à vendre / réduire", options=options,
                    index=default_idx, placeholder="Rechercher...", key="sim_sell_ticker",
                )
                selected_stock = (
                    active_pos[active_pos["_label"] == selected_label].iloc[0]
                    if selected_label else None
                )

    ticker      = selected_stock["ticker"] if selected_stock is not None else None
    nom_societe = selected_stock["name"]   if selected_stock is not None else None

    # =========================================================================
    # SECTION 2 — Paramètres de simulation
    # =========================================================================
    with st.container(border=True):
        st.markdown("#### Paramètres de simulation")

        col1, col2, col3 = st.columns(3)
        with col1:
            quantite = st.number_input(
                "Quantité à acheter" if direction == "achat" else "Quantité à vendre",
                min_value=0.0,
                value=_num(draft, "transaction", "quantite"),
                key="sim_quantite",
            )
        with col2:
            prix = st.number_input(
                "Prix d'achat" if direction == "achat" else "Prix de vente",
                min_value=0.0,
                value=_num(draft, "transaction",
                           "prix_vente" if direction == "vente" else "prix"),
                key="sim_prix",
            )
        with col3:
            sectors     = get_available_sectors(positions_enriched)
            pre_secteur = _str(draft, "societe", "secteur") or None
            if direction == "vente" and ticker is not None:
                mask_s = (
                    (positions_enriched["ticker"] == ticker)
                    & positions_enriched["sell_date"].isna()
                )
                if mask_s.any():
                    auto_sec = positions_enriched.loc[mask_s, "secteur_base"].iloc[0]
                    if auto_sec and auto_sec in sectors:
                        pre_secteur = auto_sec
            default_sector_idx = sectors.index(pre_secteur) if pre_secteur in sectors else 0
            secteur = st.selectbox(
                "Secteur", options=sectors, index=default_sector_idx, key="sim_secteur",
            )

        etf_info   = get_etf_for_sector(secteur) if secteur else None
        etf_ticker = etf_info["ticker"] if etf_info else None
        etf_name   = etf_info["name"]   if etf_info else None
        if etf_ticker:
            st.caption(f"ETF de référence pour **{secteur}** : {etf_name} ({etf_ticker})")

        pre_comp           = draft.get("comparables", {}) if isinstance(draft.get("comparables"), dict) else {}
        pre_comp_ca_ticker = pre_comp.get("tsx") if direction == "achat" else None
        pre_comp_us        = pre_comp.get("us", "") if direction == "achat" else ""

        if direction == "achat":
            st.markdown("**Comparable**")
            st.caption("Remplir un seul des deux champs selon le type de titre.")
            col1, col2 = st.columns(2)
            with col1:
                st.markdown("Titre canadien (TSX)")
                comparable_ca = select_tsx_stock(
                    tsx_df, positions, "Titre comparable TSX",
                    pre_selected_ticker=pre_comp_ca_ticker, remove_portfolio_tickers=False,
                )
            with col2:
                st.markdown("Titre américain (US)")
                comparable_us = st.text_input(
                    "Ticker US", value=pre_comp_us, key="sim_comparable_us",
                )
        else:
            comparable_ca = None
            comparable_us = ""

        if direction == "vente" and ticker is not None:
            st.markdown("#### Transaction")
            pre_tx_type_vente = _str(draft, "transaction", "type", default="Vente")
            type_transaction_vente = st.radio(
                "Type", options=["Vente", "Réduction"], horizontal=True,
                index=0 if pre_tx_type_vente != "Réduction" else 1,
                key="sim_type_transaction",
            )
            mask_pos = (
                (positions_enriched["ticker"] == ticker)
                & positions_enriched["sell_date"].isna()
            )
            avg_cost = (
                float(positions_enriched.loc[mask_pos, "avg_cost"].iloc[0])
                if mask_pos.any() else None
            )
            rendement_pct = pnl = total_vente = None
            if avg_cost and avg_cost > 0 and prix > 0 and quantite > 0:
                rendement_pct = (prix - avg_cost) / avg_cost * 100
                pnl           = (prix - avg_cost) * quantite
                total_vente   = prix * quantite
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("Rendement (%)",     f"{rendement_pct:.2f}%" if rendement_pct is not None else "—")
            with col2:
                st.metric("Rendement réel ($)", f"{pnl:,.2f} $"        if pnl           is not None else "—")
            with col3:
                st.metric("Total vendu ($)",   f"{total_vente:,.2f} $" if total_vente   is not None else "—")
        else:
            type_transaction_vente = "Vente"
            avg_cost = rendement_pct = pnl = total_vente = None

    # ---- Résolution comparable ----
    if direction == "achat":
        if "comparable_ticker" not in st.session_state:
            st.session_state["comparable_ticker"] = pre_comp_ca_ticker or (pre_comp_us or None)
            st.session_state["comparable_name"]   = pre_comp_ca_ticker or (pre_comp_us or None)
        _comp_ticker = (comparable_us or None) if comparable_us else (
            comparable_ca["ticker"] if comparable_ca is not None else None
        )
        _comp_name = comparable_us if comparable_us else (
            comparable_ca.get("name", comparable_ca["ticker"]) if comparable_ca is not None else None
        )
        if _comp_ticker != st.session_state.get("comparable_ticker"):
            st.session_state["comparable_ticker"] = _comp_ticker
            st.session_state["comparable_name"]   = _comp_name
            st.rerun()
    else:
        st.session_state["comparable_ticker"] = None
        st.session_state["comparable_name"]   = None
        _comp_ticker = _comp_name = None

    comparable_ticker = st.session_state.get("comparable_ticker")
    comparable_name   = st.session_state.get("comparable_name")

    # =========================================================================
    # SECTION 3 — Graphiques
    # =========================================================================
    with st.container(border=True):
        st.markdown("#### Graphiques du titre")
        if selected_stock is not None:
            if direction == "achat":
                fig_price, pe_data = render_ticker_charts_achat(
                    ticker, nom_societe, comparable_ticker, comparable_name, etf_ticker, etf_name,
                )
            else:
                fig_price, pe_data = render_ticker_charts_vente(
                    ticker, nom_societe, etf_ticker, etf_name,
                )
            st.session_state["_figs"]["price"]   = fig_price
            st.session_state["_figs"]["pe_data"] = pe_data
        else:
            st.info("Sélectionne un titre pour voir les graphiques.")

    # =========================================================================
    # SECTION 4 — Informations générales
    # =========================================================================
    with st.container(border=True):
        st.markdown("#### Informations générales")
        col1, col2 = st.columns(2)
        with col1:
            analyste = st.text_input("Analyste", value=_str(draft, "analyste"), key="f_analyste")
        with col2:
            pre_date   = _str(draft, "date") or None
            date_value = date.fromisoformat(pre_date) if pre_date else date.today()
            date_reco  = st.date_input("Date de recommandation", value=date_value, key="f_date_reco")

        cap_options    = ["Small Cap", "Mid Cap", "Large Cap"]
        pre_cap        = _str(draft, "societe", "capitalisation", default="Small Cap")
        cap_idx        = cap_options.index(pre_cap) if pre_cap in cap_options else 0
        capitalisation = st.selectbox("Capitalisation", cap_options, index=cap_idx, key="f_capitalisation")

        if direction == "vente":
            st.markdown("**Capitalisation boursière**")
            col_val, col_unit = st.columns([3, 1])
            with col_val:
                market_cap_val = st.number_input(
                    "Valeur", min_value=0.0,
                    value=_num(draft, "societe", "market_cap_val"),
                    key="f_market_cap_val", label_visibility="collapsed",
                )
            with col_unit:
                unit_options    = ["M$", "G$", "T$"]
                pre_unit        = _str(draft, "societe", "market_cap_unit", default="G$")
                unit_idx        = unit_options.index(pre_unit) if pre_unit in unit_options else 1
                market_cap_unit = st.selectbox(
                    "Unité", options=unit_options, index=unit_idx,
                    key="f_market_cap_unit", label_visibility="collapsed",
                )
            poids_actuel = compute_poids_actuel(ticker, positions_enriched, px) if ticker else None
            if poids_actuel is not None:
                st.caption(f"Poids actuel dans le portefeuille : **{poids_actuel:.2f}%**")
        else:
            market_cap_val = market_cap_unit = None

    # =========================================================================
    # SECTION 5 — Fit thèse + description (achat)
    # =========================================================================
    if direction == "achat":
        with st.container(border=True):
            st.markdown("#### Fit avec la thèse d'investissement")
            pre_fit = draft.get("fit_these", {}) if isinstance(draft.get("fit_these"), dict) else {}
            col1, col2, col3 = st.columns(3)
            with col1:
                siege_canada = st.checkbox("Siège social Canada", value=_bool(pre_fit, "siege_canada"), key="f_siege_canada")
            with col2:
                esg = st.checkbox("ESG", value=_bool(pre_fit, "esg"), key="f_esg")
            with col3:
                instrument_eligible = st.checkbox("Instrument éligible", value=_bool(pre_fit, "instrument_eligible"), key="f_instrument")

        with st.container(border=True):
            st.markdown("#### Description de l'entreprise")
            description = st.text_area(
                "Description", value=_str(draft, "description"),
                height=150, key="f_description", label_visibility="collapsed",
            )
    else:
        siege_canada = esg = instrument_eligible = False
        description  = ""

    # =========================================================================
    # SECTION 6 — Source des fonds (achat)
    # =========================================================================
    if direction == "achat":
        with st.container(border=True):
            st.markdown("#### Transaction")
            tx_label_options = ["Achat", "Renforcement"]
            pre_tx_achat     = _str(draft, "transaction", "type", default="Achat")
            tx_idx           = tx_label_options.index(pre_tx_achat) if pre_tx_achat in tx_label_options else 0
            type_transaction = st.radio(
                "Type de transaction", options=tx_label_options, index=tx_idx,
                horizontal=True, key="f_type_transaction",
            )
            st.markdown("**Source des fonds**")
            col1, col2 = st.columns(2)
            with col1:
                montant_cash = st.number_input(
                    "Cash (CAD)", min_value=0.0,
                    value=_num(draft, "transaction", "montant_cash"),
                    key="f_montant_cash",
                )
            with col2:
                montant_etf = st.number_input(
                    "ETF (CAD)", min_value=0.0,
                    value=_num(draft, "transaction", "montant_etf"),
                    key="f_montant_etf",
                )
    else:
        type_transaction = type_transaction_vente
        montant_cash     = 0.0
        montant_etf      = 0.0

    # =========================================================================
    # SECTION 7 — Chiffres importants
    # =========================================================================
    with st.container(border=True):
        st.markdown("#### Chiffres importants")
        metrics_list = ["ROIC", "ND/EBITDA", "FCF Conv.", "Marge EBITDA", "CAGR Rev.", "Div. Yield"]
        pre_metrics  = draft.get("chiffres_importants", {}) if isinstance(draft.get("chiffres_importants"), dict) else {}

        st.markdown("""
        <style>
        .metric-cell { width:100%; text-align:center; padding:6px 0;
            border-left:2px solid rgba(255,255,255,0.15);
            font-family:monospace; font-size:14px; }
        .metric-header { text-align:center; font-weight:600; margin-bottom:6px; }
        </style>""", unsafe_allow_html=True)

        def render_cell(v):
            return f'<div class="metric-cell">{v}</div>'

        cols = st.columns(len(metrics_list) + 1)
        cols[0].markdown("")
        for i, m in enumerate(metrics_list):
            cols[i + 1].markdown(f'<div class="metric-header">{m}</div>', unsafe_allow_html=True)

        cols = st.columns(len(metrics_list) + 1)
        cols[0].markdown("**Données**")
        user_metrics = {}
        for i, m in enumerate(metrics_list):
            user_metrics[m] = cols[i + 1].text_input(
                m, value=pre_metrics.get(m, ""),
                key=f"f_metric_{m}", label_visibility="collapsed",
            )

        if direction == "achat":
            cols = st.columns(len(metrics_list) + 1)
            cols[0].markdown("**Value**")
            for i, v in enumerate(["> 8%", "< 3.5x", "> 90%", "> 15%", "0–5%", "> 3.5%"]):
                cols[i + 1].markdown(render_cell(v), unsafe_allow_html=True)
            cols = st.columns(len(metrics_list) + 1)
            cols[0].markdown("**Quality**")
            for i, v in enumerate(["> 15%", "< 2.0x", "> 75%", "> 20%", "5–12%", "> 1.5%"]):
                cols[i + 1].markdown(render_cell(v), unsafe_allow_html=True)
            cols = st.columns(len(metrics_list) + 1)
            cols[0].markdown("**Growth**")
            for i, v in enumerate(["> 12%", "< 2.5x", "> 50%", "> 10%", "> 15%", "N/A"]):
                cols[i + 1].markdown(render_cell(v), unsafe_allow_html=True)

    # =========================================================================
    # SECTION 8 — Thèse / Raison de la vente
    # =========================================================================
    if direction == "achat":
        with st.container(border=True):
            pre_these = draft.get("these", {}) if isinstance(draft.get("these"), dict) else {}
            st.markdown("#### Thèse d'investissement")
            moteurs     = st.text_area("Moteurs",     value=_str(pre_these, "moteurs"),     height=120, key="f_moteurs")
            catalyseurs = st.text_area("Catalyseurs", value=_str(pre_these, "catalyseurs"), height=120, key="f_catalyseurs")
            risques     = st.text_area("Risques",     value=_str(pre_these, "risques"),     height=120, key="f_risques")
        raison_vente = {}
        justification_vente = analyse_risques_vente = ""
    else:
        moteurs = catalyseurs = risques = ""
        with st.container(border=True):
            pre_raison = draft.get("raison_vente", {}) if isinstance(draft.get("raison_vente"), dict) else {}
            st.markdown("#### Raison de la vente")
            st.markdown("**Motif de la vente**")
            m_tr  = st.checkbox("These realisee (Decrite dans la fiche de recommandation d'investissement)",            value=_bool(pre_raison, "these_realisee"),   key="f_motif_tr")
            m_tb  = st.checkbox("These brisee (Decrite dans la fiche de recommandation d'investissement)",              value=_bool(pre_raison, "these_brisee"),     key="f_motif_tb")
            m_det = st.checkbox("Deterioration fondamentale (Comparaison des metriques ROIC, ND/EBITDA, marge EBITDA)", value=_bool(pre_raison, "deterioration"),    key="f_motif_det")
            m_val = st.checkbox("Valorisation excessive (Comparaison des P/E: historique, actuel, sectoriel)",          value=_bool(pre_raison, "valorisation"),     key="f_motif_val")
            m_mo  = st.checkbox("Meilleure opportunite ailleurs",                                                       value=_bool(pre_raison, "meilleure_opport"), key="f_motif_mo")
            raison_vente = {
                "these_realisee": m_tr, "these_brisee": m_tb,
                "deterioration":  m_det, "valorisation": m_val, "meilleure_opport": m_mo,
            }
            justification_vente = st.text_area(
                "Justification du motif", value=_str(draft, "justification_vente"),
                height=120, key="f_justification",
            )
        with st.container(border=True):
            st.markdown("#### Analyse des risques de conserver cette position")
            analyse_risques_vente = st.text_area(
                "Analyse", value=_str(draft, "analyse_risques_vente"),
                height=120, key="f_analyse_risques", label_visibility="collapsed",
            )

    # =========================================================================
    # SECTION 9 — Fit portefeuille / Impacts
    # =========================================================================
    if direction == "achat":
        with st.container(border=True):
            pre_fit_port = draft.get("fit_portefeuille", {}) if isinstance(draft.get("fit_portefeuille"), dict) else {}
            st.markdown("#### Fit portefeuille")
            beta_ok    = st.checkbox("β portefeuille 0.85–1.10",   value=_bool(pre_fit_port, "beta_range_ok"),         key="f_beta_ok")
            secteur_ok = st.checkbox("Écart sectoriel < ±3%",      value=_bool(pre_fit_port, "secteur_ok"),            key="f_secteur_ok")
            actions_ok = st.checkbox("Allocation actions 50–100%", value=_bool(pre_fit_port, "allocation_actions_ok"), key="f_actions_ok")
            etf_ok     = st.checkbox("Allocation FNB 0–50%",       value=_bool(pre_fit_port, "allocation_etf_ok"),     key="f_etf_ok")
        impact_beta_txt = impact_diversif_txt = impact_sectoriel_txt = ""
    else:
        beta_ok = secteur_ok = actions_ok = etf_ok = False
        with st.container(border=True):
            pre_impact = draft.get("impact_portefeuille", {}) if isinstance(draft.get("impact_portefeuille"), dict) else {}
            st.markdown("#### Impacts sur le portefeuille")
            st.markdown("**Beta portefeuille**")
            impact_beta_txt = st.text_area(
                "Beta", value=_str(pre_impact, "beta"),
                height=80, key="f_impact_beta", label_visibility="collapsed",
            )
            st.markdown("**Diversification**")
            impact_diversif_txt = st.text_area(
                "Diversification", value=_str(pre_impact, "diversification"),
                height=80, key="f_impact_diversif", label_visibility="collapsed",
            )
            st.markdown("**Allocation sectorielle**")
            impact_sectoriel_txt = st.text_area(
                "Sectoriel", value=_str(pre_impact, "sectoriel"),
                height=80, key="f_impact_sectoriel", label_visibility="collapsed",
            )

    # =========================================================================
    # SECTION 10 — Sortie / Plan de sortie
    # =========================================================================
    if direction == "achat":
        with st.container(border=True):
            pre_sortie = draft.get("sortie", {}) if isinstance(draft.get("sortie"), dict) else {}
            st.markdown("#### Sortie")
            col1, col2 = st.columns(2)
            with col1:
                cible_prix = st.number_input(
                    "Cible de prix", min_value=0.0,
                    value=_num(pre_sortie, "cible_prix"), key="f_cible_prix",
                )
            with col2:
                horizon_options = ["3 ans", "4 ans", "5 ans"]
                pre_horizon     = _str(pre_sortie, "horizon", default="3 ans")
                horizon_idx     = horizon_options.index(pre_horizon) if pre_horizon in horizon_options else 0
                horizon         = st.selectbox("Horizon", horizon_options, index=horizon_idx, key="f_horizon")
            bris_these = st.text_area("Bris de thèse", value=_str(pre_sortie, "bris_these"), key="f_bris_these")
        plan_sortie_type  = {}
        plan_sortie_descr = ""
    else:
        cible_prix = 0.0
        horizon    = "3 ans"
        bris_these = ""
        with st.container(border=True):
            pre_plan = draft.get("plan_sortie", {}) if isinstance(draft.get("plan_sortie"), dict) else {}
            st.markdown("#### Plan de sortie")
            st.markdown("**Type de vente**")
            vente_immediate      = st.checkbox("Vente immediate",      value=_bool(pre_plan, "immediate"),      key="f_vente_imm")
            vente_graduelle      = st.checkbox("Vente graduelle",      value=_bool(pre_plan, "graduelle"),      key="f_vente_grad")
            vente_conditionnelle = st.checkbox("Vente conditionnelle", value=_bool(pre_plan, "conditionnelle"), key="f_vente_cond")
            plan_sortie_type  = {"immediate": vente_immediate, "graduelle": vente_graduelle, "conditionnelle": vente_conditionnelle}
            plan_sortie_descr = st.text_area(
                "Description du plan propose", value=_str(pre_plan, "description"),
                height=120, key="f_plan_descr",
            )

    # =========================================================================
    # SECTION 11 — Commentaires
    # =========================================================================
    with st.container(border=True):
        st.markdown("#### Commentaires / Exceptions / Justifications")
        commentaires = st.text_area(
            "Commentaires", value=_str(draft, "commentaires"),
            key="f_commentaires", label_visibility="collapsed",
        )

    # =========================================================================
    # Payload
    # =========================================================================
    poids_actuel_val = compute_poids_actuel(ticker, positions_enriched, px) if ticker else None
    poids_cible_val  = (
        compute_poids_cible(ticker, quantite, prix, positions_enriched, px)
        if direction == "vente" and quantite > 0 and prix > 0 and ticker
        else None
    )

    data = {
        "analyste":  analyste,
        "date":      str(date_reco),
        "direction": direction,
        "societe": {
            "nom": nom_societe, "ticker": ticker,
            "capitalisation": capitalisation, "secteur": secteur,
            "market_cap_val": market_cap_val, "market_cap_unit": market_cap_unit,
            "poids_actuel": poids_actuel_val, "poids_cible": poids_cible_val,
        },
        "fit_these": {
            "siege_canada": siege_canada, "esg": esg, "instrument_eligible": instrument_eligible,
        },
        "description": description,
        "transaction": {
            "type": type_transaction, "quantite": quantite,
            "prix": prix,
            "prix_vente":    prix    if direction == "vente" else None,
            "prix_achat":    avg_cost,
            "rendement_pct": rendement_pct,
            "total":         total_vente,
            "pnl":           pnl,
            "montant_cash":  montant_cash,
            "montant_etf":   montant_etf,
        },
        "chiffres_importants": user_metrics,
        "these": {"moteurs": moteurs, "catalyseurs": catalyseurs, "risques": risques},
        "raison_vente": raison_vente,
        "justification_vente":   justification_vente,
        "analyse_risques_vente": analyse_risques_vente,
        "impact_portefeuille": {
            "beta": impact_beta_txt, "diversification": impact_diversif_txt, "sectoriel": impact_sectoriel_txt,
        },
        "plan_sortie": {**plan_sortie_type, "description": plan_sortie_descr} if direction == "vente" else {},
        "comparables": {
            "type":   "US" if comparable_us else ("Canada" if comparable_ca is not None else None),
            "ticker": comparable_us if comparable_us else (comparable_ca["ticker"] if comparable_ca is not None else None),
            "tsx":    comparable_ca["ticker"] if comparable_ca is not None else None,
            "us":     comparable_us, "etf": etf_ticker, "etf_name": etf_name,
        },
        "fit_portefeuille": {
            "beta_range_ok": beta_ok, "secteur_ok": secteur_ok,
            "allocation_actions_ok": actions_ok, "allocation_etf_ok": etf_ok,
        },
        "sortie": {"cible_prix": cible_prix, "horizon": horizon, "bris_these": bris_these, "beta_post": st.session_state.get("beta_post_sim")},
        "commentaires": commentaires,
    }

    # Autosave
    _save_draft(form_key, data)
    if ticker:
        _maybe_autosave_s3(form_key, ticker, data)

    # =========================================================================
    # Boutons d'action
    # =========================================================================
    col_save, col_pdf = st.columns([2, 2])

    with col_save:
        if st.button("Soumettre et sauvegarder", use_container_width=True, type="primary"):
            if selected_stock is None:
                st.error("Sélectionne un titre.")
            else:
                try:
                    saved_key = save_form(ticker, data, key=form_key)
                    if form_key is None:
                        st.session_state["loaded_form_key"] = saved_key
                        form_key = saved_key
                    st.session_state[f"_autosave_ts_{_draft_key(form_key)}"] = time_module.time()
                    st.success("Formulaire sauvegardé.")
                except Exception as e:
                    st.error(f"Erreur sauvegarde : {e}")

    with col_pdf:
        if st.button("Générer le PDF", use_container_width=True):
            if selected_stock is None:
                st.error("Sélectionne un titre.")
            else:
                with st.spinner("Génération du PDF..."):
                    try:
                        figs    = st.session_state.get("_figs", {})
                        pdf_buf = generate_investment_pdf(data, figs)
                        pdf_key = upload_pdf_s3(pdf_buf, ticker)
                        pdf_url = get_pdf_presigned_url(pdf_key, ttl=3600)
                        st.success("PDF généré.")
                        st.markdown(
                            f'**[Télécharger le PDF]({pdf_url})**  '
                            f'<span style="font-size:12px;color:gray;">(lien valide 1h)</span>',
                            unsafe_allow_html=True,
                        )
                    except Exception as e:
                        st.error(f"Erreur PDF : {e}")

    # =========================================================================
    # Simulation live
    # =========================================================================
    if selected_stock is not None and quantite > 0 and secteur and prix > 0:
        simulated_positions = simulate_position_change(
            positions_enriched, ticker, quantite, prix, secteur, direction,
        )
        simulated_positions_nav = simulate_position_change(
            positions, ticker, quantite, prix, secteur, direction,
        )
        px_sim    = build_px_sim(px, ticker)
        nav, *_   = compute_nav_and_values(px_sim, cash_balance, include_cash, simulated_positions_nav, datetime.today())
        rp_sim    = compute_returns(nav)
        beta_live = compute_portfolio_beta(rp_sim, benchmark, start_date, end_date)
        st.session_state["beta_post_sim"] = beta_live

        fig_sector_current, fig_sector_post = render_simulation_impact(
            positions_enriched, simulated_positions, secteur, beta_live,
        )
        st.session_state["_figs"]["sector_current"] = fig_sector_current
        st.session_state["_figs"]["sector_post"]    = fig_sector_post
    else:
        st.session_state.pop("beta_post_sim", None)
