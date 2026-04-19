"""
Calculs de portefeuille — aucune dépendance Streamlit ni Plotly.
Fonctions pures sur DataFrames : NAV, rendements, risque, alpha/beta, treemap data,
statistiques de période, clustering.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Quantity matrix & NAV
# ---------------------------------------------------------------------------

def build_quantity_matrix(px: pd.DataFrame, positions: pd.DataFrame) -> pd.DataFrame:
    """
    Construit une matrice (dates × tickers) des quantités détenues chaque jour,
    en respectant les dates d'entrée/sortie de chaque lot.
    """
    qty = pd.DataFrame(0.0, index=px.index, columns=px.columns)
    idx = pd.to_datetime(qty.index).normalize()
    qty.index = idx

    for _, row in positions.iterrows():
        ticker = row["ticker"]
        if ticker not in qty.columns:
            continue

        start = pd.to_datetime(row.get("buy_date"), errors="coerce")
        if pd.isna(start):
            continue
        start = start.normalize()

        end = (
            pd.to_datetime(row["sell_date"]).normalize()
            if pd.notna(row["sell_date"])
            else idx.max() + pd.Timedelta(days=1)
        )

        qty.loc[(idx >= start) & (idx < end), ticker] += row["quantity"]

    return qty


def compute_nav_and_values(
    px: pd.DataFrame,
    cash_balance: float,
    include_cash: bool,
    positions: pd.DataFrame,
    end_date,
) -> tuple[pd.Series, float, float, float]:
    """
    Retourne (nav, total_investments, total_value, total_delta_window).
    nav : série journalière de la valeur du portefeuille en CAD.
    """
    positions = positions.copy()

    if px is not None and not px.empty:
        last_prices = px.loc[:pd.to_datetime(end_date)].iloc[-1]
        positions["value_today"] = (
            positions["ticker"].map(last_prices).fillna(0) * positions["quantity"]
        )
    else:
        positions["value_today"] = 0.0

    qty_matrix = build_quantity_matrix(px, positions)
    nav = (px * qty_matrix).sum(axis=1)

    if include_cash:
        nav += float(cash_balance)

    nav = nav.rename("Portfolio (CAD)")

    open_pos          = positions[positions["sell_date"].isna()]
    total_investments = open_pos["value_today"].sum()
    total_value       = total_investments + float(cash_balance)

    nav_clean = nav.dropna().iloc[:-1]
    if len(nav_clean) < 2 or nav_clean.iloc[0] <= 0:
        total_delta_window = np.nan
    else:
        total_delta_window = nav_clean.iloc[-1] / nav_clean.iloc[0] - 1.0

    return nav, total_investments, total_value, total_delta_window


def compute_returns(nav: pd.Series) -> pd.Series:
    return nav.pct_change().dropna()


# ---------------------------------------------------------------------------
# Métriques de risque
# ---------------------------------------------------------------------------

def compute_risk_kpis(
    nav: pd.Series,
    rp: pd.Series,
    rf_annual: float = 0.04,
) -> tuple[float, float, float]:
    """Retourne (sharpe, max_drawdown, var_95)."""
    rf_daily = (1 + rf_annual) ** (1 / 252) - 1
    excess   = rp - rf_daily
    vol      = excess.std()
    sharpe   = np.nan if vol == 0 else (excess.mean() / vol) * np.sqrt(252)

    nav_clean    = nav.dropna()
    rolling_peak = nav_clean.cummax()
    max_drawdown = ((nav_clean - rolling_peak) / rolling_peak).min()

    var_95 = abs(rp.quantile(0.05))

    return sharpe, max_drawdown, var_95


def find_performance_indicators(
    px: pd.DataFrame,
    positions: pd.DataFrame,
    start_date,
    end_date,
) -> tuple[float, float]:
    """Retourne (delta_val_CAD, performance_pct) sur la période, vs coût moyen."""
    positions_period = positions[
        (positions["buy_date"] <= pd.to_datetime(end_date))
        & (
            positions["sell_date"].isna()
            | (positions["sell_date"] >= pd.to_datetime(start_date))
        )
    ].copy()

    last_prices = px.loc[:pd.to_datetime(end_date)].iloc[-1]
    positions_period["value_today"] = (
        positions_period["ticker"].map(last_prices).fillna(0)
        * positions_period["quantity"]
    )

    book_cost              = (positions_period["quantity"] * positions_period["avg_cost"]).sum()
    total_investments      = positions_period["value_today"].sum()
    delta_val              = total_investments - book_cost
    perf                   = delta_val / book_cost if book_cost != 0 else np.nan

    return delta_val, perf


# ---------------------------------------------------------------------------
# Alpha / Beta
# ---------------------------------------------------------------------------

def compute_portfolio_beta(
    rp: pd.Series,
    benchmark_ticker: str,
    start_date,
    end_date,
    _benchmark_prices: pd.DataFrame | None = None,
) -> float | None:
    """
    Beta du portefeuille vs benchmark via OLS.
    Retourne None si les données sont insuffisantes (< 30 pts).
    """
    import statsmodels.api as sm
    from datamanager.prices import get_prices

    if _benchmark_prices is None:
        _benchmark_prices = get_prices(benchmark_ticker, start_date, end_date)

    if _benchmark_prices.empty:
        return None

    series = _benchmark_prices.iloc[:, 0].copy()
    series.index = pd.to_datetime(series.index)
    series = series.reindex(rp.index).ffill()

    rb = series.pct_change().dropna()
    df = pd.concat([rp, rb], axis=1).dropna()

    if len(df) < 30:
        return None

    y = df.iloc[:, 0]
    X = sm.add_constant(df.iloc[:, 1])
    return float(sm.OLS(y, X).fit().params.iloc[1])


def compute_alpha_beta_for_index(
    rp: pd.Series,
    prices: pd.DataFrame,
    rf_annual: float = 0.04,
) -> tuple[float, float, str] | None:
    """
    Calcule alpha (Jensen) et beta pour un indice donné.
    Retourne (alpha, beta, alpha_label) ou None si données insuffisantes.
    """
    import statsmodels.api as sm

    rf_daily = (1 + rf_annual) ** (1 / 252) - 1

    series = prices.iloc[:, 0].copy()
    series.index = pd.to_datetime(series.index)
    series = series.reindex(rp.index).ffill()
    rb = series.pct_change().dropna()

    df = pd.concat([rp, rb], axis=1).dropna()
    if len(df) < 30:
        return None

    y = df.iloc[:, 0]
    X = sm.add_constant(df.iloc[:, 1])
    result = sm.OLS(y, X).fit()
    beta = float(result.params.iloc[1])

    N           = len(df)
    alpha_daily = (df.iloc[:, 0] - rf_daily).mean() - beta * (df.iloc[:, 1] - rf_daily).mean()

    if N >= 200:
        alpha       = (1 + alpha_daily) ** 252 - 1
        alpha_label = "ann."
    else:
        alpha       = (1 + alpha_daily) ** N - 1
        alpha_label = "period"

    return alpha, beta, alpha_label


# ---------------------------------------------------------------------------
# Données pour visualisations
# ---------------------------------------------------------------------------

def build_aligned_timeseries(
    nav: pd.Series,
    index_map: dict[str, str],
    start_date,
    end_date,
) -> pd.DataFrame:
    """
    Aligne la NAV avec les séries de prix des indices de référence.
    Retourne un DataFrame (dates × [Portfolio, index1, index2, ...]).
    """
    from datamanager.prices import get_prices

    nav = nav.copy()
    nav.index = pd.to_datetime(nav.index)
    df = pd.DataFrame({"Portfolio": nav})

    for label, ticker in index_map.items():
        prices = get_prices(ticker, start_date, end_date)
        if prices.empty:
            continue
        series = prices.iloc[:, 0].copy()
        series.index = pd.to_datetime(series.index)
        df[label] = series.reindex(df.index)

    df = df[df["Portfolio"].notna()].ffill()
    return df


def build_treemap_df(px: pd.DataFrame, positions: pd.DataFrame) -> pd.DataFrame:
    """
    Construit le DataFrame plat pour la treemap des positions.
    Colonnes : secteur_base, leaf_name, ticker, value_today, period_return, pct_portfolio.
    """
    df = (
        positions
        .groupby(["secteur_base", "leaf_name", "ticker"], dropna=False)
        .agg(value_today=("value_today", "sum"))
        .reset_index()
    )
    df = df[df["value_today"] > 0].copy()

    def _period_return(ticker):
        if ticker not in px.columns:
            return np.nan
        series = px[ticker].dropna()
        if len(series) < 2:
            return np.nan
        first, last = series.iloc[0], series.iloc[-1]
        return (last / first - 1.0) if first > 0 else np.nan

    df["period_return"] = df["ticker"].apply(_period_return)
    total = df["value_today"].sum()
    df["pct_portfolio"] = df["value_today"] / total if total > 0 else 0.0
    return df


# ---------------------------------------------------------------------------
# Prix / rendements pour Portfolio Analysis
# ---------------------------------------------------------------------------

def join_newmont(
    df: pd.DataFrame,
    start_date,
    end_date,
    transition_date=pd.Timestamp("2025-09-24"),
    old_ticker: str = "NGT.TO",
    new_ticker: str = "NEM",
) -> pd.DataFrame:
    """
    Fusionne NGT.TO et NEM sous un seul ticker NEM :
    avant transition_date → NGT.TO, à partir de → NEM.
    """
    df = df.copy()
    start_date       = pd.Timestamp(start_date)
    end_date         = pd.Timestamp(end_date)
    transition_date  = pd.Timestamp(transition_date)

    if old_ticker not in df.columns and new_ticker not in df.columns:
        return df

    if new_ticker not in df.columns:
        df[new_ticker] = np.nan

    if old_ticker in df.columns:
        df.loc[df.index < transition_date, new_ticker] = df.loc[df.index < transition_date, old_ticker]
        df = df.drop(columns=[old_ticker])

    return df.loc[start_date:end_date]


def load_portfolio_returns(
    tickers: list[str],
    start_date,
    end_date,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Retourne (prices, returns) pour le portefeuille sur la période.
    prices  : prix de clôture nettoyés
    returns : rendements journaliers (pct_change)
    """
    from datamanager.prices import get_portfolio_prices

    prices  = get_portfolio_prices(start_date, end_date)
    prices  = join_newmont(prices, start_date, end_date)
    prices  = prices.dropna(axis=1, how="all").ffill().bfill()
    returns = prices.pct_change().dropna()
    return prices, returns


