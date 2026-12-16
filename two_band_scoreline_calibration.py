"""Calibración conjunta de dos bandas de goles."""
from __future__ import annotations
import numpy as np
from joint_scoreline_calibration import poisson_pmf
from multiobjective_scoreline_calibration import _family_losses

def scoreline_distribution_two_band(home_rate, away_rate, temperature_low=1.0, temperature_high=1.0, max_goals=10):
    if temperature_low <= 0 or temperature_high <= 0:
        raise ValueError("Las temperaturas deben ser positivas.")
    base = np.outer(poisson_pmf(home_rate, max_goals), poisson_pmf(away_rate, max_goals))
    h, a = np.indices(base.shape)
    t = np.where(h + a <= 2, float(temperature_low), float(temperature_high))
    z = np.log(np.maximum(base, 1e-300)) / t
    z -= np.max(z)
    matrix = np.exp(z)
    return matrix / matrix.sum()

def fit_two_band_temperature(rows, *, candidates=None, low_candidates=None, high_candidates=None, max_goals=10, regularization=0.0):
    if not rows:
        raise ValueError("Se requiere historial para ajustar las temperaturas.")
    if regularization < 0:
        raise ValueError("La regularización no puede ser negativa.")
    if candidates is None:
        candidates = [round(0.90 + i * 0.10, 2) for i in range(10)]
    if low_candidates is None:
        low_candidates = candidates
    if high_candidates is None:
        high_candidates = candidates
    low_candidates = [float(x) for x in low_candidates]
    high_candidates = [float(x) for x in high_candidates]
    if not low_candidates or not high_candidates or any(x <= 0 for x in low_candidates + high_candidates):
        raise ValueError("Ambas cuadrículas deben contener temperaturas positivas.")
    base, hg, ag = [], [], []
    for row in rows:
        base.append(np.outer(poisson_pmf(row["predicted_home_goals"], max_goals), poisson_pmf(row["predicted_away_goals"], max_goals)))
        h, a = int(row["actual_home_goals"]), int(row["actual_away_goals"])
        if not (0 <= h <= max_goals and 0 <= a <= max_goals):
            raise ValueError("Marcador real fuera del soporte del calibrador.")
        hg.append(h); ag.append(a)
    logp = np.log(np.maximum(np.asarray(base), 1e-300))
    h, a = np.indices((max_goals + 1, max_goals + 1))
    low = (h + a) <= 2
    hg, ag = np.asarray(hg), np.asarray(ag)
    best = None
    for tl in low_candidates:
        for th in high_candidates:
            z = np.where(low[None, :, :], logp / tl, logp / th)
            z -= np.max(z, axis=(1, 2), keepdims=True)
            e = np.exp(z)
            matrices = e / e.sum(axis=(1, 2), keepdims=True)
            families = _family_losses(matrices, hg, ag)
            raw = float(np.mean(list(families.values())))
            penalty = float(regularization * (tl-th)**2)
            objective = raw + penalty
            if best is None or objective < best["objective_log_loss"]:
                best = {"temperature_low": tl, "temperature_high": th,
                        "objective_log_loss": objective,
                        "unregularized_objective_log_loss": raw,
                        "regularization_penalty": penalty,
                        "family_log_losses": families}
    return best
