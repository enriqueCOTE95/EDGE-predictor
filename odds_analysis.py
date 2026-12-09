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
