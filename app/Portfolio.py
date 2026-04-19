import streamlit as st

from datamanager.positions import load_positions, enrich_positions_with_sectors
from datamanager.transactions import load_transactions
from datamanager.loaders import load_dividends
from datamanager.portfolio import (
    load_portfolio_returns,
    compute_period_stats,
    scale_features,
    find_best_k,
    run_kmeans,
    apply_pca,
)

from visuals.portfolio import (
    ui_inputs,
    build_sector_ticker_color_map,
    plot_sector_pie,
    plot_sector_timeseries,
    plot_transactions_table,
    plot_dividends_table,
    plot_correlation,
    plot_clusters,
    show_cluster_summary,
)


def run():
    st.title("Portfolio Analysis")

    start_date, end_date = ui_inputs()

    positions = load_positions(end_date)
    tickers   = positions["ticker"].tolist()

    prices, returns = load_portfolio_returns(tickers, start_date, end_date)
    positions       = enrich_positions_with_sectors(prices, positions)
    returns         = returns.loc[:, (returns != 0).any()]

    # Sélecteur de secteur
    sectors  = sorted(positions["secteur_base"].unique().tolist())
    selected = st.sidebar.selectbox("Secteur", ["Tous les secteurs"] + sectors, index=0)
    st.session_state["selected_sector"] = None if selected == "Tous les secteurs" else selected

    # ── 1. Allocation + timeseries ────────────────────────────────────────────
    col_left, col_right = st.columns([1, 2.5])
    with col_left:
        plot_sector_pie(positions)
    with col_right:
        plot_sector_timeseries(prices, positions)

    # ── 2. Historique transactions & dividendes ───────────────────────────────
    st.title("Transactions History")
    plot_transactions_table(load_transactions())

    st.title("Dividends History")
    plot_dividends_table(load_dividends())

    # ── 3. Matrice de corrélation ─────────────────────────────────────────────
    st.title("Correlation Matrix")
    plot_correlation(prices, positions)

    # ── 4. Clustering ─────────────────────────────────────────────────────────
    stats    = compute_period_stats(prices, returns)
    scaled   = scale_features(stats)
    best_k   = find_best_k(scaled)
    stats    = run_kmeans(stats, scaled, best_k)
    stats    = apply_pca(stats, scaled)

    st.title("Cluster View")
    st.subheader("Metrics used : Returns, Volatility, Sharpe")
    plot_clusters(stats)

    st.title("Cluster Metrics")
    show_cluster_summary(stats)
