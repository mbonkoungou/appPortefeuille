"""
Utilitaires partagés entre toutes les pages visuelles.

Trois familles :
  1. Thème & couleurs  — palette, helpers HSV, mapping secteur→couleur
  2. Calculs analytiques partagés — beta portefeuille
  3. UI Streamlit communes — sidebar, bouton logout
"""
from __future__ import annotations

import colorsys
from pathlib import Path

import streamlit as st

# compute_portfolio_beta appartient au datamanager (calcul pur) — re-exporté ici
# pour que les anciens imports `from visuals.common import compute_portfolio_beta` continuent.
from datamanager.portfolio import compute_portfolio_beta  # noqa: F401

# ---------------------------------------------------------------------------
# 1. Thème & couleurs
# ---------------------------------------------------------------------------

PALETTE = {
    "primary":   "#9B0014",
    "secondary": "#ECE3CF",
}

SECTOR_COLOR_MAP = {
    "Conso de base":        "#4C956C",
    "Conso Discr":          "#3A7D5B",
    "Industriel":           "#4C6EF5",
    "Service Telecom":      "#5C7CFA",
    "Utilities":            "#6B7280",
    "Énergie":              "#C05621",
    "Finance":              "#B08900",
    "Matériaux de base":    "#7C3AED",
    "Matériaux":            "#7C3AED",
    "Tech":                 "#0F766E",
    "Immobilier":           "#9D4EDD",
    "Services publics":     "#6B4F3F",
}


def neonize(hex_color: str, sat_boost: float = 2.8, val_boost: float = 2.4) -> str:
    r, g, b = _hex_to_rgb(hex_color)
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    s = min(1.0, s * sat_boost)
    v = min(1.0, v * val_boost)
    r2, g2, b2 = colorsys.hsv_to_rgb(h, s, v)
    return f"#{int(r2*255):02X}{int(g2*255):02X}{int(b2*255):02X}"


def lighten(hex_color: str, factor: float = 2.6) -> str:
    r, g, b = _hex_to_rgb(hex_color)
    return "#{:02X}{:02X}{:02X}".format(
        min(255, int(r * 255 * factor)),
        min(255, int(g * 255 * factor)),
        min(255, int(b * 255 * factor)),
    )


def monochrome_palette_strong(hex_color: str, n: int) -> list[str]:
    r, g, b = _hex_to_rgb(hex_color)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    ls = [0.25 + 0.6 * i / max(1, n - 1) for i in range(n)]
    return [
        "#{:02x}{:02x}{:02x}".format(int(rr * 255), int(gg * 255), int(bb * 255))
        for rr, gg, bb in (colorsys.hls_to_rgb(h, li, s) for li in ls)
    ]


def _hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    hex_color = hex_color.lstrip("#")
    return tuple(int(hex_color[i:i+2], 16) / 255 for i in (0, 2, 4))


# ---------------------------------------------------------------------------
# 2. Calculs analytiques partagés
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# 2b. Formateurs partagés
# ---------------------------------------------------------------------------

def fmt_cur(x: float) -> str:
    """Formatte un montant en dollars canadiens : $1,234.56"""
    return f"${x:,.2f}"


# ---------------------------------------------------------------------------
# 3. UI Streamlit communes
# ---------------------------------------------------------------------------

def sidebar_common() -> None:
    with st.sidebar:
        for name in ("polyfinances.png", "polyfinances.jpg", "polyfinances.jpeg", "polyfinances.svg"):
            if Path(name).exists():
                _, col_mid, _ = st.columns([1, 4, 1])
                with col_mid:
                    st.image(name, width="stretch")
                break


def logout_button() -> None:
    if st.button("Logout", key="disconnect-btn"):
        st.query_params.clear()
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.rerun()
