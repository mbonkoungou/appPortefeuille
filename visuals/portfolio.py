"""
Composants visuels de Portfolio Analysis — Streamlit + Plotly + Matplotlib.
Aucun calcul métier ici : les données arrivent préparées depuis datamanager/portfolio.py.
"""
from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.express as pxpress
import plotly.graph_objects as go
import seaborn as sns
import streamlit as st

from datamanager.aws_s3 import generate_presigned_url_safe
from visuals.common import SECTOR_COLOR_MAP, lighten, monochrome_palette_strong, neonize

# ---------------------------------------------------------------------------
# Style matplotlib global (appliqué à l'import du module)
# ---------------------------------------------------------------------------
sns.set_theme(style="dark")
plt.rcParams.update({
    "figure.dpi":        100,
    "figure.facecolor":  "#0E1117",
    "axes.facecolor":    "#0E1117",
    "axes.labelcolor":   "white",
    "text.color":        "white",
    "xtick.color":       "white",
    "ytick.color":       "white",
    "axes.edgecolor":    "white",
    "legend.facecolor":  "#0E1117",
    "legend.edgecolor":  "white",
    "font.family":       "sans-serif",
    "font.sans-serif":   ["Inter", "Source Sans Pro", "Arial", "DejaVu Sans"],
})


# ---------------------------------------------------------------------------
# Sidebar inputs
# ---------------------------------------------------------------------------

def ui_inputs() -> tuple:
    """Retourne (start_date, end_date) depuis les widgets de la sidebar."""
    with st.sidebar:
        st.header("Inputs")

    st.sidebar.subheader("Portfolio Filters")

    preset = st.sidebar.selectbox(
        "Quick range",
        ["Custom", "Last 1M", "Last 3M", "YTD", "Last 6M", "Last 12M"],
        index=2,
    )

    today = pd.Timestamp.today().normalize().date()
    presets = {
        "Last 1M":  pd.Timestamp.today().normalize() - pd.Timedelta(days=30),
        "Last 3M":  pd.Timestamp.today().normalize() - pd.Timedelta(days=90),
        "YTD":      pd.Timestamp(today.year, 1, 1),
        "Last 6M":  pd.Timestamp.today().normalize() - pd.Timedelta(days=182),
        "Last 12M": pd.Timestamp.today().normalize() - pd.Timedelta(days=365),
    }
    start_default = presets.get(preset, pd.Timestamp(2024, 1, 1)).date()

    start_date, end_date = st.sidebar.date_input(
        "Date range",
        value=(start_default, today),
    )
    return start_date, end_date


# ---------------------------------------------------------------------------
# Helpers couleur
# ---------------------------------------------------------------------------

@st.cache_data
def build_sector_ticker_color_map(positions: pd.DataFrame) -> dict[str, dict[str, str]]:
    out = {}
    for sector, subset in positions.groupby("secteur_base"):
        tickers    = sorted(subset["ticker"].unique())
        base_color = SECTOR_COLOR_MAP.get(sector, "#888888")
        palette    = monochrome_palette_strong(base_color, n=len(tickers))
        out[sector] = dict(zip(tickers, palette))
    return out


# ---------------------------------------------------------------------------
# Sunburst allocation sectorielle
# ---------------------------------------------------------------------------

def plot_sector_pie(positions: pd.DataFrame) -> None:
    selected_sector = st.session_state.get("selected_sector")

    if selected_sector is None:
        df = (
            positions
            .groupby(["secteur_base", "ticker"])["value_today"]
            .sum().reset_index()
        )
        fig = pxpress.sunburst(
            df, path=["secteur_base", "ticker"], values="value_today",
            color="secteur_base", color_discrete_map=SECTOR_COLOR_MAP,
        )
    else:
        df = (
            positions[positions["secteur_base"] == selected_sector]
            .groupby("ticker")["value_today"].sum().reset_index()
        )
        ticker_colors = build_sector_ticker_color_map(positions).get(selected_sector, {})
        fig = pxpress.sunburst(
            df, path=["ticker"], values="value_today",
            color="ticker", color_discrete_map=ticker_colors,
        )

    fig.update_traces(
        texttemplate="%{label}<br>%{percentRoot:.2%}",
        textinfo="label+text",
        root_color="#000000",
        hovertemplate="%{label}<br>%{value:,.0f} CAD<br>Pct total: %{percentRoot:.2%}<extra></extra>",
    )
    st.plotly_chart(fig, width="stretch")


