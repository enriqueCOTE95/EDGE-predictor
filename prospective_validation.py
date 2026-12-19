"""Registro prospectivo de variantes coherentes de la matriz de marcadores.

Las probabilidades de cada mercado de una variante se derivan de una sola
matriz conjunta. No se mezcla el selector experimental por familias.
"""
from __future__ import annotations
import csv, io, json, math
from datetime import datetime, timezone

import numpy as np
from joint_scoreline_calibration import poisson_pmf, derive_markets
from two_band_scoreline_calibration import scoreline_distribution_two_band

PATH = "data/football_prospective_validation.csv"
FIELDS = ["record_key","fixture_record_key","source_match_id","competition","kickoff_utc",
          "home_team","away_team","generated_at_utc","model_id","model_version",
          "home_lambda","away_lambda","probabilities_json","snapshot_status",
          "actual_home_score","actual_away_score","evaluated_at_utc"]

MODELS = (
    ("poisson_raw", "Matriz Poisson original v1"),
    ("two_band", "Dos bandas congeladas T_baja=2.60, T_alta=1.60 v1"),
    ("multiobjective", "Temperatura multiobjetivo congelada T=1.45 v1"),
)

def _read(content):
    if not content:
        return []
    return [{k:(v or "") for k,v in row.items()} for row in csv.DictReader(io.StringIO(content))
            if row.get("record_key")]

def _write(rows):
    out=io.StringIO()
    w=csv.DictWriter(out, fieldnames=FIELDS, extrasaction="ignore")
    w.writeheader()
    for row in sorted(rows,key=lambda x:(x.get("kickoff_utc",""),x.get("model_id",""))):
        w.writerow({k:row.get(k,"") for k in FIELDS})
    return out.getvalue()

def _matrix(home_rate, away_rate, model):
    if model == "two_band":
        return scoreline_distribution_two_band(home_rate, away_rate, 2.60, 1.60, 10)
    hp=np.asarray(poisson_pmf(home_rate,10),dtype=float)
    ap=np.asarray(poisson_pmf(away_rate,10),dtype=float)
    base=np.outer(hp,ap)
    if model == "multiobjective":
        z=np.log(np.maximum(base,1e-300))/1.45
        z-=np.max(z)
        m=np.exp(z)
        return m/m.sum()
    return base

def _metrics(matrix):
    markets=derive_markets(matrix.tolist())
    return {
        "1x2": markets["1x2"],
        "btts_yes": markets["btts_yes"],
        "over_2_5": markets["total_goals"]["2.5"]["over"],
        "under_2_5": markets["total_goals"]["2.5"]["under"],
        "total_goals": markets["total_goals"],
        "double_chance": markets["double_chance"],
        "dnb_home_decisive": markets["dnb_home_decisive"],
        "team_goals": markets["team_goals"],
        "winning_margin": markets["winning_margin"],
    }

def build_prospective_ledger(baseline_csv, existing_csv="", now=None):
    """Materializa solo snapshots cuyo baseline original nació antes del kickoff.

    El ledger conserva probabilidades originales; la evaluación añade únicamente
    marcador y fecha de evaluación. Las versiones se identifican por partido/modelo.
    """
    now_dt=now or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        raise ValueError("now debe incluir zona horaria")
    now_text=now_dt.astimezone(timezone.utc).isoformat()
    rows=_read(existing_csv)
    by_key={r["record_key"]:r for r in rows}
    for base in _read(baseline_csv):
        try:
            kickoff=datetime.fromisoformat(base["kickoff_utc"].replace("Z","+00:00"))
            generated=datetime.fromisoformat(base["generated_at_utc"].replace("Z","+00:00"))
            hl=float(base["home_lambda"]); al=float(base["away_lambda"])
            if generated.tzinfo is None or kickoff.tzinfo is None or generated >= kickoff:
                continue
            if not math.isfinite(hl) or not math.isfinite(al) or hl<=0 or al<=0:
                continue
        except (KeyError,TypeError,ValueError):
            continue
        for model_id,model_version in MODELS:
            key=f'{base["record_key"]}|{model_id}|{model_version}'
            if key not in by_key:
                matrix=_matrix(hl,al,model_id)
                probs=_metrics(matrix)
                if not math.isclose(float(matrix.sum()),1.0,rel_tol=1e-10,abs_tol=1e-10):
                    raise ValueError("La matriz prospectiva no suma uno")
                by_key[key]={
                    "record_key":key,"fixture_record_key":base.get("fixture_record_key",""),
                    "source_match_id":base.get("source_match_id",""),
                    "competition":base.get("competition",""),"kickoff_utc":base.get("kickoff_utc",""),
                    "home_team":base.get("home_team",""),"away_team":base.get("away_team",""),
                    "generated_at_utc":base.get("generated_at_utc",""),"model_id":model_id,
                    "model_version":model_version,"home_lambda":hl,"away_lambda":al,
                    "probabilities_json":json.dumps(probs,separators=(",",":")),
                    "snapshot_status":"PENDING","actual_home_score":"","actual_away_score":"",
                    "evaluated_at_utc":"",
                }
            row=by_key[key]
            # La etiqueta del baseline solo aporta resultado posterior, nunca cambia
            # la predicción guardada. Los voids no se puntúan.
            if row["snapshot_status"]=="PENDING":
                status=base.get("snapshot_status","")
                if status=="EVALUATED":
                    try:
                        hg=int(base["actual_home_score"]); ag=int(base["actual_away_score"])
                    except (KeyError,TypeError,ValueError):
                        continue
                    row["snapshot_status"]="EVALUATED"
                    row["actual_home_score"]=str(hg); row["actual_away_score"]=str(ag)
                    row["evaluated_at_utc"]=base.get("evaluated_at_utc") or now_text
                elif status=="VOID":
                    row["snapshot_status"]="VOID"
                    row["evaluated_at_utc"]=base.get("evaluated_at_utc") or now_text
    return _write(list(by_key.values()))

# Sync trigger: keep the development-only live ledger refreshed after rollout.
