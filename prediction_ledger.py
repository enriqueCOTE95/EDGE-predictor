"""Registro inmutable de pronósticos prepartido y evaluación posterior."""
from __future__ import annotations

import csv
import io
import math
import json
import hashlib
from datetime import datetime, timezone

import pandas as pd

from historical_analysis import (
    parse_history_csv, team_history, summarize_team, competition_goal_averages,
)
from poisson_engine import predict_match, predict_from_rates

PATH = "data/football_predictions.csv"
MODEL_VERSION = "poisson_baseline_v1"
FIELDS = [
    "record_key", "fixture_record_key", "source", "source_match_id", "competition", "kickoff_utc",
    "home_team", "away_team", "generated_at_utc", "data_cutoff_utc",
    "model_version", "home_lambda", "away_lambda", "expected_total",
    "home_win", "draw", "away_win", "double_chance_1x", "double_chance_x2", "double_chance_12",
    "dnb_home_win", "dnb_draw_refund", "dnb_away_loss", "dnb_home_win_if_decisive", "dnb_away_win_if_decisive", "btts_yes", "btts_no",
    "total_goals_markets_json", "team_goals_markets_json", "win_margin_markets_json", "top_scorelines_json", "exact_scorelines_json",
    "snapshot_status", "actual_home_score", "actual_away_score",
    "evaluated_at_utc", "evaluation_json", "history_fingerprint",
]
UPCOMING = {"SCHEDULED", "TIMED", "NS", "NOT_STARTED"}
FINISHED = {"FINISHED", "AWARDED", "FT", "AET", "PEN", "AOT", "AWD", "WO"}
VOID = {"CANCELLED", "POSTPONED", "CANC", "PST"}


def _utc(value):
    stamp = pd.to_datetime(value, utc=True, errors="coerce")
    return None if pd.isna(stamp) else stamp.to_pydatetime()


def _csv_rows(content):
    if not content:
        return []
    return [
        {field: (row.get(field) or "") for field in FIELDS}
        for row in csv.DictReader(io.StringIO(content))
        if row.get("record_key")
    ]


def _csv_text(rows):
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in sorted(rows, key=lambda x: (x.get("kickoff_utc", ""), x.get("record_key", ""))):
        writer.writerow({field: row.get(field, "") for field in FIELDS})
    return output.getvalue()