def compute_period_stats(prices: pd.DataFrame, returns: pd.DataFrame) -> pd.DataFrame:
    """Retourne un DataFrame (tickers × [total_return, volatility, sharpe])."""
    total_return = prices.iloc[-1] / prices.iloc[0] - 1
    period_vol   = np.sqrt((returns ** 2).sum())
    sharpe       = total_return / period_vol.replace(0, np.nan)

    stats = pd.DataFrame({
        "total_return": total_return,
        "volatility":   period_vol,
        "sharpe":       sharpe,
    })
    return stats.replace([np.inf, -np.inf], np.nan).dropna()


# ---------------------------------------------------------------------------
# Clustering
# ---------------------------------------------------------------------------

def scale_features(stats: pd.DataFrame) -> np.ndarray:
    from sklearn.preprocessing import StandardScaler
    return StandardScaler().fit_transform(stats)


def find_best_k(scaled_features: np.ndarray, k_min: int = 2, k_max: int = 8) -> int:
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score

    k_range    = range(k_min, k_max)
    sil_scores = []
    for k in k_range:
        labels = KMeans(n_clusters=k, random_state=42, n_init=10).fit_predict(scaled_features)
        sil_scores.append(silhouette_score(scaled_features, labels))
    return k_range[sil_scores.index(max(sil_scores))]


