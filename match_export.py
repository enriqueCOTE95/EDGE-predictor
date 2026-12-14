from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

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
        ("Ambos anotan", "Sí", p.get("btts_yes")),
        ("Ambos anotan", "No", p.get("btts_no")),
    ]
    for line, vals in (p.get("total_goals_markets") or {}).items():
        rows.extend([("Goles totales", "Over " + str(line), vals.get("over")), ("Goles totales", "Under " + str(line), vals.get("under"))])
    for side, label in (("home", "Goles local"), ("away", "Goles visitante")):
        for line, vals in (p.get("team_goals_markets") or {}).get(side, {}).items():
            rows.extend([(label, "Over " + str(line), vals.get("over")), (label, "Under " + str(line), vals.get("under"))])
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

def build_match_excel(meta, p):
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws.append(["EDGE V2 · PRONÓSTICO COMPLETO"])
    ws.append(["Partido", str(meta.get("home_team","")) + " vs " + str(meta.get("away_team",""))])
    for k, v in [
        ("Competición", meta.get("competition")), ("País", meta.get("country")),
        ("Fecha y hora (México)", meta.get("kickoff_mexico")), ("Estado", meta.get("status")),
        ("Sede", meta.get("venue")), ("Proveedor", meta.get("source")),
        ("ID proveedor", meta.get("source_match_id")), ("Captura", meta.get("generated_at")),
        ("Versión del modelo", meta.get("model_version", "Poisson experimental")),
        ("Lambda local", p.get("home_lambda")), ("Lambda visitante", p.get("away_lambda")),
        ("Goles esperados", p.get("expected_total")),
    ]:
        ws.append([k, "" if v is None else v])
    ws.append(["Nota", "Probabilidades experimentales; no son garantías ni cuotas reales."])
    markets = wb.create_sheet("Todos los mercados")
    markets.append(["Familia", "Mercado / selección", "Probabilidad"])
    for family, market, prob in market_rows(p):
        markets.append([family, market, prob])
        markets.cell(markets.max_row, 3).number_format = "0.00%"
    scores = wb.create_sheet("Marcadores exactos")
    scores.append(["Goles local", "Goles visitante", "Marcador", "Probabilidad"])
    for item in score_rows(p):
        if item.get("home") is not None and item.get("away") is not None:
            scores.append([item["home"], item["away"], str(item["home"]) + " - " + str(item["away"]), float(item.get("probability", 0))])
            scores.cell(scores.max_row, 4).number_format = "0.00%"
    if p.get("scoreline_matrix"):
        matrix = wb.create_sheet("Matriz 0 a 6")
        lookup = {(x["home"], x["away"]): x["probability"] for x in p["scoreline_matrix"]}
        matrix.append(["Local / Visitante"] + list(range(7)))
        for hg in range(7):
            matrix.append([hg] + [float(lookup.get((hg, ag), 0)) for ag in range(7)])
            for col in range(2, 9):
                matrix.cell(matrix.max_row, col).number_format = "0.00%"
    for sheet in wb.worksheets:
        sheet.freeze_panes = "A2"
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="17365D")
        for col in sheet.columns:
            letter = get_column_letter(col[0].column)
            sheet.column_dimensions[letter].width = min(max(max(len(str(c.value or "")) for c in col) + 2, 14), 48)
    output = BytesIO()
    wb.save(output)
    return output.getvalue()

def build_match_pdf(meta, p):
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=landscape(A4), rightMargin=12*mm, leftMargin=12*mm, topMargin=12*mm, bottomMargin=12*mm)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("EDGE V2 · PRONÓSTICO COMPLETO", styles["Title"]),
        Paragraph(str(meta.get("home_team","")) + " vs " + str(meta.get("away_team","")), styles["Heading1"]),
        Paragraph("{} · {} · {}".format(meta.get("competition",""), meta.get("country",""), meta.get("kickoff_mexico","")), styles["Normal"]),
        Spacer(1, 4*mm),
    ]
    summary = [
        ["Estado", str(meta.get("status","N/D")), "Modelo", str(meta.get("model_version","Poisson experimental"))],
        ["Lambda local", str(p.get("home_lambda","N/D")), "Lambda visitante", str(p.get("away_lambda","N/D"))],
        ["Goles esperados", str(p.get("expected_total","N/D")), "Captura", str(meta.get("generated_at","N/D"))],
    ]
    t = Table(summary, colWidths=[35*mm, 85*mm, 40*mm, 95*mm])
    t.setStyle(TableStyle([("GRID",(0,0),(-1,-1),0.3,colors.lightgrey),("BACKGROUND",(0,0),(-1,-1),colors.whitesmoke),("FONTSIZE",(0,0),(-1,-1),8),("PADDING",(0,0),(-1,-1),5)]))
    story.extend([t, Spacer(1, 4*mm), Paragraph("Todos los mercados", styles["Heading2"])])
    data = [["Familia", "Mercado / selección", "Probabilidad"]]
    data.extend([[a, b, "{:.2%}".format(c)] for a, b, c in market_rows(p)])
    table = Table(data, colWidths=[60*mm, 155*mm, 35*mm], repeatRows=1)
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#17365D")),("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),0.25,colors.lightgrey),("FONTSIZE",(0,0),(-1,-1),7),("PADDING",(0,0),(-1,-1),3)]))
    story.extend([table, Spacer(1, 4*mm), Paragraph("Marcadores exactos", styles["Heading2"])])
    score_data = [["Marcador", "Probabilidad"]]
    for item in score_rows(p):
        if item.get("home") is not None and item.get("away") is not None:
            score_data.append([str(item["home"]) + " - " + str(item["away"]), "{:.2%}".format(float(item.get("probability",0)))])
    if len(score_data) == 1:
        score_data.append(["No disponible", "N/D"])
    score_table = Table(score_data, colWidths=[55*mm, 55*mm], repeatRows=1)
    score_table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#17365D")),("TEXTCOLOR",(0,0),(-1,0),colors.white),("GRID",(0,0),(-1,-1),0.25,colors.lightgrey),("FONTSIZE",(0,0),(-1,-1),7),("PADDING",(0,0),(-1,-1),3)]))
    story.extend([score_table, Spacer(1, 3*mm), Paragraph("Nota: probabilidades experimentales del modelo; no son garantías, cuotas ofrecidas ni recomendaciones.", styles["BodyText"])])
    doc.build(story)
    return output.getvalue()
