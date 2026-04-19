"""
Composants visuels du Dashboard — Streamlit + Plotly uniquement.
Aucun calcul métier ici : les données arrivent déjà préparées depuis datamanager/portfolio.py.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.express as pxpress
import plotly.graph_objects as go
import streamlit as st

from datamanager.portfolio import (
    build_aligned_timeseries,
    build_treemap_df,
    compute_alpha_beta_for_index,
)
from datamanager.prices import get_prices
from visuals.common import PALETTE, SECTOR_COLOR_MAP


# ---------------------------------------------------------------------------
# Sidebar inputs
# ---------------------------------------------------------------------------

def ui_inputs() -> tuple:
    """
    Retourne (cash_balance, start_date, end_date, include_cash)
    depuis les widgets de la sidebar.
    """
    with st.sidebar:
        st.header("Inputs")

    st.sidebar.subheader("Portfolio Filters")

    cash_balance = st.sidebar.number_input(
        "Cash balance (CAD)",
        min_value=0.0,
        value=9583.90,
        step=100.0,
    )

    preset = st.sidebar.selectbox(
        "Quick range",
        ["Custom", "Last 1M", "Last 3M", "YTD", "Last 6M", "Last 12M"],
        index=4,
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

    include_cash = st.sidebar.checkbox("Include cash in time series", value=True)

    return cash_balance, start_date, end_date, include_cash


# ---------------------------------------------------------------------------
# Série temporelle NAV + benchmarks
# ---------------------------------------------------------------------------

def plot_timeseries(
    nav: pd.Series,
    index_map: dict[str, str],
    start_date,
    end_date,
    show_performance: bool,
) -> None:
    if show_performance:
        df = build_aligned_timeseries(nav, index_map, start_date, end_date)
    else:
        df = pd.DataFrame({"Portfolio": nav}).loc[start_date:end_date]

    if df.empty:
        return

    df = df.sort_index().ffill().dropna(how="all")
    if df.empty:
        return

    # Supprimer les week-ends (jours sans marché) — évite la ligne plate
    # en fin de série quand end_date tombe un samedi ou un dimanche
    df = df[df.index.dayofweek < 5]
    if df.empty:
        return

    # Normalisation base 1 puis performance relative
    df = df.divide(df.iloc[0])
    if show_performance:
        df = df - 1

    flat = df.values[~np.isnan(df.values)]
    if len(flat) == 0:
        y_min, y_max = 0.0, 1.0
    else:
        y_min, y_max = float(flat.min()), float(flat.max())
    pad = 0.005 * (y_max - y_min) if y_max > y_min else 1.0

    PRIMARY      = PALETTE["primary"]
    BENCH_COLORS = ["#F59E0B", "#2563EB"]
    fig          = go.Figure()
    bench_idx    = 0

    for col in df.columns:
        color = PRIMARY if col == "Portfolio" else BENCH_COLORS[bench_idx % len(BENCH_COLORS)]
        if col != "Portfolio":
            bench_idx += 1

        fig.add_trace(go.Scatter(
            x=df.index,
            y=df[col],
            mode="lines",
            name=col,
            hovertemplate=(
                f"<b>{col}</b><br>%{{x|%d %b %Y}}<br>"
                + ("%{y:.2%}" if show_performance else "%{y:,.2f} CAD")
                + "<extra></extra>"
            ),
            line=dict(color=color, width=3 if col == "Portfolio" else 2),
        ))

    fig.update_xaxes(
        type="date",
        rangeslider=dict(visible=False),
        rangebreaks=[dict(bounds=["sat", "mon"])],
    )
    fig.update_layout(
        height=450,
        margin=dict(l=40, r=40, t=20, b=40),
        hovermode="x unified",
        showlegend=len(df.columns) > 1,
        yaxis=dict(range=[y_min - pad, y_max + pad]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    if show_performance:
        fig.update_yaxes(tickformat=".0%")

    st.plotly_chart(
        fig,
        width="stretch",
        config={"displaylogo": False, "modeBarButtonsToRemove": ["zoomIn2d", "zoomOut2d", "autoScale2d"]},
    )


# ---------------------------------------------------------------------------
# Sunburst allocation sectorielle
# ---------------------------------------------------------------------------

def plot_sector_sunburst(positions: pd.DataFrame) -> None:
    df = (
        positions
        .groupby(["secteur_base", "leaf_name"])["value_today"]
        .sum()
        .reset_index()
    )

    fig = pxpress.sunburst(
        df,
        path=["secteur_base", "leaf_name"],
        values="value_today",
        color="secteur_base",
        color_discrete_map=SECTOR_COLOR_MAP,
    )
    fig.update_traces(
        texttemplate="%{label}<br>%{percentRoot:.2%}",
        textinfo="label+text",
        root_color="#000000",
        hovertemplate="%{label}<br>%{value:,.0f} CAD<br>Pct total: %{percentRoot:.2%}<extra></extra>",
    )
    fig.update_layout(margin=dict(t=40, l=0, r=0, b=0))
    st.plotly_chart(fig, width="stretch")


# ---------------------------------------------------------------------------
# Treemap holdings
# ---------------------------------------------------------------------------

def plot_holdings_treemap(
    px: pd.DataFrame,
    positions: pd.DataFrame,
    start_date,
    end_date,
) -> None:
    df = build_treemap_df(px, positions)
    if df.empty:
        st.info("Aucune position ouverte à afficher.")
        return

    total_value = df["value_today"].sum()
    sectors     = df["secteur_base"].unique().tolist()
    ids, labels, parents, values, colors, customdata = [], [], [], [], [], []

    for sector in sectors:
        sec_df  = df[df["secteur_base"] == sector]
        sec_val = sec_df["value_today"].sum()
        valid   = sec_df.dropna(subset=["period_return"])
        sec_ret = (
            float(np.average(valid["period_return"], weights=valid["value_today"]))
            if (not valid.empty and sec_val > 0)
            else 0.0
        )
        ids.append(f"__sec__{sector}")
        labels.append(sector)
        parents.append("")
        values.append(sec_val)
        colors.append(sec_ret)
        customdata.append([sec_val, sec_val / total_value, sec_ret])

    for _, row in df.iterrows():
        ret = row["period_return"]
        ret_safe = float(ret) if not (isinstance(ret, float) and np.isnan(ret)) else 0.0
        ids.append(row["leaf_name"])
        labels.append(row["ticker"])
        parents.append(f"__sec__{row['secteur_base']}")
        values.append(row["value_today"])
        colors.append(ret)
        customdata.append([row["value_today"], row["pct_portfolio"], ret_safe])

    valid_rets = [c for c in colors if isinstance(c, (int, float)) and not np.isnan(c)]
    abs_max    = max((abs(v) for v in valid_rets), default=0.05)
    abs_max    = max(abs_max, 0.005)

    colorscale = [
        [0.00, "#7f1d1d"], [0.25, "#b91c1c"], [0.45, "#3b1212"],
        [0.50, "#0f172a"],
        [0.55, "#0d3320"], [0.75, "#15803d"], [1.00, "#16a34a"],
    ]

    def _fmt(d):
        return d.strftime("%d %b %Y") if hasattr(d, "strftime") else str(d)

    st.markdown(
        f"<div style='font-size:0.78rem;color:#6B7280;letter-spacing:0.06em;"
        f"text-transform:uppercase;margin-bottom:4px;'>"
        f"Holdings Map &nbsp;·&nbsp; {_fmt(start_date)} → {_fmt(end_date)}</div>",
        unsafe_allow_html=True,
    )

    fig = go.Figure(go.Treemap(
        ids=ids, labels=labels, parents=parents, values=values,
        branchvalues="total",
        marker=dict(
            colors=colors, colorscale=colorscale, cmid=0,
            cmin=-abs_max, cmax=abs_max, showscale=True,
            colorbar=dict(
                title=dict(text="Return", font=dict(size=10, color="#9CA3AF")),
                tickformat=".1%", tickfont=dict(size=10, color="#9CA3AF"),
                thickness=10, len=0.8, x=1.005,
                bgcolor="rgba(0,0,0,0)", borderwidth=0,
            ),
            line=dict(width=1.5, color="#0a0a0f"),
        ),
        customdata=customdata,
        texttemplate=(
            "<b style='font-size:13px'>%{label}</b><br>"
            "<span style='font-size:11px'>%{customdata[0]:,.0f} CAD</span><br>"
            "<span style='font-size:10px;color:#9CA3AF'>%{customdata[1]:.1%} &nbsp;|&nbsp; "
            "%{customdata[2]:+.1%}</span>"
        ),
        hovertemplate=(
            "<b>%{label}</b><br>"
            "Valeur : <b>%{customdata[0]:,.0f} CAD</b><br>"
            "Allocation : %{customdata[1]:.2%}<br>"
            "Rendement : <b>%{customdata[2]:+.2%}</b><extra></extra>"
        ),
        textposition="middle center",
        textfont=dict(color="white", family="monospace"),
        pathbar=dict(visible=False),
        tiling=dict(packing="squarify", pad=2),
    ))
    fig.update_layout(
        height=460,
        margin=dict(t=4, l=0, r=55, b=0),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="monospace"),
    )
    st.plotly_chart(
        fig,
        width="stretch",
        config={"displaylogo": False, "modeBarButtonsToRemove": ["zoomIn2d", "zoomOut2d", "autoScale2d", "select2d", "lasso2d"]},
    )


# ---------------------------------------------------------------------------
# Alpha / Beta par indice
# ---------------------------------------------------------------------------

def render_alpha_beta_metrics(
    rp: pd.Series,
    index_map: dict[str, str],
    start_date,
    end_date,
) -> None:
    cols    = st.columns(len(index_map) * 2)
    col_idx = 0

    for label, ticker in index_map.items():
        prices = get_prices(ticker, start_date, end_date)
        if prices.empty:
            continue

        result = compute_alpha_beta_for_index(rp, prices)
        if result is None:
            continue

        alpha, beta, alpha_label = result
        cols[col_idx].metric(f"Alpha {label} ({alpha_label})", f"{alpha*100:.2f}%")
        cols[col_idx + 1].metric(f"Beta {label}", f"{beta:.2f}")
        col_idx += 2
