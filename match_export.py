"""Exportación integral de EDGE V2 con diseño compacto alineado a la interfaz."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.page import PageMargins

from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
)


NAVY = "17365D"
PALE = "EAF0F6"
LINE = "D9E1EA"
TEXT = "243447"


def market_rows(p):
    rows = [
        ("1X2", "Victoria local", p.get("home_win")),
        ("1X2", "Empate", p.get("draw")),
        ("1X2", "Victoria visitante", p.get("away_win")),
        ("Doble oportunidad", "1X", p.get("double_chance_1x")),
        ("Doble oportunidad", "X2", p.get("double_chance_x2")),
        ("Doble oportunidad", "12", p.get("double_chance_12")),
        ("DNB", "Gana local si no hay empate", p.get("dnb_home_win_if_decisive")),
        ("DNB", "Gana visitante si no hay empate", p.get("dnb_away_win_if_decisive")),
        ("DNB", "Devolución por empate", p.get("dnb_draw_refund")),
        ("Ambos anotan", "Sí", p.get("btts_yes")),
        ("Ambos anotan", "No", p.get("btts_no")),
    ]
    for line, vals in (p.get("total_goals_markets") or {}).items():
        rows.extend([
            ("Goles totales", "Over gana " + str(line), vals.get("over")),
            ("Goles totales", "Under gana " + str(line), vals.get("under")),
        ])
        if vals.get("push") is not None and float(vals.get("push") or 0) > 0:
            rows.append(("Goles totales", "Push / devolución " + str(line), vals.get("push")))
    for side, label in (("home", "Goles local"), ("away", "Goles visitante")):
        for line, vals in (p.get("team_goals_markets") or {}).get(side, {}).items():
            rows.extend([
                (label, "Over gana " + str(line), vals.get("over")),
                (label, "Under gana " + str(line), vals.get("under")),
            ])
            if vals.get("push") is not None and float(vals.get("push") or 0) > 0:
                rows.append((label, "Push / devolución " + str(line), vals.get("push")))
    for side, label in (("home", "Gana local"), ("draw", "Empate"), ("away", "Gana visitante")):
        vals = (p.get("win_margin_markets") or {}).get(side, {})
        if isinstance(vals, dict):
            rows.extend([("Margen", label + " · " + str(k), v) for k, v in vals.items()])
        elif vals is not None:
            rows.append(("Margen", label, vals))
    return [(a, b, float(c)) for a, b, c in rows if c is not None]


def score_rows(p):
    rows = p.get("scoreline_matrix") or p.get("top_scorelines") or []
    return sorted(rows, key=lambda x: -float(x.get("probability", 0)))


def _style_sheet(ws, widths=None):
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 90
    ws.freeze_panes = "A2"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins = PageMargins(left=0.22, right=0.22, top=0.35, bottom=0.35, header=0.12, footer=0.12)
    ws.sheet_properties.tabColor = NAVY
    ws.row_dimensions[1].height = 20
    for cell in ws[1]:
        cell.font = Font(name="Aptos", size=9, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.alignment = Alignment(vertical="center", horizontal="left")
    thin = Side(style="hair", color=LINE)
    for row in ws.iter_rows(min_row=2):
        ws.row_dimensions[row[0].row].height = 16
        for cell in row:
            cell.font = Font(name="Aptos", size=9, color=TEXT)
            cell.alignment = Alignment(vertical="center", wrap_text=False)
            cell.border = Border(bottom=thin)
            if cell.row % 2 == 0:
                cell.fill = PatternFill("solid", fgColor="F7F9FC")
    if widths:
        for col, width in widths.items():
            ws.column_dimensions[col].width = width
    else:
        for col in ws.columns:
            letter = get_column_letter(col[0].column)
            width = min(max(max(len(str(c.value or "")) for c in col) + 2, 11), 38)
            ws.column_dimensions[letter].width = width


def build_match_excel(meta, p):
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws.append(["EDGE V2  |  PRONÓSTICO COMPLETO"])
    ws.append(["Partido", str(meta.get("home_team", "")) + " vs " + str(meta.get("away_team", ""))])
    info = [
        ("Competición", meta.get("competition")), ("País", meta.get("country")),
        ("Fecha (México)", meta.get("kickoff_mexico")), ("Estado", meta.get("status")),
        ("Sede", meta.get("venue")), ("Fuente", meta.get("source")),
        ("ID fuente", meta.get("source_match_id")), ("Captura", meta.get("generated_at")),
        ("Modelo", meta.get("model_version", "Poisson experimental")),
        ("λ local", p.get("home_lambda")), ("λ visitante", p.get("away_lambda")),
        ("Goles esperados", p.get("expected_total")),
    ]
    # Dos pares de campos por fila: resumen compacto, como la ficha web.
    ws.append(["Dato", "Valor", "Dato", "Valor"])
    for i in range(0, len(info), 2):
        left = info[i]
        right = info[i + 1] if i + 1 < len(info) else ("", "")
        ws.append([left[0], "" if left[1] is None else left[1],
                   right[0], "" if right[1] is None else right[1]])
    ws.append(["Nota", "Probabilidades experimentales; no son garantías ni cuotas reales.", "", ""])
    _style_sheet(ws, {"A": 22, "B": 31, "C": 22, "D": 31})
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=4)
    ws["A1"].font = Font(name="Aptos Display", size=13, bold=True, color="FFFFFF")
    ws.row_dimensions[1].height = 25
    for row in range(2, ws.max_row + 1):
        for col in (1, 3):
            ws.cell(row, col).font = Font(name="Aptos", size=9, bold=True, color=NAVY)

    markets = wb.create_sheet("Mercados")
    markets.append(["Familia", "Mercado / selección", "Probabilidad"])
    for family, market, prob in market_rows(p):
        markets.append([family, market, prob])
        markets.cell(markets.max_row, 3).number_format = "0.00%"
    _style_sheet(markets, {"A": 25, "B": 39, "C": 17})
    for row in range(2, markets.max_row + 1):
        markets.cell(row, 3).alignment = Alignment(horizontal="right", vertical="center")
        markets.cell(row, 3).font = Font(name="Aptos", size=9, bold=True, color=NAVY)

    scores = wb.create_sheet("Marcadores")
    scores.append(["Goles local", "Goles visitante", "Marcador", "Probabilidad"])
    for item in score_rows(p):
        if item.get("home") is not None and item.get("away") is not None:
            scores.append([
                item["home"], item["away"],
                str(item["home"]) + " - " + str(item["away"]),
                float(item.get("probability", 0)),
            ])
            scores.cell(scores.max_row, 4).number_format = "0.00%"
    _style_sheet(scores, {"A": 15, "B": 17, "C": 18, "D": 19})
    for row in range(2, scores.max_row + 1):
        scores.cell(row, 4).alignment = Alignment(horizontal="right", vertical="center")

    if p.get("scoreline_matrix"):
        matrix = wb.create_sheet("Matriz 0-6")
        matrix.append(["Local / Visitante"] + list(range(7)))
        lookup = {(x["home"], x["away"]): x["probability"] for x in p["scoreline_matrix"]}
        for hg in range(7):
            matrix.append([hg] + [float(lookup.get((hg, ag), 0)) for ag in range(7)])
            for col in range(2, 9):
                matrix.cell(matrix.max_row, col).number_format = "0.00%"
        _style_sheet(matrix, {"A": 22, **{get_column_letter(i): 12 for i in range(2, 9)}})
        for row in range(2, matrix.max_row + 1):
            for col in range(2, 9):
                matrix.cell(row, col).alignment = Alignment(horizontal="center", vertical="center")
    output = BytesIO()
    wb.save(output)
    return output.getvalue()


def build_match_pdf(meta, p):
    output = BytesIO()
    doc = SimpleDocTemplate(
        output, pagesize=landscape(A4),
        rightMargin=7*mm, leftMargin=7*mm, topMargin=6*mm, bottomMargin=6*mm,
        title="EDGE V2 - Pronóstico completo",
        author="EDGE V2",
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="EdgeTitle", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=13, leading=15, alignment=0, textColor=colors.HexColor("#17365D"),
        spaceBefore=0, spaceAfter=2,
    ))
    styles.add(ParagraphStyle(
        name="EdgeSub", parent=styles["Heading2"], fontName="Helvetica-Bold",
        fontSize=8.5, leading=10, textColor=colors.HexColor("#17365D"),
        spaceBefore=3, spaceAfter=2,
    ))
    styles.add(ParagraphStyle(
        name="EdgeSmall", parent=styles["BodyText"], fontSize=7,
        leading=8, spaceBefore=0, spaceAfter=0,
    ))
    story = [
        Paragraph("EDGE V2  |  PRONÓSTICO COMPLETO", styles["EdgeTitle"]),
        Paragraph(
            "{} vs {}".format(meta.get("home_team", ""), meta.get("away_team", "")),
            ParagraphStyle("MatchName", parent=styles["Heading2"], fontSize=10, leading=11,
                           textColor=colors.HexColor("#243447"), spaceBefore=0, spaceAfter=2)
        ),
        Paragraph(
            "{}  ·  {}  ·  {}  ·  Estado: {}".format(
                meta.get("competition", ""), meta.get("country", ""),
                meta.get("kickoff_mexico", ""), meta.get("status", "N/D")
            ),
            styles["EdgeSmall"],
        ),
        Spacer(1, 2*mm),
    ]

    summary_data = [
        ["λ local", str(p.get("home_lambda", "N/D")),
         "λ visitante", str(p.get("away_lambda", "N/D")),
         "Goles esperados", str(p.get("expected_total", "N/D")),
         "Modelo", str(meta.get("model_version", "Poisson experimental"))],
        ["Fuente", str(meta.get("source", "N/D")),
         "ID", str(meta.get("source_match_id", "N/D")),
         "Captura", str(meta.get("generated_at", "N/D")),
         "Sede", str(meta.get("venue", "N/D"))],
    ]
    summary = Table(summary_data, colWidths=[20*mm, 25*mm, 24*mm, 25*mm, 28*mm, 25*mm, 20*mm, 58*mm])
    summary.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,-1), colors.HexColor("#F3F6FA")),
        ("TEXTCOLOR", (0,0), (-1,-1), colors.HexColor("#243447")),
        ("FONTNAME", (0,0), (-1,-1), "Helvetica"),
        ("FONTSIZE", (0,0), (-1,-1), 6.7),
        ("FONTNAME", (0,0), (-1,-1), "Helvetica"),
        ("FONTNAME", (0,0), (0,-1), "Helvetica-Bold"),
        ("FONTNAME", (2,0), (2,-1), "Helvetica-Bold"),
        ("FONTNAME", (4,0), (4,-1), "Helvetica-Bold"),
        ("FONTNAME", (6,0), (6,-1), "Helvetica-Bold"),
        ("GRID", (0,0), (-1,-1), 0.25, colors.HexColor("#D9E1EA")),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ("LEFTPADDING", (0,0), (-1,-1), 3),
        ("RIGHTPADDING", (0,0), (-1,-1), 3),
        ("TOPPADDING", (0,0), (-1,-1), 2),
        ("BOTTOMPADDING", (0,0), (-1,-1), 2),
    ]))
    story.extend([summary, Paragraph("Todos los mercados", styles["EdgeSub"])])

    market_data = [["Familia", "Mercado / selección", "Probabilidad"]]
    market_data.extend([[a, b, "{:.2%}".format(c)] for a, b, c in market_rows(p)])
    market_table = Table(market_data, colWidths=[52*mm, 145*mm, 28*mm], repeatRows=1, hAlign="LEFT")
    market_table.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#17365D")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("FONTNAME", (0,0), (-1,-1), "Helvetica"),
        ("FONTNAME", (2,1), (2,-1), "Helvetica-Bold"),
        ("TEXTCOLOR", (2,1), (2,-1), colors.HexColor("#17365D")),
        ("FONTSIZE", (0,0), (-1,-1), 6.8),
        ("GRID", (0,0), (-1,-1), 0.22, colors.HexColor("#D9E1EA")),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, colors.HexColor("#F7F9FC")]),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ("LEFTPADDING", (0,0), (-1,-1), 4),
        ("RIGHTPADDING", (0,0), (-1,-1), 4),
        ("TOPPADDING", (0,0), (-1,-1), 1.8),
        ("BOTTOMPADDING", (0,0), (-1,-1), 1.8),
    ]))
    story.append(market_table)

    exact = []
    for item in score_rows(p):
        if item.get("home") is not None and item.get("away") is not None:
            exact.append((int(item["home"]), int(item["away"]), float(item.get("probability", 0))))
    if exact:
        story.append(Paragraph("Marcadores exactos", styles["EdgeSub"]))
        # Matriz compacta local x visitante; concentra los 49 marcadores en una tabla pequeña.
        max_home = max(x[0] for x in exact)
        max_away = max(x[1] for x in exact)
        lookup = {(h, a): prob for h, a, prob in exact}
        matrix_data = [["Local \\ Visitante"] + [str(a) for a in range(max_away + 1)]]
        for h in range(max_home + 1):
            matrix_data.append([str(h)] + [
                "{:.1%}".format(lookup[(h, a)]) if (h, a) in lookup else "—"
                for a in range(max_away + 1)
            ])
        widths = [24*mm] + [min(14*mm, 150*mm/max(1, max_away+1))] * (max_away + 1)
        score_table = Table(matrix_data, colWidths=widths, repeatRows=1, hAlign="LEFT")
        score_table.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#17365D")),
            ("TEXTCOLOR", (0,0), (-1,0), colors.white),
            ("BACKGROUND", (0,1), (0,-1), colors.HexColor("#EAF0F6")),
            ("FONTNAME", (0,0), (-1,-1), "Helvetica"),
            ("FONTSIZE", (0,0), (-1,-1), 6.1),
            ("ALIGN", (0,0), (-1,-1), "CENTER"),
            ("GRID", (0,0), (-1,-1), 0.2, colors.HexColor("#D9E1EA")),
            ("LEFTPADDING", (0,0), (-1,-1), 2),
            ("RIGHTPADDING", (0,0), (-1,-1), 2),
            ("TOPPADDING", (0,0), (-1,-1), 1.5),
            ("BOTTOMPADDING", (0,0), (-1,-1), 1.5),
        ]))
        story.append(score_table)

    story.extend([
        Spacer(1, 2*mm),
        Paragraph(
            "Nota: probabilidades experimentales del modelo; no son garantías, cuotas ofrecidas ni recomendaciones. "
            "Generado: {}".format(meta.get("generated_at", "N/D")),
            styles["EdgeSmall"],
        ),
    ])
    doc.build(story)
    return output.getvalue()
