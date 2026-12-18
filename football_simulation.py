"""Simulación Monte Carlo de marcadores a partir de una matriz probabilística.

La simulación no crea información nueva: muestrea la distribución del modelo.
Se reportan por separado probabilidades exactas y frecuencias Monte Carlo.
"""
from __future__ import annotations

from collections import Counter
import bisect
import math
import random


def _validated_distribution(scoreline_matrix):
    if not isinstance(scoreline_matrix, (list, tuple)) or not scoreline_matrix:
        raise ValueError("Se requiere una matriz de marcadores no vacía.")

    outcomes = []
    total = 0.0
    for item in scoreline_matrix:
        try:
            home = int(item["home"])
            away = int(item["away"])
            probability = float(item["probability"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Cada marcador debe incluir home, away y probability válidos.") from exc
        if home < 0 or away < 0:
            raise ValueError("Los goles no pueden ser negativos.")
        if not math.isfinite(probability) or probability < 0:
            raise ValueError("Las probabilidades deben ser finitas y no negativas.")
        outcomes.append((home, away, probability))
        total += probability

    if not math.isfinite(total) or not math.isclose(total, 1.0, rel_tol=1e-8, abs_tol=1e-8):
        raise ValueError(f"La matriz debe sumar 1; suma observada: {total:.12f}.")
    if total <= 0:
        raise ValueError("La matriz no contiene masa probabilística.")
    return outcomes


def _wilson_interval(successes, trials, z=1.959963984540054):
    """Intervalo Wilson del 95% para una proporción binomial."""
    if trials <= 0:
        raise ValueError("El número de simulaciones debe ser positivo.")
    p = successes / trials
    z2 = z * z
    denominator = 1.0 + z2 / trials
    center = (p + z2 / (2.0 * trials)) / denominator
    radius = z * math.sqrt((p * (1.0 - p) / trials) + z2 / (4.0 * trials * trials)) / denominator
    return [max(0.0, center - radius), min(1.0, center + radius)]


def exact_distribution(scoreline_matrix):
    """Resume la distribución completa sin error Monte Carlo."""
    outcomes = _validated_distribution(scoreline_matrix)
    home_win = draw = away_win = btts = over_2_5 = 0.0
    expected_home = expected_away = 0.0
    score_probabilities = {}
    total_lines = {line: {"over": 0.0, "under": 0.0} for line in (0.5, 1.5, 2.5, 3.5, 4.5, 5.5)}

    for home, away, probability in outcomes:
        expected_home += home * probability
        expected_away += away * probability
        score_probabilities[(home, away)] = score_probabilities.get((home, away), 0.0) + probability
        if home > away:
            home_win += probability
        elif home == away:
            draw += probability
        else:
            away_win += probability
        if home > 0 and away > 0:
            btts += probability
        if home + away >= 3:
            over_2_5 += probability
        for line, markets in total_lines.items():
            if home + away > line:
                markets["over"] += probability
            else:
                markets["under"] += probability

    top_scores = [
        {"home": h, "away": a, "probability": p}
        for (h, a), p in sorted(score_probabilities.items(), key=lambda pair: (-pair[1], pair[0]))[:10]
    ]
    return {
        "home_win": home_win,
        "draw": draw,
        "away_win": away_win,
        "btts_yes": btts,
        "btts_no": 1.0 - btts,
        "over_2_5": over_2_5,
        "under_2_5": 1.0 - over_2_5,
        "expected_home_goals": expected_home,
        "expected_away_goals": expected_away,
        "expected_total_goals": expected_home + expected_away,
        "total_goals": total_lines,
        "top_scorelines": top_scores,
    }


def simulate_scoreline_matrix(scoreline_matrix, simulations=100_000, seed=20261218):
    """Muestrea resultados de una matriz conjunta con semilla reproducible.

    La salida distingue estimaciones exactas del modelo y frecuencias simuladas.
    El intervalo Wilson cuantifica solo el error Monte Carlo, no la incertidumbre
    ni el posible sesgo del modelo predictivo.
    """
    outcomes = _validated_distribution(scoreline_matrix)
    if isinstance(simulations, bool) or not isinstance(simulations, int) or simulations < 1 or simulations > 2_000_000:
        raise ValueError("simulations debe ser un entero entre 1 y 2,000,000.")

    cumulative = []
    running = 0.0
    for home, away, probability in outcomes:
        running += probability
        cumulative.append((running, home, away))
    cumulative[-1] = (1.0, cumulative[-1][1], cumulative[-1][2])
    thresholds = [item[0] for item in cumulative]

    rng = random.Random(seed)
    score_counts = Counter()
    home_wins = draws = away_wins = btts_yes = over_2_5 = 0
    total_home = total_away = 0

    for _ in range(simulations):
        index = bisect.bisect_right(thresholds, rng.random())
        _, home, away = cumulative[index]
        score_counts[(home, away)] += 1
        total_home += home
        total_away += away
        if home > away:
            home_wins += 1
        elif home == away:
            draws += 1
        else:
            away_wins += 1
        if home > 0 and away > 0:
            btts_yes += 1
        if home + away >= 3:
            over_2_5 += 1

    def estimate(successes):
        return {
            "probability": successes / simulations,
            "interval_95": _wilson_interval(successes, simulations),
            "count": successes,
        }

    top_scores = [
        {"home": home, "away": away, "count": count, "frequency": count / simulations}
        for (home, away), count in score_counts.most_common(10)
    ]
    exact = exact_distribution(scoreline_matrix)
    return {
        "simulations": simulations,
        "seed": seed,
        "exact": exact,
        "monte_carlo": {
            "home_win": estimate(home_wins),
            "draw": estimate(draws),
            "away_win": estimate(away_wins),
            "btts_yes": estimate(btts_yes),
            "over_2_5": estimate(over_2_5),
            "average_home_goals": total_home / simulations,
            "average_away_goals": total_away / simulations,
            "average_total_goals": (total_home + total_away) / simulations,
            "top_scorelines": top_scores,
            "scoreline_frequencies": {
                f"{home}-{away}": {"count": count, "frequency": count / simulations}
                for (home, away), count in sorted(score_counts.items())
            },
        },
        "warning": (
            "El intervalo del 95% refleja únicamente el error de muestreo Monte Carlo; "
            "no mide la incertidumbre ni el sesgo del modelo."
        ),
    }
