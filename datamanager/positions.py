"""
Gestion des positions :
  - Chargement / sauvegarde S3 (positions.json)
  - Enrichissement avec les secteurs
  - Reconstruction FIFO depuis le log de transactions
"""
import json
import uuid

import pandas as pd
from typing import cast

from .aws_s3 import read_csv_s3, read_json_s3, write_string_s3
from .common import POSITIONS_KEY, SECTORS_KEY
from .loaders import load_sectors, load_tsx_stocks
from .transactions import load_transactions


# ---------------------------------------------------------------------------
# Chargement / sauvegarde
# ---------------------------------------------------------------------------

def load_positions(end_date: str | pd.Timestamp | None = None) -> pd.DataFrame:
    try:
        data = json.loads(read_json_s3(POSITIONS_KEY))
    except Exception:
        return pd.DataFrame(
            columns=["ticker", "name", "quantity", "avg_cost", "buy_date", "sell_date"]
        )

    df = pd.DataFrame(data)
    if df.empty:
        return df

    df["quantity"] = df["quantity"].astype(float)
    df["avg_cost"]  = df["avg_cost"].astype(float)
    df["buy_date"]  = pd.to_datetime(df["buy_date"],  errors="coerce")
    df["sell_date"] = pd.to_datetime(df["sell_date"], errors="coerce")

    if end_date is not None:
        end_date = pd.to_datetime(end_date)
        df = cast(
            pd.DataFrame,
            df[
                (df["buy_date"] <= end_date)
                & (df["sell_date"].isna() | (df["sell_date"] > end_date))
            ],
        )

    return df


def save_positions_and_sector(
    positions: pd.DataFrame,
    sector: str | None = None,
    ticker_to_add: str | None = None,
    name: str | None = None,
) -> None:
    if isinstance(positions, pd.DataFrame):
        positions = positions.where(pd.notnull(positions), None).to_dict(orient="records")

    write_string_s3(
        POSITIONS_KEY,
        json.dumps(positions, indent=2, ensure_ascii=False, default=str).encode("utf-8"),
    )

    if sector and ticker_to_add and name:
        df_sectors = read_csv_s3(SECTORS_KEY)
        df_sectors.loc[len(df_sectors)] = {
            "Ticker": ticker_to_add,
            "Nom": name,
            "Secteur": sector,
        }
        write_string_s3(SECTORS_KEY, df_sectors.to_csv().encode("utf-8"))

        # Import lazy — prices.py importe load_positions d'ici
        from .prices import save_price
        save_price(ticker_to_add)


def migrate_add_position_id() -> None:
    positions = load_positions()
    if "position_id" not in positions.columns:
        positions["position_id"] = [str(uuid.uuid4()) for _ in range(len(positions))]
        save_positions_and_sector(positions)


# ---------------------------------------------------------------------------
# Enrichissement secteur
# ---------------------------------------------------------------------------

def enrich_positions_with_sectors(px: pd.DataFrame, positions: pd.DataFrame) -> pd.DataFrame:
    positions = positions.copy()
    positions = positions[positions["sell_date"].isna()].copy()

    positions = (
        positions
        .groupby("ticker", as_index=False)
        .agg({"name": "first", "quantity": "sum"})
    )

    df_sectors = load_sectors()
    df_sectors = df_sectors.rename(columns={"Ticker": "ticker"}).drop_duplicates(subset=["ticker"])
    df_sectors["Secteur"] = df_sectors["Secteur"].fillna("Unknown").astype(str)
    df_sectors["secteur_base"] = df_sectors["Secteur"].apply(lambda s: s.replace("- ETF", "").strip())
    df_sectors["is_etf"] = df_sectors["Secteur"].apply(lambda s: "ETF" if "ETF" in s.upper() else "Non-ETF")

    positions = positions.merge(df_sectors, on="ticker", how="left")
    positions["secteur_base"] = positions["secteur_base"].fillna("Unknown")
    positions["is_etf"] = positions["is_etf"].fillna("Non-ETF")

    if px is not None and not px.empty:
        last_prices = px.iloc[-1]
        positions["value_today"] = (
            positions["ticker"].map(last_prices).fillna(0) * positions["quantity"]
        )

    positions["leaf_name"] = positions["ticker"]
    positions.loc[positions["is_etf"] == "ETF", "leaf_name"] += " - ETF"

    return positions


# ---------------------------------------------------------------------------
# Reconstruction FIFO depuis les transactions
# ---------------------------------------------------------------------------

def rebuild_positions_from_transactions() -> pd.DataFrame:
    tx = load_transactions()

    if tx.empty:
        return pd.DataFrame(columns=[
            "ticker", "name", "quantity", "avg_cost",
            "buy_date", "sell_date", "position_id",
        ])

    tx = tx.copy()
    tx["Ticker"]   = tx["Ticker"].astype(str).str.strip().str.upper()
    tx["Action"]   = tx["Action"].astype(str).str.strip().str.upper()
    tx["Quantity"] = pd.to_numeric(tx["Quantity"], errors="coerce")
    tx["Price"]    = pd.to_numeric(tx["Price"],    errors="coerce")
    tx["_date"]    = pd.to_datetime(tx["Trade Date"], dayfirst=True, errors="coerce")
    tx = tx.dropna(subset=["Ticker", "Action", "Quantity", "Price", "_date"])

    valid_tickers = set(load_tsx_stocks()["ticker"])
    invalid = tx[~tx["Ticker"].isin(valid_tickers)]
    if not invalid.empty:
        print("⚠️ Tickers invalides détectés:", invalid[["Ticker", "Name"]].to_string())
        raise ValueError("Transactions corrompues (tickers invalides)")

    tx = tx.sort_values("_date")
    positions: list[dict] = []

    for _, row in tx.iterrows():
        ticker = row["Ticker"]
        name   = row["Name"]
        qty    = abs(float(row["Quantity"]))
        price  = float(row["Price"])
        date   = row["_date"]
        action = row["Action"]

        if qty <= 0:
            raise ValueError(f"Quantité invalide pour {ticker}")

        if action == "BUY":
            positions.append({
                "ticker": ticker, "name": name,
                "quantity": qty, "avg_cost": price,
                "buy_date": date, "sell_date": None,
                "position_id": str(uuid.uuid4()),
            })

        elif action == "SELL":
            remaining = qty
            lots = sorted(
                [p for p in positions if p["ticker"] == ticker and p["sell_date"] is None],
                key=lambda x: x["buy_date"],
            )

            total_available = sum(p["quantity"] for p in lots)
            if remaining > total_available:
                raise ValueError(
                    f"SELL > holdings pour {ticker} | sell={remaining}, holdings={total_available}"
                )

            for lot in lots:
                if remaining <= 0:
                    break
                lot_qty = lot["quantity"]
                if lot_qty <= remaining:
                    lot["sell_date"] = date
                    remaining -= lot_qty
                else:
                    sold_part = lot.copy()
                    sold_part["quantity"]  = remaining
                    sold_part["sell_date"] = date
                    lot["quantity"] = lot_qty - remaining
                    positions.append(sold_part)
                    remaining = 0

        else:
            raise ValueError(f"Action invalide: {action}")

    df = pd.DataFrame(positions)

    check = df[df["sell_date"].isna()].groupby("ticker")["quantity"].sum()
    if (check < 0).any():
        raise ValueError("Quantités négatives détectées")

    return df
