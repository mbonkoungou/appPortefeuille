"""
CRUD transactions — lecture, écriture, annulation et nettoyage du log CSV.
La reconstruction des positions depuis les transactions est dans positions.py
car c'est une opération qui produit des positions, pas des transactions.
"""
import uuid
from datetime import datetime

import pandas as pd

from .aws_s3 import read_csv_s3, write_string_s3
from .common import TRANSACTIONS_KEY


def load_transactions() -> pd.DataFrame:
    try:
        df = read_csv_s3(TRANSACTIONS_KEY)
    except Exception:
        return pd.DataFrame()
    return df if not df.empty else pd.DataFrame()


def add_transaction(
    trade_date,
    name: str,
    ticker: str,
    action: str,
    quantity: float,
    price: float,
) -> None:
    security_type = "ETF" if "etf" in name.lower() else "STOCK"

    if action.upper() == "SELL":
        quantity = -abs(quantity)

    new_row = {
        "Trade Date": pd.to_datetime(trade_date).strftime("%d %b %Y"),
        "Name": name,
        "Ticker": ticker,
        "Action": action.upper(),
        "Quantity": quantity,
        "Price": price,
        "Security Type": security_type,
        "tx_id": str(uuid.uuid4()),
    }

    try:
        df = read_csv_s3(TRANSACTIONS_KEY)
    except Exception:
        df = pd.DataFrame()

    df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
    _save_transactions_csv(df)


def cancel_transaction(tx_id: str) -> None:
    """Supprime une transaction et reconstruit les positions (import lazy pour éviter la circularité)."""
    transactions = load_transactions()
    if transactions.empty:
        return

    transactions = transactions[transactions["tx_id"] != tx_id].reset_index(drop=True)
    _save_transactions_csv(transactions)

    # Import lazy — positions.py importe transactions.py, pas l'inverse
    from .positions import rebuild_positions_from_transactions, save_positions_and_sector
    positions = rebuild_positions_from_transactions()
    save_positions_and_sector(positions)


def clean_transactions(
    transactions: pd.DataFrame,
    positions: pd.DataFrame,
) -> pd.DataFrame:
    """Filtre les transactions orphelines en se basant sur les dates des positions."""
    if transactions.empty:
        return transactions

    buy_dates = set(
        pd.to_datetime(positions["buy_date"], errors="coerce")
        .dt.strftime("%d %b %Y")
        .dropna()
    )
    sell_dates = set(
        pd.to_datetime(positions["sell_date"], errors="coerce")
        .dt.strftime("%d %b %Y")
        .dropna()
    )
    valid_dates = buy_dates.union(sell_dates)

    tx = transactions.copy()
    tx["_date"] = pd.to_datetime(tx["Trade Date"], dayfirst=True, errors="coerce")

    def keep_row(row):
        year = row["_date"].year if pd.notna(row["_date"]) else None
        if year is not None and year >= 2026:
            return True
        return row["Trade Date"] in valid_dates

    return tx[tx.apply(keep_row, axis=1)].drop(columns=["_date"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Helpers privés
# ---------------------------------------------------------------------------

def _save_transactions_csv(df: pd.DataFrame) -> None:
    write_string_s3(TRANSACTIONS_KEY, df.to_csv(index=False).encode("utf-8"))


def _parse_date(value) -> pd.Timestamp | None:
    if value is None or value in ("NaT", ""):
        return None
    try:
        ts = pd.to_datetime(value, errors="coerce")
        return ts if not pd.isna(ts) else None
    except Exception:
        return None
