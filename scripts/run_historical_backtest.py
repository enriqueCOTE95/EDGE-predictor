"""Ejecuta y resume el backtest cronológico sobre el histórico protegido."""
import json
import sys
from pathlib import Path

# Permite ejecutar el script desde scripts/ sin perder los módulos de la raíz.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from historical_analysis import parse_history_csv
from model_validation import walk_forward_backtest

path = Path("data/football_history.csv")
if not path.exists():
    raise SystemExit(f"No se encontró el histórico: {path}")

frame = parse_history_csv(path.read_text(encoding="utf-8-sig"))
print(f"PARTIDOS_HISTORICOS_VALIDOS={len(frame)}")
result = walk_forward_backtest(
    frame,
    min_team_matches=5,
    max_team_matches=10,
    min_competition_matches=5,
)
summary = {k: v for k, v in result.items() if k != "predictions"}
print("BACKTEST_SUMMARY_JSON=" + json.dumps(summary, ensure_ascii=False, sort_keys=True))
if result.get("matches_evaluated", 0) < 100:
    raise SystemExit("Muestra de evaluación inferior a 100 partidos; revisar cobertura antes de interpretar.")
