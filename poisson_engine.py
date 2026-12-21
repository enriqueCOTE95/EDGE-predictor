"""Motor Poisson base para fútbol. No consulta datos ni genera cuotas."""
from __future__ import annotations

import math


def _valid_rate(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value > 0 else None


def _poisson_pmf(lam, max_goals):
    if lam < 0 or not math.isfinite(lam):
        raise ValueError("La expectativa de goles debe ser finita y no negativa.")
    probs = [math.exp(-lam)]
    for goals in range(1, max_goals + 1):
        probs.append(probs[-1] * lam / goals)
    total = sum(probs)
    return [p / total for p in probs]


def _total_goals_markets(
    total_lambda,
    lines=(0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5),
):
    """Probabilidades de victoria Over/Under y devolución para líneas asiáticas."""
    if not math.isfinite(float(total_lambda)) or float(total_lambda) < 0:
        raise ValueError("La expectativa total debe ser finita y no negativa.")
    markets = {}
    for line in lines:
        if not isinstance(line, (int, float)) or line <= 0:
            raise ValueError("Las líneas deben ser positivas.")
        value = float(line)
        if not (math.isclose(value % 1.0, 0.5, abs_tol=1e-9)
                or math.isclose(value % 1.0, 0.0, abs_tol=1e-9)):
            raise ValueError("Solo se admiten líneas de medio gol o gol entero.")
        cutoff = math.floor(value)
        probability_under = math.exp(-total_lambda) * sum(
            total_lambda ** goals / math.factorial(goals)
            for goals in range(cutoff if value.is_integer() else cutoff + 1)
        )
        probability_push = (
            math.exp(-total_lambda) * total_lambda ** cutoff / math.factorial(cutoff)
            if value.is_integer() else 0.0
        )
        probability_over = max(0.0, 1.0 - probability_under - probability_push)
        key = f"{value:.1f}"
        markets[key] = {
            "over": probability_over,
            "under": probability_under,
            "push": probability_push,
        }
    return markets


def derive_result_markets(home_win, draw, away_win):
    """Deriva doble oportunidad y empate no acción a partir del 1X2."""
    values = [float(home_win), float(draw), float(away_win)]
    if any(not math.isfinite(value) or value < 0 or value > 1 for value in values):
        raise ValueError("Las probabilidades 1X2 deben estar entre 0 y 1.")
    total = sum(values)
    if not math.isclose(total, 1.0, rel_tol=1e-6, abs_tol=1e-6):
        raise ValueError("Las probabilidades 1X2 deben sumar 1.")
    home, tie, away = values
    decisive = home + away
    return {
        "double_chance_1x": home + tie,
        "double_chance_x2": tie + away,
        "double_chance_12": home + away,
        "dnb_home_win": home,
        "dnb_draw_refund": tie,
        "dnb_away_loss": away,
        "dnb_home_win_if_decisive": home / decisive if decisive else 0.0,
        "dnb_away_win_if_decisive": away / decisive if decisive else 0.0,
    }


def _markets_from_score_matrix(
    scorelines, home_p, away_p,
    lines=(0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0, 7.5),
):
    """Deriva líneas asiáticas del mismo espacio de marcadores, incluido el push."""
    total_markets = {}
    for line in lines:
        value = float(line)
        cutoff = math.floor(value)
        if value.is_integer():
            under = sum(item["probability"] for item in scorelines if item["home"] + item["away"] < value)
            push = sum(item["probability"] for item in scorelines if item["home"] + item["away"] == value)
        else:
            under = sum(item["probability"] for item in scorelines if item["home"] + item["away"] <= cutoff)
            push = 0.0
        over = max(0.0, 1.0 - under - push)
        total_markets[f"{value:.1f}"] = {"over": over, "under": under, "push": push}

    def team_markets(pmf):
        result = {}
        for line in lines:
            value = float(line)
            cutoff = math.floor(value)
            if value.is_integer():
                under = sum(pmf[:cutoff])
                push = pmf[cutoff] if cutoff < len(pmf) else 0.0
            else:
                under = sum(pmf[:cutoff + 1])
                push = 0.0
            over = max(0.0, 1.0 - under - push)
            result[f"{value:.1f}"] = {"over": over, "under": under, "push": push}
        return result

    margins = {
        "home": {"1": 0.0, "2": 0.0, "3": 0.0, "4+": 0.0},
        "draw": 0.0,
        "away": {"1": 0.0, "2": 0.0, "3": 0.0, "4+": 0.0},
    }
    for item in scorelines:
        difference = item["home"] - item["away"]
        probability = item["probability"]
        if difference == 0:
            margins["draw"] += probability
        elif difference > 0:
            key = str(difference) if difference <= 3 else "4+"
            margins["home"][key] += probability
        else:
            difference = abs(difference)
            key = str(difference) if difference <= 3 else "4+"
            margins["away"][key] += probability
    return {
        "total_goals_markets": total_markets,
        "team_goals_markets": {
            "home": team_markets(home_p),
            "away": team_markets(away_p),
        },
        "win_margin_markets": margins,
    }


def predict_from_rates(
    home_lambda,
    away_lambda,
    *,
    max_goals=10,
    min_lambda=0.05,
    max_lambda=5.0,
):
    """Distribución Poisson y mercados derivados de una única matriz de marcadores."""
    home_lambda = _valid_rate(home_lambda)
    away_lambda = _valid_rate(away_lambda)
    if home_lambda is None or away_lambda is None:
        raise ValueError("Se requieren expectativas de gol positivas y válidas.")
    if not isinstance(max_goals, int) or max_goals < 5:
        raise ValueError("max_goals debe ser un entero de al menos 5.")
    if not (min_lambda <= home_lambda <= max_lambda and min_lambda <= away_lambda <= max_lambda):
        raise ValueError("Expectativa fuera del rango de control; revisar la muestra.")

    home_p = _poisson_pmf(home_lambda, max_goals)
    away_p = _poisson_pmf(away_lambda, max_goals)
    scorelines = []
    p_home = p_draw = p_away = p_over25 = p_btts = 0.0
    for hg, hp in enumerate(home_p):
        for ag, ap in enumerate(away_p):
            probability = hp * ap
            scorelines.append({"home": hg, "away": ag, "probability": probability})
            if hg > ag:
                p_home += probability
            elif hg == ag:
                p_draw += probability
            else:
                p_away += probability
            if hg + ag >= 3:
                p_over25 += probability
            if hg > 0 and ag > 0:
                p_btts += probability

    total_1x2 = p_home + p_draw + p_away
    p_home, p_draw, p_away = p_home / total_1x2, p_draw / total_1x2, p_away / total_1x2
    result_markets = derive_result_markets(p_home, p_draw, p_away)
    market_bundle = _markets_from_score_matrix(scorelines, home_p, away_p)
    top_scores = sorted(scorelines, key=lambda item: item["probability"], reverse=True)[:5]
    expected_total = home_lambda + away_lambda
    scoreline_matrix = [
        {"home": item["home"], "away": item["away"], "probability": item["probability"]}
        for item in scorelines
    ]
    exact_scorelines = [
        item for item in scoreline_matrix
        if item["home"] <= 6 and item["away"] <= 6
    ]
    return {
        **result_markets,
        **market_bundle,
        "home_lambda": round(home_lambda, 4),
        "away_lambda": round(away_lambda, 4),
        "expected_total": round(expected_total, 4),
        "home_win": p_home,
        "draw": p_draw,
        "away_win": p_away,
        "over_2_5": market_bundle["total_goals_markets"]["2.5"]["over"],
        "under_2_5": market_bundle["total_goals_markets"]["2.5"]["under"],
        "btts_yes": p_btts,
        "btts_no": 1.0 - p_btts,
        "top_scorelines": top_scores,
        "scoreline_matrix": scoreline_matrix,
        "exact_scorelines": exact_scorelines,
        "model": "independent_poisson_baseline",
        "max_goals": max_goals,
    }

def estimate_expected_goals(
    home_home_summary,
    away_away_summary,
    league_home_avg,
    league_away_avg,
    *,
    min_team_matches=5,
    max_lambda=5.0,
    shrinkage_strength=0.0,
):
    """Estima lambdas con ataque/defensa local-visitante y promedios de liga.

    Los promedios de liga son goles del local y visitante, respectivamente.
    Requiere muestras venue-specific suficientes; no inventa fallback.
    """
    lh = _valid_rate(league_home_avg)
    la = _valid_rate(league_away_avg)
    if lh is None or la is None:
        return None
    try:
        shrinkage_strength = float(shrinkage_strength)
    except (TypeError, ValueError):
        raise ValueError("shrinkage_strength debe ser un número no negativo.")
    if not math.isfinite(shrinkage_strength) or shrinkage_strength < 0:
        raise ValueError("shrinkage_strength debe ser un número no negativo.")
    if (home_home_summary.get("matches", 0) < min_team_matches
            or away_away_summary.get("matches", 0) < min_team_matches):
        return None
    hgf = _valid_rate(home_home_summary.get("gf"))
    hga = _valid_rate(home_home_summary.get("ga"))
    agf = _valid_rate(away_away_summary.get("gf"))
    aga = _valid_rate(away_away_summary.get("ga"))
    if None in (hgf, hga, agf, aga):
        def nonnegative(value):
            try:
                x = float(value)
                return x if math.isfinite(x) and x >= 0 else None
            except (TypeError, ValueError):
                return None
        hgf, hga, agf, aga = map(nonnegative, (
            home_home_summary.get("gf"), home_home_summary.get("ga"),
            away_away_summary.get("gf"), away_away_summary.get("ga")
        ))
    if None in (hgf, hga, agf, aga):
        return None

    # Suavizado empírico hacia el promedio de la competición. La fuerza del
    # prior se expresa en partidos equivalentes y nunca modifica el histórico.
    if shrinkage_strength > 0:
        n_home = float(home_home_summary.get("matches", 0))
        n_away = float(away_away_summary.get("matches", 0))
        hgf = (n_home * hgf + shrinkage_strength * lh) / (n_home + shrinkage_strength)
        hga = (n_home * hga + shrinkage_strength * la) / (n_home + shrinkage_strength)
        agf = (n_away * agf + shrinkage_strength * la) / (n_away + shrinkage_strength)
        aga = (n_away * aga + shrinkage_strength * lh) / (n_away + shrinkage_strength)

    home_attack = hgf / lh
    away_defence = aga / lh
    away_attack = agf / la
    home_defence = hga / la
    home_lambda = lh * home_attack * away_defence
    away_lambda = la * away_attack * home_defence
    if not (0.05 <= home_lambda <= max_lambda and 0.05 <= away_lambda <= max_lambda):
        return None
    return {
        "home_lambda": home_lambda,
        "away_lambda": away_lambda,
        "home_attack_strength": home_attack,
        "away_defence_weakness": away_defence,
        "away_attack_strength": away_attack,
        "home_defence_weakness": home_defence,
    }


def predict_match(home_home_summary, away_away_summary, league_home_avg, league_away_avg,
                  *, min_team_matches=5, max_goals=10, goal_shrinkage_strength=0.0):
    rates = estimate_expected_goals(
        home_home_summary, away_away_summary, league_home_avg, league_away_avg,
        min_team_matches=min_team_matches,
        shrinkage_strength=goal_shrinkage_strength,
    )
    if rates is None:
        return {"available": False, "reason": "Muestra insuficiente o tasas no válidas."}
    result = predict_from_rates(
        rates["home_lambda"], rates["away_lambda"], max_goals=max_goals
    )
    return {"available": True, **rates, **result}
