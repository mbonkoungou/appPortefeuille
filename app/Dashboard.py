import streamlit as st

from datamanager.prices import get_portfolio_prices
from datamanager.positions import load_positions, enrich_positions_with_sectors
from datamanager.portfolio import (
    compute_nav_and_values,
    compute_returns,
    compute_risk_kpis,
    find_performance_indicators,
)
from visuals.common import fmt_cur
from visuals.dashboard import (
    ui_inputs,
    plot_timeseries,
    plot_sector_sunburst,
    plot_holdings_treemap,
    render_alpha_beta_metrics,
)

INDEX_MAP = {
    "S&P 500": "^GSPC",
    "TSX":     "^GSPTSE",
}


def run():
    cash_balance, start_date, end_date, include_cash = ui_inputs()

    st.header("Portfolio Value Over Time")

    positions = load_positions()
    if positions.empty:
        st.warning("Aucune position trouvée dans le JSON.")
        return

    px = get_portfolio_prices(start_date, end_date)
    if px.empty:
        st.warning("Pas de données de prix pour la période sélectionnée.")
        return

    open_pos = enrich_positions_with_sectors(px, positions)

    nav, total_investments, total_value, total_delta_window = compute_nav_and_values(
        px, cash_balance, include_cash, positions, end_date
    )
    if nav.empty:
        st.info("Aucune donnée à afficher.")
        return

    # ── KPIs ──────────────────────────────────────────────────────────────────
    kpi1, kpi2, kpi3, kpi4 = st.columns(4)
    kpi1.metric("Securities value (CAD)", fmt_cur(total_investments))
    kpi2.metric("Cash (CAD)", fmt_cur(cash_balance))
    kpi3.metric("Total portfolio (CAD)", fmt_cur(total_value), delta=f"{total_delta_window:.2%}")

    delta_val, perf = find_performance_indicators(px, positions, start_date, end_date)
    kpi4.metric("Performance totale depuis achat", f"{perf:.2%}", delta=f"{delta_val:+.2f} CAD")

    # ── Série temporelle ──────────────────────────────────────────────────────
    show_performance = st.toggle("Show performance", value=True)
    plot_timeseries(nav, INDEX_MAP, start_date, end_date, show_performance)

    # ── Allocation + risque ───────────────────────────────────────────────────
    col_left, col_right = st.columns([1.3, 1])

    with col_left:
        plot_sector_sunburst(open_pos)

    with col_right:
        nav_clean = nav.dropna().iloc[:-1]
        rp        = compute_returns(nav_clean)

        sharpe, max_drawdown, var_95 = compute_risk_kpis(nav_clean, rp)
        st.metric("Sharpe Ratio",  f"{sharpe:.2f}")
        st.metric("Max Drawdown",  f"{max_drawdown:.2%}")
        st.metric("VaR 95%",       f"{var_95:.2%}")

        st.divider()
        render_alpha_beta_metrics(rp, INDEX_MAP, start_date, end_date)

    # ── Holdings treemap ──────────────────────────────────────────────────────
    st.divider()
    plot_holdings_treemap(px, open_pos, start_date, end_date)