# ---------------------------------------------------------------------------
# Série temporelle sectorielle
# ---------------------------------------------------------------------------

def plot_sector_timeseries(px: pd.DataFrame, positions: pd.DataFrame) -> None:
    selected_sector = st.session_state.get("selected_sector")

    fig      = go.Figure()
    px       = px.sort_index()
    px.index = pd.to_datetime(px.index)
    date_str = px.index.strftime("%d %b %Y")
    ticker_name_map = dict(zip(positions["ticker"], positions["name"]))
    hover   = "%{fullData.name}: %{y:.1%}<extra></extra>"

    if selected_sector is None:
        for sector, subset in positions.groupby("secteur_base"):
            valid = [t for t in subset["ticker"].tolist() if t in px.columns]
            if not valid:
                continue
            perf = px[valid].sum(axis=1)
            perf = perf / perf.iloc[0] - 1
            fig.add_trace(go.Scatter(
                x=date_str, y=perf, name=sector,
                line=dict(color=SECTOR_COLOR_MAP.get(sector, "#888888"), width=3),
                hovertemplate=hover,
            ))
    else:
        subset  = positions[positions["secteur_base"] == selected_sector]
        tickers = subset["ticker"].tolist()
        sec_px  = px[tickers].sum(axis=1)
        perf_s  = sec_px / sec_px.iloc[0] - 1
        base    = neonize(SECTOR_COLOR_MAP.get(selected_sector, "#888888"))
        glow    = lighten(base, factor=1.7)

        fig.add_trace(go.Scatter(
            x=date_str, y=perf_s, showlegend=False,
            line=dict(color=glow, width=10), opacity=0.25, hoverinfo="skip",
        ))
        fig.add_trace(go.Scatter(
            x=date_str, y=perf_s, name=selected_sector,
            line=dict(color=base, width=4), hovertemplate=hover,
        ))

        ticker_colors = build_sector_ticker_color_map(positions).get(selected_sector, {})
        for t in tickers:
            perf = px[t] / px[t].iloc[0] - 1
            fig.add_trace(go.Scatter(
                x=date_str, y=perf,
                name=f"{ticker_name_map.get(t, t)} ({t})",
                line=dict(color=ticker_colors.get(t, "#888888"), width=2),
                hovertemplate=hover,
            ))

    fig.update_layout(
        hovermode="x unified",
        yaxis_tickformat=".0%",
        height=450,
        xaxis=dict(type="category", rangeslider=dict(visible=False)),
    )
    fig.update_xaxes(tickmode="auto", nticks=10)
    st.plotly_chart(fig, width="stretch")


# ---------------------------------------------------------------------------
# Tableaux transactions et dividendes
# ---------------------------------------------------------------------------

def plot_transactions_table(transactions: pd.DataFrame) -> None:
    expected = ["Trade Date", "Name", "Ticker", "Action", "Quantity", "Price", "Security Type"]
    cols = [c for c in expected if c in transactions.columns]
    df   = transactions[cols].copy()

    if "Trade Date" in df.columns:
        df["Trade Date"] = pd.to_datetime(df["Trade Date"], errors="coerce")
        df = df.sort_values("Trade Date", ascending=False)

    df["Justification"] = df["Ticker"].apply(
        lambda t: generate_presigned_url_safe(t, ttl=600)
    ).fillna("")

    st.dataframe(
        df,
        width="stretch",
        hide_index=True,
        column_config={
            "Trade Date":    st.column_config.DateColumn("Date"),
            "Name":          st.column_config.TextColumn("Nom"),
            "Ticker":        st.column_config.TextColumn("Ticker"),
            "Action":        st.column_config.TextColumn("Action"),
            "Quantity":      st.column_config.NumberColumn("Quantité"),
            "Price":         st.column_config.NumberColumn("Prix"),
            "Security Type": st.column_config.TextColumn("Type"),
            "Justification": st.column_config.LinkColumn("Justification", display_text="Voir justification"),
        },
    )


