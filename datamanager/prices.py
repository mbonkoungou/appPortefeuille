"""
Prix de marché : fetch, cache S3, conversion FX, nettoyage, détection de gaps.
Deux points d'entrée publics :
  - get_prices(ticker, start, end)          → prix d'un seul ticker (CAD)
  - get_portfolio_prices(start, end)        → matrice de prix du portefeuille (CAD)
"""
import numpy as np
import pandas as pd

from .aws_s3 import read_csv_s3, write_string_s3
from .common import PRICES_KEY
from .yf import fetch_prices

# Tickers qui ne nécessitent pas de conversion FX (déjà en CAD ou indices)
_CAD_EXEMPT = {"^GSPTSE", "^GSPC"}


# ---------------------------------------------------------------------------
# Point d'entrée public — ticker unique
# ---------------------------------------------------------------------------

def get_prices(ticker: str, start_date, end_date) -> pd.DataFrame:
    if not ticker:
        return pd.DataFrame()

    start_date = pd.Timestamp(start_date)
    end_date   = pd.Timestamp(end_date)

    df = _load_ticker_cache(ticker)
    if identify_missing(df, start_date, end_date):
        fetched = fetch_prices([ticker], start_date, end_date)
        if not fetched.empty and is_valid_price_series(fetched):
            df = merge_price_frames(df, fetched)
            df = _keep_single_column(df, ticker)
            write_string_s3(f"prices/{ticker}.csv", df.to_csv().encode("utf-8"))
        else:
            print(f"[prices] fetch invalide ou vide pour {ticker}")

    result = df.loc[start_date:end_date].copy()
    if result.empty:
        return pd.DataFrame()

    result = clean_prices(result)

    if _needs_fx(ticker):
        result = _apply_fx(result, start_date, end_date)

    return result


# ---------------------------------------------------------------------------
# Point d'entrée public — portefeuille complet
# ---------------------------------------------------------------------------

def get_portfolio_prices(start_date, end_date) -> pd.DataFrame:
    from .positions import load_positions  # import local — positions.py importe get_prices d'ici

    start_date = pd.Timestamp(start_date)
    end_date   = pd.Timestamp(end_date)

    df_all = load_all_prices()

    positions        = load_positions(end_date)
    position_tickers = positions["ticker"].dropna().unique().tolist()
    tickers          = list(set(df_all.columns.tolist()) | set(position_tickers))

    needs_fx        = any(_needs_fx(t) for t in tickers)
    tickers_to_fetch = list(tickers)
    if needs_fx and "USDCAD=X" not in tickers_to_fetch:
        tickers_to_fetch.append("USDCAD=X")

    df_view = df_all.reindex(columns=tickers_to_fetch)
    if identify_missing(df_view, start_date, end_date, is_portfolio=True):
        fetched = fetch_prices(tickers_to_fetch, start_date, end_date)
        if not fetched.empty:
            df_all = merge_price_frames(df_all, fetched)
            write_string_s3(PRICES_KEY, df_all.to_csv().encode("utf-8"))

    result = df_all.reindex(columns=tickers).loc[start_date:end_date].copy()
    if result.empty:
        return pd.DataFrame()

    result = clean_prices(result)
    result = _apply_position_mask(result)

    usd_tickers = [t for t in result.columns if _needs_fx(t)]
    if usd_tickers:
        fx = _get_fx_series(df_all, start_date, end_date)
        if fx is not None:
            result[usd_tickers] = result[usd_tickers].multiply(fx.reindex(result.index).ffill(), axis=0)

    return result


def save_price(ticker: str) -> None:
    """Fetch et persiste le prix d'un nouveau ticker dans le CSV global."""
    try:
        try:
            df_all = load_all_prices()
        except Exception:
            df_all = pd.DataFrame()

        end_date   = pd.Timestamp.today()
        start_date = end_date - pd.Timedelta(days=365)

        fetched = fetch_prices([ticker], start_date, end_date)
        if fetched.empty:
            return

        if df_all.empty:
            df_all = fetched
        else:
            if ticker not in df_all.columns:
                df_all[ticker] = np.nan
            df_all = df_all.combine_first(fetched)

        write_string_s3(PRICES_KEY, df_all.sort_index().to_csv().encode("utf-8"))

    except Exception as e:
        print(f"[prices] erreur save_price({ticker}): {e}")


# ---------------------------------------------------------------------------
# Cache S3 global
# ---------------------------------------------------------------------------

def load_all_prices() -> pd.DataFrame:
    try:
        df = read_csv_s3(PRICES_KEY)
        df.index = pd.to_datetime(df.index)
        return df
    except Exception:
        return pd.DataFrame()


def persist_all_to_s3(df: pd.DataFrame) -> None:
    write_string_s3(PRICES_KEY, df.to_csv())


# ---------------------------------------------------------------------------
# Détection de gaps
# ---------------------------------------------------------------------------

