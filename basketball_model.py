
import math


def predict_basketball(
    home_for,
    home_against,
    away_for,
    away_against,
    pace_factor=1.0
):

    # Estimación de puntos según ataque y defensa
    home_points = (
        (home_for + away_against) / 2 + 2.0
    ) * pace_factor

    away_points = (
        (away_for + home_against) / 2 - 2.0
    ) * pace_factor

    # Diferencia esperada de puntos
    margin = home_points - away_points

    # Aproximación inicial de la variabilidad
    standard_deviation = 12.0

    z = margin / standard_deviation

    home_win = 0.5 * (
        1 + math.erf(z / math.sqrt(2))
    )

    away_win = 1 - home_win

    total_points = home_points + away_points

    return {
        "home_points": home_points,
        "away_points": away_points,
        "total": total_points,
        "home_win": home_win,
        "away_win": away_win
    }