def _evaluate(snapshot, fixture, evaluated_at):
    try:
        hg = int(fixture.get("home_score"))
        ag = int(fixture.get("away_score"))
        markets = json.loads(snapshot["total_goals_markets_json"])
        top_scores = json.loads(snapshot["top_scorelines_json"])
        team_markets = json.loads(snapshot.get("team_goals_markets_json") or "{}")
        # Añade líneas asiáticas nuevas a la evaluación de fotos antiguas
        # usando exclusivamente las lambdas congeladas de esa misma foto.
        try:
            frozen = predict_from_rates(
                float(snapshot["home_lambda"]), float(snapshot["away_lambda"])
            )
            for line, values in frozen.get("total_goals_markets", {}).items():
                markets.setdefault(line, values)
            for side, values_by_line in frozen.get("team_goals_markets", {}).items():
                team_markets.setdefault(side, {})
                for line, values in values_by_line.items():
                    team_markets[side].setdefault(line, values)
        except (TypeError, ValueError, KeyError):
            pass
        margin_markets = json.loads(snapshot.get("win_margin_markets_json") or "{}")
        exact_scores = json.loads(snapshot.get("exact_scorelines_json") or "[]")
        p = {key: float(snapshot[key]) for key in ("home_win", "draw", "away_win")}
        predicted = max(p, key=p.get)
        actual = "home_win" if hg > ag else "draw" if hg == ag else "away_win"
        dc_predictions = {
            "1X": float(snapshot.get("double_chance_1x") or (p["home_win"] + p["draw"])) >= 0.5,
            "X2": float(snapshot.get("double_chance_x2") or (p["draw"] + p["away_win"])) >= 0.5,
            "12": float(snapshot.get("double_chance_12") or (p["home_win"] + p["away_win"])) >= 0.5,
        }
        dc_actual = {
            "1X": actual in {"home_win", "draw"},
            "X2": actual in {"away_win", "draw"},
            "12": actual in {"home_win", "away_win"},
        }
        outcomes = {
            "1X2": {"prediction": predicted, "actual": actual, "hit": predicted == actual},
            "double_chance": {
                key: {"predicted": dc_predictions[key], "actual": dc_actual[key], "hit": dc_predictions[key] == dc_actual[key]}
                for key in dc_predictions
            },
            "DNB": {
                "home": {
                    "outcome": "win" if hg > ag else "refund" if hg == ag else "loss",
                    "probabilities": {
                        "win": float(snapshot.get("dnb_home_win") or p["home_win"]),
                        "refund": float(snapshot.get("dnb_draw_refund") or p["draw"]),
                        "loss": float(snapshot.get("dnb_away_loss") or p["away_win"]),
                    },
                },
                "away": {
                    "outcome": "win" if ag > hg else "refund" if hg == ag else "loss",
                    "probabilities": {
                        "win": float(snapshot.get("dnb_away_loss") or p["away_win"]),
                        "refund": float(snapshot.get("dnb_draw_refund") or p["draw"]),
                        "loss": float(snapshot.get("dnb_home_win") or p["home_win"]),
                    },
                },
            },
            "BTTS": {
                "yes_hit": (hg > 0 and ag > 0) == (float(snapshot["btts_yes"]) >= 0.5),
                "predicted_side": "yes" if float(snapshot["btts_yes"]) >= 0.5 else "no",
                "actual_yes": hg > 0 and ag > 0,
            },
            "totals": {},
            "team_totals": {},
            "winning_margin": {},
            "exact_scoreline_hit": any(
                int(item["home"]) == hg and int(item["away"]) == ag for item in exact_scores
            ),
            "top5_scoreline_hit": any(
                int(item["home"]) == hg and int(item["away"]) == ag for item in top_scores
            ),
        }
        total = hg + ag
        for line, probs in markets.items():
            value = float(line)
            if value.is_integer() and total == int(value):
                actual_outcome = "push"
            elif total > math.floor(value):
                actual_outcome = "over"
            else:
                actual_outcome = "under"
            probability_fields = {
                "over": float(probs.get("over", 0.0)),
                "under": float(probs.get("under", 0.0)),
                "push": float(probs.get("push", 0.0)),
            }
            predicted_outcome = max(probability_fields, key=probability_fields.get)
            outcomes["totals"][line] = {
                "actual_outcome": actual_outcome,
                "predicted_outcome": predicted_outcome,
                "hit": actual_outcome == predicted_outcome,
                "probabilities": probability_fields,
            }
        for side, goals in (("home", hg), ("away", ag)):
            side_markets = team_markets.get(side, {})
            outcomes["team_totals"][side] = {}
            for line, probs in side_markets.items():
                value = float(line)
                if value.is_integer() and goals == int(value):
                    actual_outcome = "push"
                elif goals > math.floor(value):
                    actual_outcome = "over"
                else:
                    actual_outcome = "under"
                probability_fields = {
                    "over": float(probs.get("over", 0.0)),
                    "under": float(probs.get("under", 0.0)),
                    "push": float(probs.get("push", 0.0)),
                }
                predicted_outcome = max(probability_fields, key=probability_fields.get)
                outcomes["team_totals"][side][line] = {
                    "actual_outcome": actual_outcome,
                    "predicted_outcome": predicted_outcome,
                    "hit": actual_outcome == predicted_outcome,
                    "probabilities": probability_fields,
                }
        if margin_markets:
            difference = hg - ag
            actual_margin = (
                "draw" if difference == 0
                else ("home_" if difference > 0 else "away_")
                + (str(abs(difference)) if abs(difference) <= 3 else "4+")
            )
            predicted_margin = "draw"
            best_probability = float(margin_markets.get("draw", 0.0))
            for side in ("home", "away"):
                for band, probability in margin_markets.get(side, {}).items():
                    if float(probability) > best_probability:
                        best_probability = float(probability)
                        predicted_margin = side + "_" + band
            outcomes["winning_margin"] = {
                "predicted": predicted_margin,
                "actual": actual_margin,
                "hit": predicted_margin == actual_margin,
                "probabilities": margin_markets,
            }
        return {
            "snapshot_status": "EVALUATED",
            "actual_home_score": str(hg),
            "actual_away_score": str(ag),
            "evaluated_at_utc": evaluated_at,
            "evaluation_json": json.dumps(outcomes, ensure_ascii=False, separators=(",", ":")),
        }
    except (TypeError, ValueError, KeyError, json.JSONDecodeError):
        return {}


