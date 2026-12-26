"""Génération du rapport PDF d'une analyse (données stockées côté serveur)."""
import hashlib
import json
from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

NAVY = colors.HexColor("#0b2545")
TEAL = colors.HexColor("#0ea5a4")
LIGHT = colors.HexColor("#eef4fb")
MUTED = colors.HexColor("#5b6b82")


def _s(v):
    return "" if v is None else str(v)


def _fmt_alleles(values):
    if not values:
        return "—"
    return "/".join(str(int(x)) if float(x).is_integer() else str(x) for x in values)


def fingerprint(analysis):
    """Empreinte SHA-256 canonique du contenu de l'analyse (lien PDF ↔ QR ↔ interface)."""
    payload = {
        "id": analysis.id,
        "verdict": analysis.verdict,
        "identical": analysis.identical, "discordant": analysis.discordant,
        "missing": analysis.missing, "partial": analysis.partial,
        "log10_lr": round(float(analysis.log10_lr or 0.0), 4),
        "p_value": analysis.p_value, "anomaly": analysis.anomaly,
        "hash_a": analysis.hash_a, "hash_b": analysis.hash_b,
        "rows": json.loads(analysis.rows_json) if analysis.rows_json else [],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build_report(analysis, email):
    """Retourne un BytesIO contenant le PDF de l'analyse."""
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm,
                            title="Helixia — Rapport d'analyse", author="Helixia")
    ss = getSampleStyleSheet()
    title = ParagraphStyle("t", parent=ss["Title"], fontSize=20, textColor=NAVY, spaceAfter=2)
    sub = ParagraphStyle("s", parent=ss["Normal"], fontSize=9, textColor=MUTED)
    h = ParagraphStyle("h", parent=ss["Heading2"], fontSize=12, textColor=NAVY, spaceBefore=10, spaceAfter=4)
    normal = ParagraphStyle("n", parent=ss["Normal"], fontSize=9, leading=12)
    verdict_style = ParagraphStyle("v", parent=normal, fontSize=11, textColor=TEAL, spaceAfter=6)
    small = ParagraphStyle("sm", parent=ss["Normal"], fontSize=7.5, leading=10, textColor=MUTED)

    def p(text, style=normal):
        return Paragraph(escape(_s(text)), style)

    story = [p("Helixia", title), p("Rapport d’analyse STR — usage pédagogique", sub), Spacer(1, 6 * mm)]

    info = Table([
        [p("Référence", sub), p(f"#{analysis.id}", normal)],
        [p("Date", sub), p(analysis.created_at.strftime("%d/%m/%Y %H:%M") if analysis.created_at else "—", normal)],
        [p("Compte", sub), p(email, normal)],
    ], colWidths=[32 * mm, 134 * mm], hAlign="LEFT")
    info.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), LIGHT),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d6e6")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story += [info, Spacer(1, 5 * mm), p("Conclusion", h), p(analysis.verdict, verdict_style)]

    kpi = Table([
        [p("Loci identiques", sub), p("Discordants", sub), p("Manquants", sub), p("log10 LR", sub), p("Indice d’anomalie", sub)],
        [p(f"{analysis.identical or 0}/13", normal), p(analysis.discordant or 0, normal), p(analysis.missing or 0, normal),
         p(round(analysis.log10_lr or 0.0, 2), normal), p(f"{analysis.anomaly or 0}/100", normal)],
    ], colWidths=[34 * mm] * 5, hAlign="LEFT")
    kpi.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 1), (-1, 1), LIGHT),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d6e6")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story += [kpi, Spacer(1, 2 * mm),
              p(f"p-valeur (simulation) : {(analysis.p_value or 0.0):.4f} · empreintes profils SHA-256 : {(analysis.hash_a or '')[:16]} / {(analysis.hash_b or '')[:16]}", small),
              p(f"Empreinte SHA-256 du rapport : {fingerprint(analysis)}", small)]

    story += [p("Détail par locus", h)]
    try:
        rows = json.loads(analysis.rows_json) if analysis.rows_json else []
    except (TypeError, ValueError):
        rows = []
    data = [[p("Locus", sub), p("A", sub), p("B", sub), p("Statut", sub), p("LR", sub)]]
    for r in rows:
        lr = r.get("lr", 1.0)
        data.append([p(r.get("locus"), normal), p(_fmt_alleles(r.get("a")), normal),
                     p(_fmt_alleles(r.get("b")), normal), p(r.get("status"), normal),
                     p(f"{lr:.1e}" if lr >= 1000 else f"{lr:.3f}", normal)])
    if len(data) == 1:
        data.append([p("—", normal), p("—", normal), p("—", normal), p("détail non disponible", normal), p("—", normal)])
    tbl = Table(data, colWidths=[28 * mm, 30 * mm, 30 * mm, 38 * mm, 40 * mm], repeatRows=1, hAlign="LEFT")
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d6e6")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story += [tbl]

    try:
        ml_data = json.loads(analysis.ml_json) if analysis.ml_json else {}
    except (TypeError, ValueError):
        ml_data = {}
    if ml_data:
        story += [p("Prédiction IA (forêt aléatoire)", h),
                  p(" · ".join(f"{k} {round(float(v) * 100)} %" for k, v in ml_data.items()), normal)]

    story += [Spacer(1, 6 * mm), p(
        "Limites : fréquences alléliques synthétiques, 13 loci CODIS, parenté non modélisée, "
        "modèles IA entraînés sur données simulées. Résultat pédagogique, non probant juridiquement.", small)]

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 10 * mm, f"Helixia · #{analysis.id} · {fingerprint(analysis)[:16]} · usage pédagogique")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    buf.seek(0)
    return buf
