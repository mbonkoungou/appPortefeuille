"""
Loaders S3 simples — lecture brute sans logique métier.
Chaque fonction charge un fichier S3 et retourne les données brutes.
"""
import json

import pandas as pd

from .aws_s3 import read_csv_s3, read_json_s3
from .common import COMPETITORS_KEY, DIVIDENDS_KEY, ETF_KEY, SECTORS_KEY, TSX_TICKERS_KEY


def load_tsx_stocks() -> pd.DataFrame:
    return read_csv_s3(TSX_TICKERS_KEY)


def load_dividends() -> pd.DataFrame:
    try:
        return read_csv_s3(DIVIDENDS_KEY)
    except Exception:
        return pd.DataFrame()


def load_sectors() -> pd.DataFrame:
    return read_csv_s3(SECTORS_KEY)


def get_sectors_etf() -> pd.DataFrame:
    return read_csv_s3(ETF_KEY)


def load_competitors(ticker: str) -> list:
    data = read_json_s3(f"concurrents/{ticker}.json")
    return json.loads(data)["competitors"]


def load_competitors_portfolio() -> dict:
    try:
        data = read_json_s3(COMPETITORS_KEY)
        return json.loads(data)
    except Exception:
        return {}


def get_available_sectors(positions: pd.DataFrame) -> list:
    """Retourne la liste des secteurs uniques d'un DataFrame de positions enrichi."""
    if "secteur_base" not in positions.columns:
        return []
    return positions["secteur_base"].dropna().unique().tolist()