def plot_dividends_table(dividends: pd.DataFrame) -> None:
    expected = ["Date", "Nom", "Ticker", "Montant", "Devise", "Type", "Quantité"]
    cols = [c for c in expected if c in dividends.columns]
    df   = dividends[cols].copy()

    if "Date" in df.columns:
        df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
        df = df.sort_values("Date", ascending=False)

    for col in ("Montant", "Quantité"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    st.dataframe(
        df,
        width="stretch",
        hide_index=True,
        column_config={
            "Date":     st.column_config.DateColumn("Date"),
            "Nom":      st.column_config.TextColumn("Nom"),
            "Ticker":   st.column_config.TextColumn("Ticker"),
            "Montant":  st.column_config.NumberColumn("Montant",  format="%.2f"),
            "Devise":   st.column_config.TextColumn("Devise"),
            "Type":     st.column_config.TextColumn("Type"),
            "Quantité": st.column_config.NumberColumn("Quantité", format="%.0f"),
        },
    )


# ---------------------------------------------------------------------------
# Matrice de corrélation
# ---------------------------------------------------------------------------

def plot_correlation(px: pd.DataFrame, positions: pd.DataFrame) -> None:
    selected_sector = st.session_state.get("selected_sector")

    if selected_sector is None:
        tickers = positions["ticker"].unique().tolist()
    else:
        tickers = positions[positions["secteur_base"] == selected_sector]["ticker"].unique().tolist()

    valid = [t for t in tickers if t in px.columns]
    if not valid:
        st.info("Aucun prix disponible pour ces titres.")
        return

    returns = px[valid].dropna(how="all").pct_change().dropna()
    if returns.shape[1] < 2:
        st.info("Pas assez de titres pour calculer une corrélation.")
        return

    corr   = returns.corr()
    labels = corr.columns
    vals   = corr.values.flatten()
    vals   = vals[~np.isnan(vals)]
    lim    = max(np.quantile(np.abs(vals), 0.90), 0.2)

    tick_kw = dict(xticklabels=labels, yticklabels=labels)

    if selected_sector is None:
        fig, ax = plt.subplots(figsize=(3.8, 3.2), facecolor="#0E1117")
        ax.set_facecolor("#0E1117")
        hm = sns.heatmap(corr, cmap="coolwarm", center=0, vmin=-lim, vmax=lim, ax=ax,
                         cbar_kws={"shrink": 0.5, "pad": 0.02}, **tick_kw)
        ax.tick_params(axis="x", rotation=90, labelsize=4, colors="white")
        ax.tick_params(axis="y", rotation=0,  labelsize=4, colors="white")
    else:
        n    = len(labels)
        size = np.clip(n * 0.35, 2.5, 3.8)
        fig, ax = plt.subplots(figsize=(size, size), facecolor="#0E1117")
        ax.set_facecolor("#0E1117")
        hm = sns.heatmap(corr, cmap="coolwarm", center=0, vmin=-lim, vmax=lim,
                         annot=True, fmt=".2f", annot_kws={"size": 4, "color": "black"},
                         ax=ax, cbar_kws={"shrink": 0.5, "pad": 0.02},
                         linewidths=0.3, linecolor="black", square=True, **tick_kw)
        ax.tick_params(axis="x", rotation=0, labelsize=4, colors="white")
        ax.tick_params(axis="y", rotation=0, labelsize=4, colors="white")

    hm.collections[0].colorbar.ax.tick_params(colors="white", labelsize=5)
    fig.tight_layout(pad=0.5)
    st.pyplot(fig)


# ---------------------------------------------------------------------------
# Clustering
# ---------------------------------------------------------------------------

def plot_clusters(stats: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(6, 4), facecolor="#0E1117")
    ax.set_facecolor("#0E1117")
    sns.scatterplot(data=stats, x="x", y="y", hue="Cluster",
                    palette="tab10", s=120, alpha=0.8, legend=True, ax=ax)
    for _, row in stats.iterrows():
        ax.text(row["x"], row["y"], row.name, fontsize=7,
                ha="center", va="center", color="white")
    ax.set_xlabel("PCA 1", fontsize=9)
    ax.set_ylabel("PCA 2", fontsize=9)
    ax.tick_params(labelsize=8)
    ax.legend(title="Cluster", fontsize=8, title_fontsize=9)
    fig.tight_layout()
    st.pyplot(fig)


def show_cluster_summary(stats: pd.DataFrame) -> None:
    for c in sorted(stats["Cluster"].unique()):
        subset = stats[stats["Cluster"] == c]
        st.subheader(f"Cluster {c}")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Assets",             len(subset))
        c2.metric("Return (period)",    f"{subset['total_return'].mean():.1%}")
        c3.metric("Volatility (period)", f"{subset['volatility'].mean():.1%}")
        c4.metric("Sharpe (period)",    f"{subset['sharpe'].mean():.2f}")
        st.caption(" • ".join(subset.index))
        st.divider()
