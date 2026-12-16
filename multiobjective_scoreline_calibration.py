"""Calibración de temperatura con objetivo macro multi-mercado."""
from __future__ import annotations

import math
import numpy as np

from joint_scoreline_calibration import poisson_pmf


def _softmax_rows(logp, temperature):
    z = logp / float(temperature)
    z -= np.max(z, axis=(1, 2), keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=(1, 2), keepdims=True)


def _family_losses(m, hg, ag):
    n = len(m)
    h, a = np.indices((m.shape[1], m.shape[2]))
    home_mask, draw_mask, away_mask = h > a, h == a, h < a
    ph = m[:, home_mask].sum(axis=1)
    pd = m[:, draw_mask].sum(axis=1)
    pa = m[:, away_mask].sum(axis=1)
    p1x2 = np.column_stack((ph, pd, pa))
    outcomes = np.where(hg > ag, 0, np.where(hg == ag, 1, 2))
    eps = 1e-15
    p1x2 = np.clip(p1x2, eps, 1.0)
    loss_1x2 = -np.log(p1x2[np.arange(n), outcomes]).mean()

    dc_probs = np.column_stack((ph + pd, pd + pa, ph + pa))
    dc_y = np.column_stack((hg >= ag, hg <= ag, hg != ag)).astype(float)
    dc_probs = np.clip(dc_probs, eps, 1-eps)
    loss_dc = (-(dc_y*np.log(dc_probs)+(1-dc_y)*np.log(1-dc_probs))).mean()

    decisive = hg != ag
    if decisive.any():
        dnb_p = np.clip(ph[decisive] / np.maximum(ph[decisive]+pa[decisive], eps), eps, 1-eps)
        dnb_y = (hg[decisive] > ag[decisive]).astype(float)
        loss_dnb = (-(dnb_y*np.log(dnb_p)+(1-dnb_y)*np.log(1-dnb_p))).mean()
    else:
        loss_dnb = loss_1x2

    total_probs, total_y = [], []
    for cutoff in range(7):
        under = m[:, (h+a) <= cutoff].sum(axis=1)
        total_probs.append(1-under)
        total_y.append((hg+ag > cutoff).astype(float))
    tp, ty = np.column_stack(total_probs), np.column_stack(total_y)
    tp = np.clip(tp, eps, 1-eps)
    loss_total = (-(ty*np.log(tp)+(1-ty)*np.log(1-tp))).mean()

    home_probs, away_probs, home_y, away_y = [], [], [], []
    for cutoff in range(7):
        home_probs.append(1-m[:, h <= cutoff].sum(axis=1))
        away_probs.append(1-m[:, a <= cutoff].sum(axis=1))
        home_y.append((hg > cutoff).astype(float))
        away_y.append((ag > cutoff).astype(float))
    gp = np.column_stack(home_probs+away_probs)
    gy = np.column_stack(home_y+away_y)
    gp = np.clip(gp, eps, 1-eps)
    loss_team = (-(gy*np.log(gp)+(1-gy)*np.log(1-gp))).mean()

    btts = m[:, (h > 0) & (a > 0)].sum(axis=1)
    by = ((hg > 0) & (ag > 0)).astype(float)
    btts = np.clip(btts, eps, 1-eps)
    loss_btts = (-(by*np.log(btts)+(1-by)*np.log(1-btts))).mean()

    margin_probs = []
    margin_y = []
    diff = h-a
    keys = [("home",1),("home",2),("home",3),("home",4),("draw",0),
            ("away",1),("away",2),("away",3),("away",4)]
    for side, amount in keys:
        mask = (diff == amount) if side == "home" and amount < 4 else (
            (diff >= 4) if side == "home" else (
            (diff == -amount) if side == "away" and amount < 4 else (
            (diff <= -4) if side == "away" else (diff == 0))))
        margin_probs.append(m[:, mask].sum(axis=1))
        d = hg-ag
        if side == "draw":
            margin_y.append((d == 0).astype(int))
        elif side == "home":
            margin_y.append(((d == amount) if amount < 4 else (d >= 4)).astype(int))
        else:
            margin_y.append(((d == -amount) if amount < 4 else (d <= -4)).astype(int))
    mp = np.column_stack(margin_probs)
    my = np.column_stack(margin_y)
    mp = np.clip(mp, eps, 1.0)
    loss_margin = -np.log(mp[np.arange(n), np.argmax(my, axis=1)]).mean()

    families = {
        "1x2": float(loss_1x2), "double_chance": float(loss_dc),
        "dnb": float(loss_dnb), "total_goals": float(loss_total),
        "team_goals": float(loss_team), "btts": float(loss_btts),
        "winning_margin": float(loss_margin),
    }
    return families


def fit_multiobjective_temperature(rows, *, candidates=None, max_goals=10):
    """Minimiza la media equiponderada de siete familias de Log Loss.

    Las siete familias se derivan de la misma matriz conjunta; cada partido
    histórico se utiliza únicamente para ajustar el siguiente bloque.
    """
    if not rows:
        raise ValueError("Se requiere historial para ajustar la temperatura.")
    if candidates is None:
        candidates = [round(0.70+i*0.05, 3) for i in range(19)]
    base = []
    hg, ag = [], []
    for row in rows:
        hp = poisson_pmf(row["predicted_home_goals"], max_goals)
        ap = poisson_pmf(row["predicted_away_goals"], max_goals)
        base.append(np.outer(hp, ap))
        h, a = int(row["actual_home_goals"]), int(row["actual_away_goals"])
        if not (0 <= h <= max_goals and 0 <= a <= max_goals):
            raise ValueError("Marcador real fuera del soporte del calibrador.")
        hg.append(h); ag.append(a)
    logp = np.log(np.maximum(np.asarray(base), 1e-300))
    hg, ag = np.asarray(hg), np.asarray(ag)
    best_t, best_loss, best_families = 1.0, float("inf"), None
    for t in candidates:
        matrices = _softmax_rows(logp, t)
        families = _family_losses(matrices, hg, ag)
        objective = float(np.mean(list(families.values())))
        if objective < best_loss:
            best_t, best_loss, best_families = float(t), objective, families
    return {"temperature": best_t, "objective_log_loss": best_loss,
            "family_log_losses": best_families}