def run_kmeans(stats: pd.DataFrame, scaled_features: np.ndarray, k: int) -> pd.DataFrame:
    from sklearn.cluster import KMeans
    stats = stats.copy()
    stats["Cluster"] = KMeans(n_clusters=k, random_state=42, n_init=10).fit_predict(scaled_features)
    return stats


def apply_pca(stats: pd.DataFrame, scaled_features: np.ndarray) -> pd.DataFrame:
    from sklearn.decomposition import PCA
    coords     = PCA(n_components=2).fit_transform(scaled_features)
    stats      = stats.copy()
    stats["x"] = coords[:, 0]
    stats["y"] = coords[:, 1]
    return stats


# ---------------------------------------------------------------------------
# Helpers simulation de portefeuille (utilisés par Form.py)
# ---------------------------------------------------------------------------

def compute_poids_actuel(
    ticker: str,
    positions_enriched: pd.DataFrame,
    px: pd.DataFrame,
) -> float | None:
    """Poids actuel d'un ticker dans le portefeuille (%)."""
    try:
        last_prices = px.iloc[-1]
        pe = positions_enriched.copy()
        pe["value_today"] = pe["ticker"].map(last_prices).fillna(0) * pe["quantity"]
        total = pe[pe["sell_date"].isna()]["value_today"].sum()
        if total == 0:
            return None
        pos = pe[(pe["ticker"] == ticker) & pe["sell_date"].isna()]
        return pos["value_today"].sum() / total * 100 if not pos.empty else None
    except Exception:
        return None


