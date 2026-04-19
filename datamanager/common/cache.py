"""
Utilitaires de cache TTL partagés dans toute la couche datamanager.
"""
from datetime import datetime, timedelta, timezone

TTL       = timedelta(days=5)    # payload yfinance / réponses Claude
TTL_QUANT = timedelta(days=15)   # métriques quantitatives


def now_utc() -> datetime:
    """Timestamp UTC courant."""
    return datetime.now(timezone.utc)


def is_expired(fetched_at: str, ttl: timedelta = TTL) -> bool:
    """
    Vérifie si un timestamp ISO 8601 (fetched_at) est expiré selon le TTL fourni.
    """
    ts = datetime.fromisoformat(fetched_at.replace("Z", "+00:00"))
    return now_utc() - ts > ttl
