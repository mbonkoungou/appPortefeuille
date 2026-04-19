"""
Analyseur d'entreprise via Claude — domaine financier.
S'appuie sur ClaudeClient pour le transport et gère :
  - la construction du prompt métier
  - le cache S3 (TTL depuis datamanager.common)
  - le parsing / validation JSON de la réponse

Pour un nouveau cas d'usage (ex. analyse macro, résumé de rapport annuel),
créer un nouveau module dans ce dossier qui instancie ClaudeClient
et définit son propre prompt + logique de cache.
"""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from datamanager.aws_s3 import read_json_s3, s3_object_exists, write_string_s3
from datamanager.claude.client import ClaudeClient, DEFAULT_MODEL
from datamanager.common import TTL, is_expired, now_utc
from datamanager.llm_payload import build_enriched_payload_for_llm

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

CACHE_PREFIX = "claude_responses"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _clean_json(text: str) -> str:
    """Retire les blocs ```json ... ``` éventuels autour de la réponse."""
    text = text.strip()
    if text.startswith("```"):
        parts = text.split("```")
        if len(parts) >= 2:
            text = parts[1]
    if text.startswith("json"):
        text = text[4:]
    return text.strip()


# ---------------------------------------------------------------------------
# Analyzer
# ---------------------------------------------------------------------------

class CompanyAnalyzer:
    """
    Analyse qualitative d'une entreprise via Claude.
    Réutilise ClaudeClient pour le transport — aucune dépendance Streamlit ici.
    """

    def __init__(self, client: ClaudeClient, model: str = DEFAULT_MODEL) -> None:
        self._client = client
        self._model = model

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def analyze(
        self,
        ticker: str,
        company_name: str,
        company_payload: Mapping[str, Any],
        competitors: list[dict] | None = None,
        in_portfolio: bool = False,
    ) -> dict:
        """
        Retourne l'analyse sous forme de dict JSON (avec cache S3).
        Appelle Claude uniquement si le cache est absent ou expiré.
        """
        key = f"{CACHE_PREFIX}/{ticker}.json"

        # -- cache hit --
        if s3_object_exists(key):
            cached = json.loads(read_json_s3(key))
            fetched_at = cached.get("fetched_at")
            if fetched_at and not is_expired(fetched_at, TTL):
                return cached["response_json"]

        # -- appel Claude --
        prompt = self._build_prompt(
            company_name=company_name,
            competitors=competitors,
            in_portfolio=in_portfolio,
        )

        payload_str = json.dumps(
            {
                "company": company_payload,
                "competitors": competitors,
                "in_portfolio": in_portfolio,
            },
            indent=2,
        )

        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "text", "text": payload_str},
                ],
            }
        ]

        raw = self._client.complete(messages, model=self._model, max_tokens=5000)
        parsed = json.loads(_clean_json(raw))

        # -- mise en cache --
        write_string_s3(
            key,
            json.dumps(
                {
                    "ticker": ticker,
                    "fetched_at": now_utc().isoformat(),
                    "response_json": parsed,
                }
            ),
        )

        return parsed

    # ------------------------------------------------------------------
    # Prompt
    # ------------------------------------------------------------------

    def _build_prompt(
        self,
        company_name: str,
        competitors: list[dict] | None,
        in_portfolio: bool,
    ) -> str:
        portfolio_line = (
            "L'entreprise est DÉJÀ détenue en portefeuille."
            if in_portfolio
            else "L'entreprise n'est PAS détenue en portefeuille."
        )

        competitors_line = (
            ", ".join(
                f"{c.get('name', 'Inconnu')} ({c.get('ticker', '')})"
                for c in competitors
            )
            if competitors
            else "Aucun concurrent fourni"
        )

        return f"""
Tu es un analyste financier buy-side orienté investissement long terme (3–5 ans).

{portfolio_line}

Entreprise analysée : {company_name}

Concurrents fournis (tickers uniquement) :
{competitors_line}

OBJECTIF :
Produire une analyse qualitative, structurée et prudente.
Ne jamais inventer de chiffres, surtout pour les concurrents.

=====================
STRUCTURE ATTENDUE
=====================

1. Résumé exécutif
2. Profil de l'entreprise
3. Qualité financière
4. Analyse concurrentielle (qualitative uniquement)
5. Secteur & environnement
6. Analyse FFOM (SWOT)
7. Risques principaux
8. Sentiment de marché & analystes
9. Conclusion investissement

Contraintes strictes :
- Ne jamais inventer de chiffres
- Mentionner explicitement les données absentes
- Rester factuel et structuré

Retourne STRICTEMENT du JSON valide.

Structure EXACTE attendue :

{{
  "sections": {{
    "executive_summary": string,
    "company_profile": string,
    "financial_quality": string,
    "competitive_analysis": string,
    "sector_environment": string,
    "swot": {{
      "forces": [string],
      "faiblesses": [string],
      "opportunites": [string],
      "menaces": [string]
    }},
    "risks": [string],
    "market_sentiment": string,
    "investment_conclusion": string
  }}
}}

Contraintes :
- Aucun markdown
- Aucun texte hors JSON
- JSON valide strict

Contraintes de longueur STRICTES :
Ne jamais dépasser 200 mots par section, mais garde des phrases complètes.
Faire le texte en français obligatoirement.
"""


# ---------------------------------------------------------------------------
# Fonction de commodité (compatibilité avec claude_manager.run_claude_analysis)
# ---------------------------------------------------------------------------

def run_company_analysis(
    client: ClaudeClient,
    ticker: str,
    company_name: str,
    competitors: list[str] | list[dict] | None,
    in_portfolio: bool = False,
) -> dict:
    """
    Point d'entrée simple : construit le payload yfinance+quant,
    normalise les concurrents et délègue à CompanyAnalyzer.
    """
    if competitors and isinstance(competitors[0], str):
        competitors = [{"ticker": c} for c in competitors]

    enriched_payload = build_enriched_payload_for_llm(ticker)
    analyzer = CompanyAnalyzer(client)

    return analyzer.analyze(
        ticker=ticker,
        company_name=company_name,
        company_payload=enriched_payload,
        competitors=competitors,
        in_portfolio=in_portfolio,
    )
