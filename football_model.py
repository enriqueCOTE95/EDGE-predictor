
import math


def poisson(lam, goals):
    return (
        math.exp(-lam)
        * (lam ** goals)
        / math.factorial(goals)
    )


def predict_football(
    home_scored,
    home_conceded,
    away_scored,
    away_conceded,
    league_avg
):

    home_xg = (
        home_scored
        * away_conceded
        / league_avg
        * 1.08
    )

    away_xg = (
        away_scored
        * home_conceded
        / league_avg
        * 0.92
    )

    home_xg = max(0.05, home_xg)
    away_xg = max(0.05, away_xg)

    scores = {}

    for home_goals in range(9):
        for away_goals in range(9):

            probability = (
                poisson(home_xg, home_goals)
                * poisson(away_xg, away_goals)
            )

            scores[(home_goals, away_goals)] = probability

    total_probability = sum(scores.values())

    home_win = sum(
        p for (h, a), p in scores.items() if h > a
    ) / total_probability

    draw = sum(
        p for (h, a), p in scores.items() if h == a
    ) / total_probability

    away_win = sum(
        p for (h, a), p in scores.items() if h < a
    ) / total_probability

    over25 = sum(
        p for (h, a), p in scores.items() if h + a >= 3
    ) / total_probability

    btts = sum(
        p for (h, a), p in scores.items()
        if h >= 1 and a >= 1
    ) / total_probability

    return {
        "home_xg": home_xg,
        "away_xg": away_xg,
        "home_win": home_win,
        "draw": draw,
        "away_win": away_win,
        "over_25": over25,
        "btts": btts
    }
