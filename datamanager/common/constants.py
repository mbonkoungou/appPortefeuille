"""
Constantes S3 partagées dans toute la couche datamanager.
Modifier ici suffit pour propager un changement de chemin partout.
"""

BUCKET = "outilquant-bucket"

# Clés S3
PRICES_KEY       = "prices/all_prices.csv"
TSX_TICKERS_KEY  = "tsx_tickers/tsx_tickers.csv"
POSITIONS_KEY    = "general_data/positions.json"
TRANSACTIONS_KEY = "general_data/transactions.csv"
DIVIDENDS_KEY    = "general_data/dividends.csv"
COMPETITORS_KEY  = "general_data/competitors.json"
SECTORS_KEY      = "general_data/Secteurs.csv"
ETF_KEY          = "general_data/ETF.csv"
FORM_PREFIX      = "forms"
