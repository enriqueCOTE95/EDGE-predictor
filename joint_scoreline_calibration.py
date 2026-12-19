"""Calibración conjunta de la distribución de marcadores por temperature scaling."""
from __future__ import annotations

import math

import numpy as np


def poisson_pmf(rate: float, max_goals: int = 10) -> list[float]:
    rate = float(rate)
    if not math.isfinite(rate) or rate <= 0 or max_goals < 1:
        raise ValueError("Tasa Poisson o límite inválido.")
    values = [math.exp(-rate)]
    for goals in range(1, max_goals + 1):
        values.append(values[-1] * rate / goals)
    total = sum(values)
    return [value / total for value in values]


def scoreline_distribution(home_rate: float, away_rate: float, *,
                           temperature: float = 1.0,
                           max_goals: int = 10) -> list[list[float]]:
    """Aplica una única transformación a toda la matriz y la renormaliza."""
    temperature = float(temperature)
    if not math.isfinite(temperature) or temperature <= 0:
        raise ValueError("La temperatura debe ser finita y positiva.")
    home = poisson_pmf(home_rate, max_goals)
    away = poisson_pmf(away_rate, max_goals)
    powered = [[(home[h] * away[a]) ** (1.0 / temperature)
                for a in range(max_goals + 1)]
               for h in range(max_goals + 1)]
    total = sum(sum(row) for row in powered)
    if not math.isfinite(total) or total <= 0:
        raise ValueError("No se pudo normalizar la distribución de marcadores.")
    return [[value / total for value in row] for row in powered]


def exact_score_nll(matrix: list[list[float]], home_goals: int,
                    away_goals: int) -> float:
    if not (0 <= home_goals < len(matrix)
            and 0 <= away_goals < len(matrix[0])):
        raise ValueError("El marcador real queda fuera del soporte evaluado.")
    return -math.log(max(1e-15, matrix[home_goals][away_goals]))


def derive_markets(matrix: list[list[float]]) -> dict:
    """Todos los mercados salen de la misma matriz calibrada."""
    n = len(matrix) - 1
    total = sum(sum(row) for row in matrix)
    if not math.isclose(total, 1.0, rel_tol=1e-10, abs_tol=1e-10):
        raise ValueError("La matriz debe sumar 1.")
    home = draw = away = btts = 0.0
    margins = {key: 0.0 for key in (
        "home_1", "home_2", "home_3", "home_4+", "draw",
        "away_1", "away_2", "away_3", "away_4+")}
    for h in range(n + 1):
        for a in range(n + 1):
            p = matrix[h][a]
            if h > a:
                home += p
                diff = h - a
                key = f"home_{diff}" if diff <= 3 else "home_4+"
            elif h == a:
                draw += p
                key = "draw"
            else:
                away += p
                diff = a - h
                key = f"away_{diff}" if diff <= 3 else "away_4+"
            margins[key] += p
            if h > 0 and a > 0:
                btts += p

    # Media línea y línea entera de 0.5 a 7.5. En líneas enteras
    # Over/Under son probabilidades de victoria; Push se informa aparte.
    goal_lines = tuple(value / 2 for value in range(1, 16))
    totals = {}
    for line in goal_lines:
        over = sum(matrix[h][a] for h in range(n + 1)
                   for a in range(n + 1) if h + a > line)
        under = sum(matrix[h][a] for h in range(n + 1)
                    for a in range(n + 1) if h + a < line)
        push = (sum(matrix[h][a] for h in range(n + 1)
                    for a in range(n + 1) if h + a == int(line))
                if float(line).is_integer() else 0.0)
        totals[f"{line:.1f}"] = {
            "over": over, "under": under, "push": push,
        }

    teams = {}
    for side in ("home", "away"):
        markets = {}
        for line in goal_lines:
            over = under = push = 0.0
            for h in range(n + 1):
                for a in range(n + 1):
                    goals = h if side == "home" else a
                    if goals > line:
                        over += matrix[h][a]
                    elif goals < line:
                        under += matrix[h][a]
                    elif float(line).is_integer():
                        push += matrix[h][a]
            markets[f"{line:.1f}"] = {
                "over": over, "under": under, "push": push,
            }
        teams[side] = markets

    decisive = home + away
    return {
        "1x2": [home, draw, away],
        "double_chance": {
            "1X": home + draw, "X2": draw + away, "12": home + away},
        "dnb_home_decisive": home / decisive if decisive else 0.0,
        "dnb_away_decisive": away / decisive if decisive else 0.0,
        "total_goals": totals,
        "team_goals": teams,
        "btts_yes": btts,
        "winning_margin": margins,
    }


def fit_temperature(rows: list[dict], *, candidates=None,
                    max_goals: int = 10) -> float:
    """Elige T por NLL exacto en una ventana exclusivamente histórica."""
    if not rows:
        raise ValueError("Se requiere historial para ajustar la temperatura.")
    if candidates is None:
        candidates = [round(0.70 + i * 0.05, 3) for i in range(17)]
    log_rows = []
    actual_indices = []
    for row in rows:
        matrix = scoreline_distribution(
            row["predicted_home_goals"], row["predicted_away_goals"],
            temperature=1.0, max_goals=max_goals)
        log_rows.append(np.log(np.maximum(
            np.asarray(matrix, dtype=float).reshape(-1), 1e-300)))
        hg, ag = int(row["actual_home_goals"]), int(row["actual_away_goals"])
        if not (0 <= hg <= max_goals and 0 <= ag <= max_goals):
            raise ValueError("Marcador real fuera del soporte del calibrador.")
        actual_indices.append(hg * (max_goals + 1) + ag)
    logp = np.vstack(log_rows)
    actual = np.asarray(actual_indices, dtype=int)
    best_t, best_loss = 1.0, float("inf")
    for temperature in candidates:
        scaled = logp / float(temperature)
        row_max = np.max(scaled, axis=1, keepdims=True)
        log_normalizer = row_max[:, 0] + np.log(
            np.exp(scaled - row_max).sum(axis=1))
        losses = log_normalizer - scaled[np.arange(len(rows)), actual]
        mean_loss = float(np.mean(losses))
        if mean_loss < best_loss:
            best_t, best_loss = float(temperature), mean_loss
    return best_t