def build_prediction_ledger(live_rows, historical_csv, existing_csv="", now=None):
    """Crea una sola fotografía por partido antes del kickoff; jamás recalcula una existente."""
    now_dt = now or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        raise ValueError("now debe incluir zona horaria.")
    now_dt = now_dt.astimezone(timezone.utc)
    now_text = now_dt.isoformat()
    existing = _csv_rows(existing_csv)
    by_key = {row["record_key"]: row for row in existing}
    history = parse_history_csv(historical_csv) if historical_csv else pd.DataFrame()

    for fixture in live_rows:
        fixture_key = fixture.get("record_key")
        if not fixture_key:
            continue
        status = str(fixture.get("status", "")).upper()
        fixture_snapshots = [
            row for row in by_key.values()
            if row.get("fixture_record_key") == fixture_key
        ]
        current = max(
            fixture_snapshots,
            key=lambda row: row.get("generated_at_utc", ""),
            default=None,
        )
        same_kickoff_pending = False

        if current and current.get("snapshot_status") == "PENDING":
            if status in FINISHED:
                evaluated = _evaluate(current, fixture, now_text)
                if evaluated:
                    current.update(evaluated)
                continue
            if status in VOID:
                current["snapshot_status"] = "VOID"
                current["evaluated_at_utc"] = now_text
                current["evaluation_json"] = json.dumps(
                    {"reason": "fixture_" + status.lower()}, ensure_ascii=False
                )
                continue
            if current.get("kickoff_utc") == fixture.get("kickoff_utc"):
                same_kickoff_pending = True
            else:
                # Si el proveedor cambia la fecha, cerramos la versión anterior
                # y creamos una nueva fotografía para el nuevo kickoff.
                current["snapshot_status"] = "VOID"
                current["evaluated_at_utc"] = now_text
                current["evaluation_json"] = json.dumps(
                    {"reason": "fixture_rescheduled", "replacement_kickoff_utc": fixture.get("kickoff_utc", "")},
                    ensure_ascii=False,
                )

        if status not in UPCOMING or fixture.get("sport") != "football" or history.empty:
            continue
        kickoff = _utc(fixture.get("kickoff_utc"))
        if kickoff is None or kickoff <= now_dt:
            continue

        home = team_history(
            history, fixture.get("home_team_id", ""), fixture.get("home_team", ""),
            kickoff.isoformat(), venue="home", limit=5,
        )
        away = team_history(
            history, fixture.get("away_team_id", ""), fixture.get("away_team", ""),
            kickoff.isoformat(), venue="away", limit=5,
        )
        league_home, league_away, _ = competition_goal_averages(
            history, fixture.get("competition", ""), kickoff.isoformat(),
            fixture.get("competition_id", ""),
        )
        prediction = predict_match(
            summarize_team(home), summarize_team(away), league_home, league_away,
            min_team_matches=5,
        )
        if not prediction.get("available"):
            continue

        def history_rows(matches):
            fields = (
                "ID partido", "Fecha UTC", "ID equipo local", "Local",
                "ID equipo visitante", "Visitante", "Goles local", "Goles visitante",
            )
            return [
                {field: str(row.get(field, "")) for field in fields}
                for row in matches.to_dict("records")
            ]

        fingerprint_payload = {
            "home_venue": history_rows(home),
            "away_venue": history_rows(away),
            "league_home_avg": league_home,
            "league_away_avg": league_away,
        }
        history_fingerprint = hashlib.sha256(
            json.dumps(fingerprint_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        if same_kickoff_pending:
            if current.get("history_fingerprint") == history_fingerprint:
                continue
            # Conserva la fotografía anterior para auditoría, pero no deja dos
            # pronósticos vigentes del mismo partido y kickoff.
            current["snapshot_status"] = "VOID"
            current["evaluated_at_utc"] = now_text
            current["evaluation_json"] = json.dumps(
                {"reason": "superseded_by_updated_pre_match_data"},
                ensure_ascii=False,
            )

        snapshot_id = fixture_key + "|" + kickoff.isoformat()
        if snapshot_id in by_key:
            version = 2
            while snapshot_id + "|v" + str(version) in by_key:
                version += 1
            snapshot_id += "|v" + str(version)
        by_key[snapshot_id] = {
            "record_key": snapshot_id,
            "fixture_record_key": fixture_key,
            "source": fixture.get("source", ""),
            "source_match_id": fixture.get("source_match_id", ""),
            "competition": fixture.get("competition", ""),
            "kickoff_utc": fixture.get("kickoff_utc", ""),
            "home_team": fixture.get("home_team", ""),
            "away_team": fixture.get("away_team", ""),
            "generated_at_utc": now_text,
            "data_cutoff_utc": kickoff.isoformat(),
            "model_version": MODEL_VERSION,
            "home_lambda": prediction["home_lambda"],
            "away_lambda": prediction["away_lambda"],
            "expected_total": prediction["expected_total"],
            "home_win": prediction["home_win"],
            "draw": prediction["draw"],
            "away_win": prediction["away_win"],
            "double_chance_1x": prediction["double_chance_1x"],
            "double_chance_x2": prediction["double_chance_x2"],
            "double_chance_12": prediction["double_chance_12"],
            "dnb_home_win": prediction["dnb_home_win"],
            "dnb_draw_refund": prediction["dnb_draw_refund"],
            "dnb_away_loss": prediction["dnb_away_loss"],
            "dnb_home_win_if_decisive": prediction["dnb_home_win_if_decisive"],
            "dnb_away_win_if_decisive": prediction["dnb_away_win_if_decisive"],
            "btts_yes": prediction["btts_yes"],
            "btts_no": prediction["btts_no"],
            "total_goals_markets_json": json.dumps(
                prediction["total_goals_markets"], separators=(",", ":")
            ),
            "team_goals_markets_json": json.dumps(
                prediction["team_goals_markets"], separators=(",", ":")
            ),
            "win_margin_markets_json": json.dumps(
                prediction["win_margin_markets"], separators=(",", ":")
            ),
            "top_scorelines_json": json.dumps(
                prediction["top_scorelines"], separators=(",", ":")
            ),
            "exact_scorelines_json": json.dumps(
                prediction["exact_scorelines"], separators=(",", ":")
            ),
            "snapshot_status": "PENDING",
            "actual_home_score": "",
            "actual_away_score": "",
            "evaluated_at_utc": "",
            "evaluation_json": "",
            "history_fingerprint": history_fingerprint,
        }

    return _csv_text(list(by_key.values()))
