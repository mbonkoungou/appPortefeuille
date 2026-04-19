"""
generate_investment_pdf.py

Génère un PDF de recommandation d'investissement entièrement en mémoire.
Branche sur data["direction"] == "achat" ou "vente" pour produire un PDF différent.
"""

from io import BytesIO

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Image,
    Table,
    TableStyle,
    HRFlowable,
    KeepTogether,
)


def _fig_to_image_flowable(fig, width_inch: float = 6.5, height_inch: float = 3.2) -> Image:
    img_bytes = fig.to_image(
        format="png",
        width=int(width_inch * 120),
        height=int(height_inch * 120),
        scale=2,
    )
    buf = BytesIO(img_bytes)
    buf.seek(0)
    return Image(buf, width=width_inch * inch, height=height_inch * inch)


def _safe(value, fallback: str = "—") -> str:
    if value is None or value == "" or value == [] or value == {}:
        return fallback
    return str(value)


def _pct(value, fallback: str = "—") -> str:
    try:
        return f"{float(value):.2f}%"
    except (TypeError, ValueError):
        return fallback


def _dollar(value, fallback: str = "—") -> str:
    try:
        return f"{float(value):,.2f} $"
    except (TypeError, ValueError):
        return fallback


# ---------------------------------------------------------------------------
# Styles partagés
# ---------------------------------------------------------------------------

def _build_styles():
    styles = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "DocHeader", parent=styles["Title"],
            fontSize=18, textColor=colors.HexColor("#1a1a2e"), spaceAfter=4,
        ),
        "subheader": ParagraphStyle(
            "SubheaderBlack", parent=styles["Normal"],
            fontSize=10, textColor=colors.HexColor("#111827"), spaceAfter=8,
        ),
        "section": ParagraphStyle(
            "SectionTitle", parent=styles["Heading2"],
            textColor=colors.HexColor("#1a1a2e"),
            spaceAfter=4, spaceBefore=14, fontSize=13,
        ),
        "subtitle_black": ParagraphStyle(
            "SubtitleBlack", parent=styles["Normal"],
            fontSize=10, textColor=colors.HexColor("#111827"),
            fontName="Helvetica-Bold", spaceAfter=3, spaceBefore=8,
        ),
        "label": ParagraphStyle(
            "Label", parent=styles["Normal"],
            fontSize=9, textColor=colors.HexColor("#6b7280"), spaceAfter=1,
        ),
        "value": ParagraphStyle(
            "Value", parent=styles["Normal"],
            fontSize=10, textColor=colors.HexColor("#111827"), spaceAfter=6,
        ),
        "chart_title": ParagraphStyle(
            "ChartTitle", parent=styles["Normal"],
            fontSize=11, textColor=colors.HexColor("#111827"),
            fontName="Helvetica-Bold", spaceAfter=4, spaceBefore=10,
        ),
        "caption": ParagraphStyle(
            "Caption", parent=styles["Normal"],
            fontSize=8, textColor=colors.HexColor("#9ca3af"), spaceAfter=8,
        ),
        "pie_title": ParagraphStyle(
            "PieTitle", parent=styles["Normal"],
            fontSize=10, textColor=colors.HexColor("#111827"),
            fontName="Helvetica-Bold", spaceAfter=3, alignment=1,
        ),
    }


# ---------------------------------------------------------------------------
# Helpers de construction
# ---------------------------------------------------------------------------

def _section(title: str, st: dict) -> list:
    return [
        Spacer(1, 6),
        HRFlowable(width="100%", thickness=1, color=colors.HexColor("#e5e7eb")),
        Paragraph(title, st["section"]),
    ]


def _field(label: str, value, st: dict, label_black: bool = False) -> list:
    lbl = st["subtitle_black"] if label_black else st["label"]
    return [Paragraph(label, lbl), Paragraph(_safe(value), st["value"])]


