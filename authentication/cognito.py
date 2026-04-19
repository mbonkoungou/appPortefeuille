"""
Logique OAuth 2.0 / Cognito — aucune dépendance Streamlit.
Toute interaction avec l'API Cognito passe par ce module.
"""
import requests
import jwt
from urllib.parse import urlencode


def exchange_code_for_token(code: str, cfg: dict) -> dict | None:
    """
    Échange un code d'autorisation OAuth contre les tokens Cognito.
    Retourne le dict de tokens, ou None si l'échange échoue.
    """
    resp = requests.post(
        f"{cfg['domain']}/oauth2/token",
        data={
            "grant_type":    "authorization_code",
            "client_id":     cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "code":          code,
            "redirect_uri":  cfg["redirect_uri"],
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    if resp.status_code != 200:
        return None
    return resp.json()


def decode_token(id_token: str) -> dict:
    """
    Décode un JWT Cognito sans vérification de signature.
    Retourne le payload (claims) décodé.
    """
    return jwt.decode(id_token, options={"verify_signature": False})


def build_login_url(cfg: dict) -> str:
    """Construit l'URL de la Hosted UI Cognito pour le redirect de login."""
    params = {
        "client_id":     cfg["client_id"],
        "response_type": "code",
        "scope":         "openid email",
        "redirect_uri":  cfg["redirect_uri"],
    }
    return f"{cfg['domain']}/login?{urlencode(params)}"
