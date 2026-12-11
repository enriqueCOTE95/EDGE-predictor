"""Inventario de cobertura del historial EDGE para planear enriquecimiento de alineaciones."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from historical_analysis import parse_history_csv

SOURCE = ROOT / "data" / "football_history.csv"
OUT_JSON = ROOT / "reports" / "lineup_data_inventory.json"
OUT_MD = ROOT / "reports" / "lineup_data_inventory.md"


def main():
    frame = parse_history_csv(SOURCE.read_text(encoding="utf-8-sig"))
    if frame.empty:
        raise RuntimeError("El historial no contiene partidos finalizados válidos.")

    frame["year"] = frame["kickoff_dt"].dt.year.astype(int)
    frame["competition_key"] = frame["Código competición"].fillna("").astype(str)
    frame["competition_name"] = frame["Competición"].fillna("").astype(str)

    competitions = []
    for (code, name), group in frame.groupby(
        ["competition_key", "competition_name"], dropna=False
    ):
        competitions.append({
            "code": code,
            "name": name,
            "matches": int(len(group)),
            "teams": int(set(group["ID equipo local"].astype(str)).union(
                set(group["ID equipo visitante"].astype(str))).__len__()),
            "first_kickoff": group["kickoff_dt"].min().isoformat(),
            "last_kickoff": group["kickoff_dt"].max().isoformat(),
            "years": sorted(int(x) for x in group["year"].unique()),
        })
    competitions.sort(key=lambda x: (-x["matches"], x["code"], x["name"]))

    yearly = []
    for year, group in frame.groupby("year"):
        yearly.append({
            "year": int(year),
            "matches": int(len(group)),
            "competitions": int(group["competition_key"].nunique()),
        })

    report = {
        "dataset_matches": int(len(frame)),
        "first_kickoff": frame["kickoff_dt"].min().isoformat(),
        "last_kickoff": frame["kickoff_dt"].max().isoformat(),
        "competition_count": len(competitions),
        "yearly": yearly,
        "competitions": competitions,
        "available_fields": list(frame.columns),
        "lineups_or_injuries_present_in_source": False,
        "join_warning": (
            "El historial actual procede de football-data.org. No contiene fixture IDs "
            "de API-Football ni lineups, player IDs, lesiones o suspensiones. "
            "Cualquier cruce con API-Football necesitará una tabla de correspondencia "
            "validada por fecha, competición y equipos; no unir solo por nombres."
        ),
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# EDGE V2 — Inventario del historial para alineaciones y ausencias",
        "",
        f"- Partidos finalizados: **{len(frame):,}**",
        f"- Periodo: **{report['first_kickoff']}** a **{report['last_kickoff']}**",
        f"- Competiciones distintas: **{len(competitions)}**",
        "- Alineaciones/lesiones incluidas en el CSV actual: **No**",
        "",
        "## Partidos por año",
        "",
        "| Año | Partidos | Competiciones |",
        "|---:|---:|---:|",
    ]
    for item in yearly:
        lines.append(f"| {item['year']} | {item['matches']} | {item['competitions']} |")
    lines.extend([
        "",
        "## Competiciones disponibles",
        "",
        "| Código | Competición | Partidos | Equipos | Primer partido | Último partido |",
        "|---|---|---:|---:|---|---|",
    ])
    for item in competitions:
        lines.append(
            f"| {item['code']} | {item['name']} | {item['matches']} | {item['teams']} | "
            f"{item['first_kickoff'][:10]} | {item['last_kickoff'][:10]} |"
        )
    lines.extend([
        "",
        "## Implicación técnica",
        "",
        report["join_warning"],
        "",
        "Este inventario no consulta API-Football ni consume solicitudes externas. "
        "Sirve para definir qué competiciones mapear y priorizar antes de pedir datos.",
    ])
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"INVENTORY_MATCHES={len(frame)}")
    print(f"INVENTORY_COMPETITIONS={len(competitions)}")
    print(f"INVENTORY_JSON={OUT_JSON}")
    print(f"INVENTORY_MARKDOWN={OUT_MD}")


if __name__ == "__main__":
    main()

# Inventory report is included in the CI artifact by the updated workflow.