def compute_poids_cible(
    ticker: str,
    qty_to_sell: float,
    prix_vente: float,
    positions_enriched: pd.DataFrame,
    px: pd.DataFrame,
) -> float | None:
    """Poids cible d'un ticker après une vente partielle (%)."""
    try:
        last_prices = px.iloc[-1]
        sim  = positions_enriched.copy()
        sim["value_today"] = sim["ticker"].map(last_prices).fillna(0) * sim["quantity"]
        active = sim[sim["sell_date"].isna()].copy()
        mask   = active["ticker"] == ticker
        if not mask.any():
            return 0.0
        remaining_qty = max(active.loc[mask, "quantity"].iloc[0] - qty_to_sell, 0)
        active.loc[mask, "value_today"] = remaining_qty * last_prices.get(ticker, 0)
        total = active["value_today"].sum() + qty_to_sell * prix_vente
        return active.loc[mask, "value_today"].iloc[0] / total * 100 if total else 0.0
    except Exception:
        return None


def simulate_position_change(
    positions: pd.DataFrame,
    ticker: str,
    quantity: float,
    price: float,
    sector: str,
    direction: str,
) -> pd.DataFrame:
    """
    Retourne une copie simulée de positions après un achat ou une vente.
    direction : "achat" | "vente"
    """
    sim = positions.copy()
    for col in ("buy_date", "sell_date"):
        if col not in sim.columns:
            sim[col] = None

    if direction == "achat":
        new_row = pd.DataFrame([{
            "ticker":      ticker,
            "name":        ticker,
            "quantity":    quantity,
            "avg_cost":    price,
            "buy_date":    pd.Timestamp.today(),
            "sell_date":   None,
            "secteur_base": sector or "Unknown",
            "leaf_name":   ticker,
            "value_today": quantity * price,
        }])
        new_row = new_row.reindex(columns=positions.columns)
        return pd.concat([sim, new_row], ignore_index=True)
    else:
        mask = (sim["ticker"] == ticker) & (sim["sell_date"].isna())
        if not mask.any():
            return sim
        idx       = sim[mask].index[0]
        remaining = sim.loc[idx, "quantity"] - quantity
        if remaining <= 0:
            sim = sim.drop(idx).reset_index(drop=True)
        else:
            sim.loc[idx, "quantity"]    = remaining
            sim.loc[idx, "value_today"] = remaining * price
        return sim