def _two_col(pairs: list, st: dict) -> Table:
    rows = []
    for i in range(0, len(pairs), 2):
        left  = pairs[i]
        right = pairs[i + 1] if i + 1 < len(pairs) else ("", "")
        rows.append([
            Paragraph(f"<b>{left[0]}</b><br/>{_safe(left[1])}", st["value"]),
            Paragraph(f"<b>{right[0]}</b><br/>{_safe(right[1])}", st["value"]),
        ])
    t = Table(rows, colWidths=[3.25 * inch, 3.25 * inch])
    t.setStyle(TableStyle([
        ("VALIGN",        (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING",   (0, 0), (-1, -1), 0),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def _add_chart(fig, title: str, st: dict) -> list:
    if fig is None:
        return []
    flows = [Paragraph(title, st["chart_title"])]
    try:
        flows.append(_fig_to_image_flowable(fig))
        flows.append(Spacer(1, 8))
    except Exception as e:
        flows.append(Paragraph(f"[Graphique indisponible : {e}]", st["caption"]))
    return flows


def _add_pe_table(pe_data: dict, st: dict) -> list:
    if not pe_data:
        return []
    flows  = [Paragraph("P/E — résumé", st["chart_title"])]
    rows   = [["Titre", "P/E actuel", "P/E moy. 3 mois"]]
    for t, info in pe_data.items():
        rows.append([
            f"{info['name']} ({t})",
            f"{info['current']:.1f}x" if info.get("current") is not None else "—",
            f"{info['avg_3m']:.1f}x"  if info.get("avg_3m")  is not None else "—",
        ])
    t = Table(rows, colWidths=[3.0 * inch, 1.6 * inch, 1.6 * inch])
    t.setStyle(TableStyle([
        ("BACKGROUND",     (0, 0), (-1, 0), colors.HexColor("#1a1a2e")),
        ("TEXTCOLOR",      (0, 0), (-1, 0), colors.white),
        ("FONTNAME",       (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",       (0, 0), (-1, -1), 9),
        ("ALIGN",          (1, 0), (-1, -1), "CENTER"),
        ("ALIGN",          (0, 0), (0, -1),  "LEFT"),
        ("VALIGN",         (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f9fafb")]),
        ("GRID",           (0, 0), (-1, -1), 0.5, colors.HexColor("#e5e7eb")),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 5),
        ("TOPPADDING",     (0, 0), (-1, -1), 5),
        ("LEFTPADDING",    (0, 0), (-1, -1), 6),
    ]))
    flows.append(t)
    flows.append(Spacer(1, 8))
    return flows


def _add_pie_pair(title_left: str, fig_left, title_right: str, fig_right, st: dict) -> list:
    W, H = 3.0 * inch, 2.6 * inch

    def _to_img(fig):
        if fig is None:
            return Paragraph("—", st["caption"])
        try:
            img_bytes = fig.to_image(
                format="png",
                width=int(W / inch * 120),
                height=int(H / inch * 120),
                scale=2,
            )
            buf = BytesIO(img_bytes)
            buf.seek(0)
            return Image(buf, width=W, height=H)
        except Exception as e:
            return Paragraph(f"[Indisponible : {e}]", st["caption"])

    t = Table(
        [
            [Paragraph(title_left, st["pie_title"]), Paragraph(title_right, st["pie_title"])],
            [_to_img(fig_left), _to_img(fig_right)],
        ],
        colWidths=[3.25 * inch, 3.25 * inch],
    )
    t.setStyle(TableStyle([
        ("VALIGN",        (0, 0), (-1, -1), "TOP"),
        ("ALIGN",         (0, 0), (-1, -1), "CENTER"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING",    (0, 0), (-1, -1), 4),
    ]))
    return [t, Spacer(1, 8)]


def _metrics_table(metrics: dict, BENCHMARKS: dict, st: dict) -> list:
    if not metrics:
        return []
    header = ["Métrique", "Données", "Value", "Quality", "Growth"]
    rows   = [header]
    for k, v in metrics.items():
        b = BENCHMARKS.get(k, ("", "", ""))
        rows.append([k, _safe(v), b[0], b[1], b[2]])
    t = Table(rows, colWidths=[1.4*inch, 1.0*inch, 1.2*inch, 1.2*inch, 1.2*inch])
    t.setStyle(TableStyle([
        ("BACKGROUND",     (0, 0), (-1, 0), colors.HexColor("#1a1a2e")),
        ("TEXTCOLOR",      (0, 0), (-1, 0), colors.white),
        ("FONTNAME",       (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",       (0, 0), (-1, -1), 8),
        ("ALIGN",          (0, 0), (-1, -1), "CENTER"),
        ("VALIGN",         (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f9fafb")]),
        ("GRID",           (0, 0), (-1, -1), 0.5, colors.HexColor("#e5e7eb")),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 5),
        ("TOPPADDING",     (0, 0), (-1, -1), 5),
    ]))
    return [t, Spacer(1, 8)]


def _checkbox_list(items: list[tuple[str, bool]], st: dict) -> list:
    """items = [(label, checked), ...]"""
    flows = []
    for label, val in items:
        mark      = "✓" if val else "✗"
        color_hex = "#16a34a" if val else "#dc2626"
        flows.append(Paragraph(
            f'<font color="{color_hex}">{mark}</font>  {label}',
            st["value"],
        ))
    return flows


# ---------------------------------------------------------------------------
# Générateur principal
# ---------------------------------------------------------------------------

def generate_investment_pdf(data: dict, figs: dict) -> BytesIO:
    direction = data.get("direction", "achat")
    if direction == "vente":
        return _generate_vente_pdf(data, figs)
    return _generate_achat_pdf(data, figs)


# ---------------------------------------------------------------------------
# PDF ACHAT
# ---------------------------------------------------------------------------

def _generate_achat_pdf(data: dict, figs: dict) -> BytesIO:
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=letter,
        leftMargin=0.75*inch, rightMargin=0.75*inch,
        topMargin=0.75*inch,  bottomMargin=0.75*inch,
    )
    st  = _build_styles()
    el  = []

    societe   = data.get("societe", {})
    these     = data.get("these", {})
    tx        = data.get("transaction", {})
    comp      = data.get("comparables", {})
    fit_these = data.get("fit_these", {})
    fit_port  = data.get("fit_portefeuille", {})
    sortie    = data.get("sortie", {})
    metrics   = data.get("chiffres_importants", {})
    nom       = _safe(societe.get("nom"))
    ticker    = _safe(societe.get("ticker"))
    type_tx   = _safe(tx.get("type"))

    # En-tête
    prefix = "d'" if type_tx[0].lower() in "aeiou" else "de "
    el.append(Paragraph(f"Recommandation {prefix}{type_tx} — {nom} ({ticker})", st["title"]))

    el.append(Paragraph(
        f"Analyste : {_safe(data.get('analyste'))}   |   Date : {_safe(data.get('date'))}",
        st["subheader"],
    ))
    el.append(Spacer(1, 4))

    # 1. Infos générales
    block = _section("1. Informations générales", st) + [_two_col([
        ("Nom",            societe.get("nom")),
        ("Ticker",         societe.get("ticker")),
        ("Capitalisation", societe.get("capitalisation")),
        ("Secteur",        societe.get("secteur")),
    ], st)]
    block += _checkbox_list([
        ("Siège social Canada",  fit_these.get("siege_canada")),
        ("ESG",                  fit_these.get("esg")),
        ("Instrument éligible",  fit_these.get("instrument_eligible")),
    ], st)
    block.append(Spacer(1, 4))
    el.append(KeepTogether(block))

    if data.get("description"):
        el.append(KeepTogether(
            _section("Description", st)
            + [Paragraph(_safe(data.get("description")), st["value"])]
        ))

    # Graphiques
    pe_data = figs.get("pe_data", {})
    if figs.get("price") or pe_data:
        block = _section("Graphiques", st)
        block += _add_chart(figs.get("price"), "Performance relative (base 100)", st)
        block += _add_pe_table(pe_data, st)
        el.append(KeepTogether(block))

    # 2. Transaction
    el.append(KeepTogether(
        _section("2. Transaction", st)
        + [_two_col([
            ("Type",          tx.get("type")),
            ("Quantité",      tx.get("quantite")),
            ("Prix",          f"{_safe(tx.get('prix'))} CAD"),
            ("Source — Cash", f"{_safe(tx.get('montant_cash'))} CAD"),
            ("Source — ETF",  f"{_safe(tx.get('montant_etf'))} CAD"),
            ("", ""),
        ], st)]
    ))

    # 3. Chiffres importants
    BENCHMARKS_ACHAT = {
        "ROIC":         ("Value > 8%",  "Quality > 15%", "Growth > 12%"),
        "ND/EBITDA":    ("Value < 3.5x","Quality < 2.0x","Growth < 2.5x"),
        "FCF Conv.":    ("Value > 90%", "Quality > 75%", "Growth > 50%"),
        "Marge EBITDA": ("Value > 15%", "Quality > 20%", "Growth > 10%"),
        "CAGR Rev.":    ("Value 0–5%",  "Quality 5–12%", "Growth > 15%"),
        "Div. Yield":   ("Value > 3.5%","Quality > 1.5%","Growth N/A"),
    }
    if metrics:
        el.append(KeepTogether(
            _section("3. Chiffres importants", st)
            + _metrics_table(metrics, BENCHMARKS_ACHAT, st)
        ))

    # 4. Thèse
    el.append(KeepTogether(
        _section("4. Thèse d'investissement", st)
        + _field("Moteurs de croissance", these.get("moteurs"),    st, True)
        + _field("Catalyseurs",           these.get("catalyseurs"), st, True)
        + _field("Risques",               these.get("risques"),     st, True)
    ))

    # Comparable
    el.append(KeepTogether(
        _section("Comparable", st)
        + [_two_col([
            ("Ticker comparable", comp.get("ticker")),
            ("Type",              comp.get("type")),
            ("ETF de référence",  f"{comp.get('etf_name', '')} ({comp.get('etf', '—')})"),
            ("", ""),
        ], st)]
    ))

    # 6. Fit portefeuille
    block = _section("6. Fit portefeuille", st)
    block += _checkbox_list([
        ("β portefeuille 0.85–1.10",      fit_port.get("beta_range_ok")),
        ("Écart sectoriel < ±3%",          fit_port.get("secteur_ok")),
        ("Allocation actions 50–100%",     fit_port.get("allocation_actions_ok")),
        ("Allocation FNB 0–50%",           fit_port.get("allocation_etf_ok")),
    ], st)
    if sortie.get("beta_post") is not None:
        block.append(Spacer(1, 4))
        block += _field("Beta post-trade (calculé)", f"{sortie.get('beta_post'):.2f}", st, True)
    el.append(KeepTogether(block))

    # 7. Sortie
    el.append(KeepTogether(
        _section("7. Sortie", st)
        + [_two_col([
            ("Cible de prix", f"{_safe(sortie.get('cible_prix'))} CAD"),
            ("Horizon",       sortie.get("horizon")),
        ], st)]
        + _field("Bris de thèse", sortie.get("bris_these"), st, True)
    ))

    # 8. Commentaires
    if data.get("commentaires"):
        el.append(KeepTogether(
            _section("8. Commentaires / Exceptions / Justifications", st)
            + [Paragraph(_safe(data.get("commentaires")), st["value"])]
        ))

    # Pie charts
    pie_figs = {k: figs.get(k) for k in ("alloc_current", "alloc_post", "sector_current", "sector_post")}
    if any(v is not None for v in pie_figs.values()):
        block = (
            _section("Impact portefeuille (post-trade)", st)
            + _add_pie_pair("Allocation actuelle",   pie_figs["alloc_current"],
                            "Allocation post-trade", pie_figs["alloc_post"], st)
            + _add_pie_pair("Secteur actuel",         pie_figs["sector_current"],
                            "Secteur post-trade",    pie_figs["sector_post"], st)
        )
        el.append(KeepTogether(block))

    doc.build(el)
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# PDF VENTE
# ---------------------------------------------------------------------------

def _generate_vente_pdf(data: dict, figs: dict) -> BytesIO:
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=letter,
        leftMargin=0.75*inch, rightMargin=0.75*inch,
        topMargin=0.75*inch,  bottomMargin=0.75*inch,
    )
    st = _build_styles()
    el = []

    societe  = data.get("societe", {})
    tx       = data.get("transaction", {})
    metrics  = data.get("chiffres_importants", {})
    raison   = data.get("raison_vente", {})
    impact   = data.get("impact_portefeuille", {})
    plan     = data.get("plan_sortie", {})
    nom      = _safe(societe.get("nom"))
    ticker   = _safe(societe.get("ticker"))
    type_tx  = _safe(tx.get("type"))

    # Market cap formatée
    mc_val  = societe.get("market_cap_val")
    mc_unit = societe.get("market_cap_unit", "G$")
    market_cap_str = f"{_safe(mc_val)} {mc_unit}" if mc_val else "—"

    # En-tête
    el.append(Paragraph(f"Recommandation de {type_tx} — {nom} ({ticker})", st["title"]))
    el.append(Paragraph(
        f"Analyste : {_safe(data.get('analyste'))}   |   Date : {_safe(data.get('date'))}",
        st["subheader"],
    ))
    el.append(Spacer(1, 4))

    # 1. Informations générales
    poids_actuel = societe.get("poids_actuel")
    poids_cible  = societe.get("poids_cible")
    el.append(KeepTogether(
        _section("1. Informations générales", st)
        + [_two_col([
            ("Nom société",                   societe.get("nom")),
            ("BOURSE : TICKER",               societe.get("ticker")),
            ("Capitalisation",                societe.get("capitalisation")),
            ("Capitalisation boursière",      market_cap_str),
            ("Poids actuel dans le portefeuille",
             _pct(poids_actuel) if poids_actuel is not None else "—"),
            ("Poids cible dans le portefeuille",
             _pct(poids_cible)  if poids_cible  is not None else "—"),
        ], st)]
    ))

    # Graphiques
    pe_data = figs.get("pe_data", {})
    if figs.get("price") or pe_data:
        block = _section("Graphiques", st)
        block += _add_chart(figs.get("price"), "Performance relative (base 100)", st)
        block += _add_pe_table(pe_data, st)
        el.append(KeepTogether(block))

    # 2. Informations de la transaction et performance
    perf_rows = [
        ["Action", "Quantité actuelle", "Prix d'achat moyen ($)", "Total ($)", "Rendement (%)", "Rendement réel ($)"],
        [
            ticker,
            _safe(tx.get("quantite")),
            _dollar(tx.get("prix_achat")),
            _dollar(tx.get("total")),          # montant vendu
            _pct(tx.get("rendement_pct")),
            _dollar(tx.get("pnl")),            # profit
        ]
    ]
    perf_col_w = [1.0*inch, 1.1*inch, 1.3*inch, 1.0*inch, 1.1*inch, 1.2*inch]
    t_perf = Table(perf_rows, colWidths=perf_col_w)
    t_perf.setStyle(TableStyle([
        ("BACKGROUND",     (0, 0), (-1, 0), colors.HexColor("#1a1a2e")),
        ("TEXTCOLOR",      (0, 0), (-1, 0), colors.white),
        ("FONTNAME",       (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE",       (0, 0), (-1, -1), 8),
        ("ALIGN",          (0, 0), (-1, -1), "CENTER"),
        ("VALIGN",         (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white]),
        ("GRID",           (0, 0), (-1, -1), 0.5, colors.HexColor("#e5e7eb")),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 5),
        ("TOPPADDING",     (0, 0), (-1, -1), 5),
    ]))
    el.append(KeepTogether(
        _section("2. Informations de la transaction et performance", st)
        + [t_perf, Spacer(1, 8)]
    ))

    # 3. Chiffres importants (sans benchmarks pour vente)
    if metrics:
        rows_m = [["Métrique", "Données"]]
        for k, v in metrics.items():
            rows_m.append([k, _safe(v)])
        t_m = Table(rows_m, colWidths=[2.5*inch, 4.0*inch])
        t_m.setStyle(TableStyle([
            ("BACKGROUND",     (0, 0), (-1, 0), colors.HexColor("#1a1a2e")),
            ("TEXTCOLOR",      (0, 0), (-1, 0), colors.white),
            ("FONTNAME",       (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE",       (0, 0), (-1, -1), 9),
            ("ALIGN",          (1, 0), (-1, -1), "CENTER"),
            ("ALIGN",          (0, 0), (0, -1),  "LEFT"),
            ("VALIGN",         (0, 0), (-1, -1), "MIDDLE"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f9fafb")]),
            ("GRID",           (0, 0), (-1, -1), 0.5, colors.HexColor("#e5e7eb")),
            ("BOTTOMPADDING",  (0, 0), (-1, -1), 5),
            ("TOPPADDING",     (0, 0), (-1, -1), 5),
            ("LEFTPADDING",    (0, 0), (-1, -1), 6),
        ]))
        el.append(KeepTogether(
            _section("3. Chiffres importants", st) + [t_m, Spacer(1, 8)]
        ))

    # 4. Raison de la vente
    MOTIFS = [
        ("These realisee (Decrite dans la fiche de recommandation d'investissement)",       raison.get("these_realisee")),
        ("These brisee (Decrite dans la fiche de recommandation d'investissement)",         raison.get("these_brisee")),
        ("Deterioration fondamentale (Comparaison des metriques ROIC, ND/EBITDA, marge EBITDA)", raison.get("deterioration")),
        ("Valorisation excessive (Comparaison des P/E: historique, actuel, sectoriel)",     raison.get("valorisation")),
        ("Meilleure opportunite ailleurs",                                                   raison.get("meilleure_opport")),
    ]
    block = _section("4. Raison de la vente", st)
    block.append(Paragraph("Motif de la vente :", st["subtitle_black"]))
    block += _checkbox_list(MOTIFS, st)
    block += _field("Justification du motif", data.get("justification_vente"), st)
    el.append(KeepTogether(block))

    # 5. Analyse des risques
    if data.get("analyse_risques_vente"):
        el.append(KeepTogether(
            _section("5. Analyse des risques de conserver cette position", st)
            + [Paragraph(_safe(data.get("analyse_risques_vente")), st["value"])]
        ))

    # 6. Impacts sur le portefeuille
    block = _section("6. Impacts sur le portefeuille", st)
    if impact.get("beta"):
        block += _field("Beta portefeuille", impact["beta"], st, True)
    if impact.get("diversification"):
        block += _field("Diversification", impact["diversification"], st, True)
    if impact.get("sectoriel"):
        block += _field("Allocation sectorielle", impact["sectoriel"], st, True)
    el.append(KeepTogether(block))

    # 7. Plan de sortie
    PLAN_ITEMS = [
        ("Vente immediate",      plan.get("immediate")),
        ("Vente graduelle",      plan.get("graduelle")),
        ("Vente conditionnelle", plan.get("conditionnelle")),
    ]
    block = _section("7. Plan de sortie", st)
    block.append(Paragraph("Type de vente :", st["subtitle_black"]))
    block += _checkbox_list(PLAN_ITEMS, st)
    block += _field("Description du plan propose", plan.get("description"), st)
    el.append(KeepTogether(block))

    # 8. Commentaires
    if data.get("commentaires"):
        el.append(KeepTogether(
            _section("8. Commentaires / Exceptions / Justifications", st)
            + [Paragraph(_safe(data.get("commentaires")), st["value"])]
        ))

    # Pie charts
    pie_figs = {k: figs.get(k) for k in ("alloc_current", "alloc_post", "sector_current", "sector_post")}
    if any(v is not None for v in pie_figs.values()):
        block = (
            _section("Impact portefeuille (post-trade)", st)
            + _add_pie_pair("Allocation actuelle",   pie_figs["alloc_current"],
                            "Allocation post-trade", pie_figs["alloc_post"], st)
            + _add_pie_pair("Secteur actuel",         pie_figs["sector_current"],
                            "Secteur post-trade",    pie_figs["sector_post"], st)
        )
        el.append(KeepTogether(block))

    doc.build(el)
    buf.seek(0)
    return buf
