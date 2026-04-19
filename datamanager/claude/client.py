"""
Transport générique vers l'API Anthropic.
Aucune logique métier ni connaissance du domaine financier.

Usage :
    client = ClaudeClient.from_streamlit_secrets()
    text = client.complete(model="claude-haiku-4-5-20251001", messages=[...], max_tokens=1000)
"""
from __future__ import annotations

import anthropic

DEFAULT_MODEL = "claude-haiku-4-5-20251001"


class ClaudeClient:
    """Wrapper minimaliste autour du client Anthropic."""

    def __init__(self, api_key: str) -> None:
        self._client = anthropic.Anthropic(api_key=api_key)

    # ------------------------------------------------------------------
    # Factories
    # ------------------------------------------------------------------

    @classmethod
    def from_streamlit_secrets(cls) -> "ClaudeClient":
        """Instancie le client depuis st.secrets (Streamlit uniquement)."""
        import streamlit as st

        api_key = st.secrets.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY manquante dans st.secrets")
        return cls(api_key)

    @classmethod
    def from_env(cls) -> "ClaudeClient":
        """Instancie le client depuis la variable d'environnement ANTHROPIC_API_KEY."""
        import os

        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY manquante dans l'environnement")
        return cls(api_key)

    # ------------------------------------------------------------------
    # API
    # ------------------------------------------------------------------

    def complete(
        self,
        messages: list[dict],
        *,
        model: str = DEFAULT_MODEL,
        max_tokens: int = 4096,
        system: str | None = None,
    ) -> str:
        """
        Envoie une requête messages à l'API et renvoie le texte brut de la réponse.

        :param messages:   Liste de dicts {"role": ..., "content": ...}
        :param model:      ID du modèle Anthropic.
        :param max_tokens: Nombre max de tokens à générer.
        :param system:     Prompt système optionnel.
        :raises RuntimeError: Si la réponse est vide.
        """
        kwargs: dict = dict(
            model=model,
            max_tokens=max_tokens,
            messages=messages,
        )
        if system:
            kwargs["system"] = system

        response = self._client.messages.create(**kwargs)

        texts = [
            block.text
            for block in response.content
            if hasattr(block, "text") and isinstance(block.text, str)
        ]
        result = "\n".join(texts).strip()

        if not result:
            raise RuntimeError("Claude a retourné une réponse vide")

        return result
