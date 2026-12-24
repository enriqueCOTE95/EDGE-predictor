"""Herramientas neutrales para comparar probabilidades EDGE con cuotas decimales."""


def _probability(value, name="probabilidad"):
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} debe ser numérica.") from None
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} debe estar entre 0 y 1.")
    return value


def _decimal_odds(value, name="cuota"):
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} debe ser numérica.") from None
    if value <= 1.0:
        raise ValueError(f"{name} decimal debe ser mayor que 1.00.")
    return value


def analyze_two_way_market(model_over_probability, over_odds, under_odds):
    """Calcula margen, probabilidades sin margen, edge y EV por unidad apostada.

    model_over_probability debe ser la probabilidad que se quiera evaluar
    (preferentemente calibrada); no se calibra automáticamente.
    """
    p_over = _probability(model_over_probability, "Probabilidad Over")
    p_under = 1.0 - p_over
    over_price = _decimal_odds(over_odds, "Cuota Over")
    under_price = _decimal_odds(under_odds, "Cuota Under")

    raw_over = 1.0 / over_price
    raw_under = 1.0 / under_price
    overround = raw_over + raw_under
    fair_market_over = raw_over / overround
    fair_market_under = raw_under / overround

    return {
        "model": {"over_probability": p_over, "under_probability": p_under},
        "market": {
            "raw_over_implied_probability": raw_over,
            "raw_under_implied_probability": raw_under,
            "over_probability_no_vig": fair_market_over,
            "under_probability_no_vig": fair_market_under,
            "overround": overround - 1.0,
        },
        "over": {
            "edge_percentage_points": (p_over - fair_market_over) * 100.0,
            "fair_odds": (1.0 / p_over) if p_over > 0 else None,
            "expected_value_per_unit": p_over * (over_price - 1.0) - (1.0 - p_over),
        },
        "under": {
            "edge_percentage_points": (p_under - fair_market_under) * 100.0,
            "fair_odds": (1.0 / p_under) if p_under > 0 else None,
            "expected_value_per_unit": p_under * (under_price - 1.0) - (1.0 - p_under),
        },
        "note": "EV teórico por unidad; depende de que la probabilidad del modelo esté bien calibrada.",
    }

def analyze_1x2_market(bookmakers):
    """Quita el margen por casa y calcula consenso robusto mediano 1X2.

    bookmakers: iterable de dicts con name, home, draw y away (cuotas decimales).
    La mediana de probabilidades justas se renormaliza para sumar exactamente 1.
    No combina casas antes de quitar el margen individual de cada una.
    """
    import statistics

    if not isinstance(bookmakers, (list, tuple)) or not bookmakers:
        raise ValueError("Se requiere al menos una casa con cuotas 1X2 completas.")

    rows = []
    for index, bookmaker in enumerate(bookmakers, start=1):
        if not isinstance(bookmaker, dict):
            raise ValueError("Cada casa debe ser un diccionario de cuotas.")
        name = str(bookmaker.get("name") or f"Casa {index}").strip()
        if not name:
            name = f"Casa {index}"
        prices = {
            "home": _decimal_odds(bookmaker.get("home"), f"Cuota local ({name})"),
            "draw": _decimal_odds(bookmaker.get("draw"), f"Cuota empate ({name})"),
            "away": _decimal_odds(bookmaker.get("away"), f"Cuota visitante ({name})"),
        }
        raw = {key: 1.0 / price for key, price in prices.items()}
        total = sum(raw.values())
        fair = {key: value / total for key, value in raw.items()}
        rows.append({
            "bookmaker": name,
            "odds": prices,
            "raw_implied_probabilities": raw,
            "overround": total - 1.0,
            "probabilities_no_vig": fair,
        })

    medians = {
        key: statistics.median(row["probabilities_no_vig"][key] for row in rows)
        for key in ("home", "draw", "away")
    }
    median_total = sum(medians.values())
    consensus = {key: value / median_total for key, value in medians.items()}
    means = {
        key: sum(row["probabilities_no_vig"][key] for row in rows) / len(rows)
        for key in ("home", "draw", "away")
    }
    return {
        "bookmaker_count": len(rows),
        "bookmakers": rows,
        "consensus_median_no_vig": consensus,
        "consensus_mean_no_vig": means,
        "favorite": max(consensus, key=consensus.get),
        "method": "Margen proporcional eliminado por casa; mediana entre casas y renormalización final.",
        "note": "Las cuotas deben corresponder al mismo partido, mercado, periodo y ventana temporal.",
    }


def analyze_two_way_market_no_vig(outcome_a_odds, outcome_b_odds, labels=("outcome_a", "outcome_b")):
    """Remove proportional margin from one exact two-outcome market.

    Use only mutually exclusive/exhaustive binary outcomes with identical
    event, period and line. Asian/push markets need settlement-aware treatment.
    """
    if not isinstance(labels, (tuple, list)) or len(labels) != 2 or labels[0] == labels[1]:
        raise ValueError("labels debe contener dos resultados distintos")
    price_a = _decimal_odds(outcome_a_odds, "Cuota resultado A")
    price_b = _decimal_odds(outcome_b_odds, "Cuota resultado B")
    raw_a, raw_b = 1.0 / price_a, 1.0 / price_b
    total = raw_a + raw_b
    return {
        "odds": {labels[0]: price_a, labels[1]: price_b},
        "raw_implied_probabilities": {labels[0]: raw_a, labels[1]: raw_b},
        "probabilities_no_vig": {labels[0]: raw_a / total, labels[1]: raw_b / total},
        "overround": total - 1.0,
    }