def identify_missing(
    df: pd.DataFrame,
    start,
    end,
    is_portfolio: bool = False,
) -> bool:
    if df.empty:
        return True

    if is_portfolio:
        from .positions import load_positions
        positions = load_positions().set_index("ticker")

        for ticker, pos in positions.iterrows():
            start_t = pd.Timestamp(pos["buy_date"])
            end_t   = pd.Timestamp(pos["sell_date"]) if pd.notna(pos["sell_date"]) else pd.Timestamp.today()

            if ticker not in df.columns:
                return True
            if df.index.min().date() > start_t.date():
                return True
            if df.index.max().date() < end_t.date():
                return True
            if df.loc[start_t:end_t, ticker].dropna().empty:
                return True

        return False

    start = pd.Timestamp(start)
    end   = pd.Timestamp(end)

    if df.index.min() > start or df.index.max() < end:
        return True

    window = df.loc[start:end]
    if window.empty:
        return True

    for col in window.columns:
        s = window[col]
        if s.dropna().empty or pd.isna(s.dropna().iloc[-1]):
            return True

    return False


# ---------------------------------------------------------------------------
# Nettoyage et merge
# ---------------------------------------------------------------------------

def merge_price_frames(df_old: pd.DataFrame, df_new: pd.DataFrame) -> pd.DataFrame:
    if df_old is None or df_old.empty:
        return df_new.copy()
    if df_new is None or df_new.empty:
        return df_old.copy()
    df_old, df_new = df_old.align(df_new, join="outer", axis=1)
    return df_old.combine_first(df_new).sort_index()


def clean_prices(df: pd.DataFrame) -> pd.DataFrame:
    first_valid = df.apply(lambda s: s.dropna().iloc[0] if not s.dropna().empty else np.nan)
    if df.iloc[0].isna().any():
        df.iloc[0] = df.iloc[0].fillna(first_valid)
    df = df.ffill()
    df = df[df.index.dayofweek < 5]
    return df


def is_valid_price_series(df: pd.DataFrame) -> bool:
    if df.empty:
        return False
    series = df.iloc[:, 0].dropna()
    if len(series) < 10 or series.nunique() <= 3:
        return False
    return series.pct_change().dropna().abs().sum() > 0


# ---------------------------------------------------------------------------
# Helpers privés
# ---------------------------------------------------------------------------

def _load_ticker_cache(ticker: str) -> pd.DataFrame:
    try:
        df = read_csv_s3(f"prices/{ticker}.csv")
        df.index = pd.to_datetime(df.index)
        return df.sort_index()
    except Exception:
        return pd.DataFrame()


def _keep_single_column(df: pd.DataFrame, ticker: str) -> pd.DataFrame:
    if len(df.columns) <= 1:
        return df
    if ticker in df.columns:
        return df[[ticker]]
    print(f"[prices] colonnes multiples sans match exact pour {ticker}, on prend la première")
    return df.iloc[:, [0]]


def _needs_fx(ticker: str) -> bool:
    return not ticker.endswith(".TO") and ticker not in _CAD_EXEMPT


def _get_fx_series(
    df_all: pd.DataFrame,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
) -> pd.Series | None:
    fx = df_all.get("USDCAD=X")
    if fx is None or identify_missing(fx.to_frame(), start_date, end_date):
        fetched = fetch_prices(["USDCAD=X"], start_date, end_date)
        df_all_updated = merge_price_frames(df_all, fetched)
        persist_all_to_s3(df_all_updated)
        fx = df_all_updated.get("USDCAD=X")
    return fx


def _apply_fx(result: pd.DataFrame, start_date: pd.Timestamp, end_date: pd.Timestamp) -> pd.DataFrame:
    try:
        fx = read_csv_s3("prices/USDCAD=X.csv")
        fx.index = pd.to_datetime(fx.index)
        fx = fx.sort_index()
    except Exception:
        fx = pd.DataFrame()

    if identify_missing(fx, start_date, end_date):
        fx_new = fetch_prices(["USDCAD=X"], start_date, end_date)
        fx = merge_price_frames(fx, fx_new)
        write_string_s3("prices/USDCAD=X.csv", fx.to_csv().encode("utf-8"))

    fx_series = fx.loc[start_date:end_date].reindex(result.index).ffill().squeeze()
    return result.multiply(fx_series, axis=0)


def _apply_position_mask(df: pd.DataFrame) -> pd.DataFrame:
    from .positions import load_positions
    positions = load_positions()
    positions["buy_date"]  = pd.to_datetime(positions["buy_date"]).dt.normalize()
    positions["sell_date"] = pd.to_datetime(positions["sell_date"]).dt.normalize()

    mask = pd.DataFrame(False, index=df.index, columns=df.columns)
    for _, pos in positions.iterrows():
        ticker = pos["ticker"]
        if ticker not in df.columns:
            continue
        start = pos["buy_date"]
        end   = pos["sell_date"] if not pd.isna(pos["sell_date"]) else df.index.max()
        mask.loc[start:end, ticker] = True

    return df.where(mask)
