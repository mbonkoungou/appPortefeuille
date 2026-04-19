import json
import anthropic
import streamlit as st
from typing import Mapping, Any
import re

from datamanager.aws_s3 import (
    s3_object_exists,
    read_json_s3,
    write_string_s3,
)
from datamanager.common import now_utc, is_expired
from datamanager.llm_payload import build_enriched_payload_for_llm

CLAUDE_MODEL="claude-haiku-4-5-20251001"

SECTION_TITLES = [
    "Résumé exécutif",
    "Profil de l'entreprise",
    "Qualité financière",
    "Analyse concurrentielle",
    "Secteur & environnement",
    "Analyse FFOM",
    "Risques principaux",
    "Sentiment de marché",
    "Conclusion investissement",
]

def extract_text_from_response(response) -> str:
    texts = []

    for block in response.content:
        if hasattr(block, "text") and isinstance(block.text, str):
            texts.append(block.text)

    return "\n".join(texts).strip()

def clean_json(text: str) -> str:
    text = text.strip()

    # retire ```json ... ```
    if text.startswith("```"):
        parts = text.split("```")
        if len(parts) >= 2:
            text = parts[1]

    # retire le mot json éventuel
    if text.startswith("json"):
        text = text[4:]

    return text.strip()

class ClaudeManager:
    def __init__(self):
        api_key = st.secrets.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY manquante dans st.secrets")

        self.client = anthropic.Anthropic(api_key=api_key)

    def analyze_company(
        self,
        ticker: str,
        company_name: str,
        company_payload: Mapping[str, Any],
        competitors: list[dict]  | None = None,
        in_portfolio: bool = False,
    ) -> str:
        """
        Retourne uniquement le texte Claude (cache-aware)
        """

        key = f"claude_responses/{ticker}.json"

        # 1. cache hit ?
        if s3_object_exists(key):
            cached = json.loads(read_json_s3(key))
            fetched_at = cached.get("fetched_at")

            if fetched_at and not is_expired(fetched_at):
                return cached["response_json"]
        # 2. appel Claude
        prompt = self._build_prompt(
            competitors=competitors,
            in_portfolio=in_portfolio,
            company_name=company_name,
        )

        payload = {
            "company": company_payload,
            "competitors": competitors,
            "in_portfolio": in_portfolio,
        }

        response = self.client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=5000,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "text",
                            "text": json.dumps(payload, indent=2),
                        },
                    ],
                }
            ],
        )

        text = extract_text_from_response(response)

        if not text:
            raise RuntimeError("Claude a retourné une réponse vide")

        text = clean_json(text)

        parsed = json.loads(text)

        wrapped = {
            "ticker": ticker,
            "fetched_at": now_utc().isoformat(),
            "response_json": parsed,
        }

        write_string_s3(
            key,
            json.dumps(wrapped),
        )

        return parsed

    def _build_prompt(
        self,
        competitors: list[dict] | None,
        in_portfolio: bool,
        company_name: str,
    ) -> str:
        portfolio_line = (
            "L’entreprise est DÉJÀ détenue en portefeuille."
            if in_portfolio
            else "L’entreprise n’est PAS détenue en portefeuille."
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
2. Profil de l’entreprise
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

def run_claude_analysis(
    claude: ClaudeManager,
    ticker: str,
    competitors: list[str] | None,
    in_portfolio: bool,
    company_name: str,
) -> str:

    if competitors and isinstance(competitors[0], str):
        competitors = [{"ticker": c} for c in competitors]

    enriched_payload = build_enriched_payload_for_llm(ticker)

    return claude.analyze_company(
        ticker=ticker,
        company_payload=enriched_payload,
        competitors=competitors,
        in_portfolio=in_portfolio,
        company_name=company_name,
    )
