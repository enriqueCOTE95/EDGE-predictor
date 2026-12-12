"""Auditoría de calibración de mercados por competición y confianza alta.

Solo consume predicciones walk-forward ya calculadas; no entrena ni modifica
el modelo de producción. Cada partido fue pronosticado con datos anteriores.
"""
from __future__ import annotations

import math
from collections import defaultdict

CONFIDENCE_BUCKETS = (16, 17, 18, 19)  # 80-100%, intervalos de 5 pp
MIN_RELIABLE_N = 30


def _add(rows, competition, code, market, probability, actual):
    try:
        p = float(probability)
        y = int(actual)
    except (TypeError, ValueError):
        return
    if not math.isfinite(p) or not 0.0 <= p <= 1.0 or y not in (0, 1):
        return
    rows.append({
        "competition": str(competition or "Sin competición"),
        "competition_code": str(code or ""),
        "market": market,
        "p": p,
        "y": y,
    })


def _collect_rows(predictions):
    rows = []
    for item in predictions:
        competition = item.get("competition")
        code = item.get("competition_code")
        probs = item.get("probabilities") or []
        if len(probs) == 3:
            actual = int(item.get("actual_1x2", -1))
            for index, name in enumerate(("1X2 local", "1X2 empate", "1X2 visitante")):
                _add(rows, competition, code, name, probs[index], int(actual == index))
        for name, value in (item.get("double_chance") or {}).items():
            if isinstance(value, dict):
                _add(rows, competition, code, f"Doble oportunidad {name}",
                     value.get("p"), value.get("y"))
        _add(rows, competition, code, "BTTS Sí",
             item.get("predicted_btts_yes"), item.get("actual_btts_yes"))

        for line, values in (item.get("total_goal_markets") or {}).items():
            _add(rows, competition, code, f"Over total {line}",
                 values.get("over_probability"), values.get("actual_over"))
            _add(rows, competition, code, f"Under total {line}",
                 values.get("under_probability"), values.get("actual_under"))

        for side, lines in (item.get("team_goal_markets") or {}).items():
            side_label = "local" if side == "home" else "visitante"
            for line, values in lines.items():
                _add(rows, competition, code, f"Over goles {side_label} {line}",
                     values.get("over_probability"), values.get("actual_over"))
                _add(rows, competition, code, f"Under goles {side_label} {line}",
                     values.get("under_probability"), values.get("actual_under"))

        for name, values in (item.get("winning_margin_markets") or {}).items():
            _add(rows, competition, code, f"Margen {name}",
                 values.get("p"), values.get("y"))
    return rows


def _stats(rows):
    n = len(rows)
    if not n:
        return {"matches": 0, "mean_probability": None,
                "observed_frequency": None, "calibration_gap": None,
                "brier": None, "log_loss": None}
    eps = 1e-15
    mean_p = sum(x["p"] for x in rows) / n
    observed = sum(x["y"] for x in rows) / n
    brier = sum((x["p"] - x["y"]) ** 2 for x in rows) / n
    log_loss = sum(
        -(x["y"] * math.log(max(eps, x["p"]))
          + (1 - x["y"]) * math.log(max(eps, 1 - x["p"])))
        for x in rows
    ) / n
    return {
        "matches": n,
        "mean_probability": mean_p,
        "observed_frequency": observed,
        "calibration_gap": observed - mean_p,
        "brier": brier,
        "log_loss": log_loss,
    }


def build_competition_market_audit(predictions, *, minimum_reliable_n=MIN_RELIABLE_N):
    """Resume calibración global y por competición para probabilidades >=80%."""
    rows = _collect_rows(predictions)
    by_market = defaultdict(list)
    by_competition_market = defaultdict(list)
    for row in rows:
        by_market[row["market"]].append(row)
        by_competition_market[
            (row["market"], row["competition_code"], row["competition"])
        ].append(row)

    markets = {}
    for market in sorted(by_market):
        market_rows = by_market[market]
        overall_bins = []
        for bucket in CONFIDENCE_BUCKETS:
            selected = [x for x in market_rows if min(19, int(x["p"] * 20)) == bucket]
            if selected:
                stats = _stats(selected)
                stats["range"] = f"{bucket * 5}-{(bucket + 1) * 5}%"
                stats["sample_reliable"] = stats["matches"] >= minimum_reliable_n
                overall_bins.append(stats)

        competitions = []
        keys = sorted(
            (key for key in by_competition_market if key[0] == market),
            key=lambda key: (-len(by_competition_market[key]), key[2], key[1]),
        )
        for key in keys:
            comp_rows = by_competition_market[key]
            bins = []
            for bucket in CONFIDENCE_BUCKETS:
                selected = [x for x in comp_rows if min(19, int(x["p"] * 20)) == bucket]
                if selected:
                    stats = _stats(selected)
                    stats["range"] = f"{bucket * 5}-{(bucket + 1) * 5}%"
                    stats["sample_reliable"] = stats["matches"] >= minimum_reliable_n
                    bins.append(stats)
            competitions.append({
                "competition_code": key[1],
                "competition": key[2],
                **_stats(comp_rows),
                "confidence_bins": bins,
            })
        markets[market] = {
            "overall": _stats(market_rows),
            "overall_confidence_bins": overall_bins,
            "by_competition": competitions,
        }

    return {
        "method": "strict_chronological_walk_forward",
        "matches_evaluated": len(predictions),
        "market_observations": len(rows),
        "confidence_ranges": [f"{b * 5}-{(b + 1) * 5}%" for b in CONFIDENCE_BUCKETS],
        "minimum_reliable_n": minimum_reliable_n,
        "markets": markets,
        "notes": [
            "Los pronósticos proceden de walk-forward cronológico; no se usa el resultado del partido para predecirlo.",
            "Frecuencia observada menos probabilidad media: gap negativo significa sobreestimación.",
            "Las celdas con menos del mínimo de observaciones son exploratorias y no deben usarse para ajustar el modelo.",
            "La auditoría es diagnóstica; no cambia probabilidades ni mercados de producción.",
        ],
    }
