"""Auditoría de solo lectura para validar Sportmonks y su cobertura gratuita."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sportmonks_client import (
    SportmonksAPIError,
    get_api_token,
    get_fixtures_by_date,
    get_my_leagues,
    get_all_seasons,
    summarize_fixtures,
    summarize_leagues,
    summarize_seasons,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--date",
        default=datetime.now(ZoneInfo("America/Mexico_City")).date().isoformat(),
        help="Fecha de fixtures en formato YYYY-MM-DD (por defecto, hoy en México).",
    )
    args = parser.parse_args()

    try:
        token = get_api_token()
        leagues = get_my_leagues(token=token)
        seasons = get_all_seasons(token=token)
        fixtures = get_fixtures_by_date(args.date, token=token)
        summary = summarize_fixtures(fixtures)
        league_inventory = summarize_leagues(leagues)
        season_inventory = summarize_seasons(seasons)
    except (SportmonksAPIError, ValueError) as exc:
        print(json.dumps({"ok": False, "date": args.date, "error": str(exc)},
                         ensure_ascii=False))
        return 1

    print(json.dumps({
        "ok": True,
        "provider": "Sportmonks Football API v3",
        "date": args.date,
        "subscription_coverage": league_inventory,
        "historical_season_coverage": season_inventory,
        "summary": summary,
        "note": (
            "Auditoría de cobertura únicamente. No se guardan datos, "
            "no se modifica el historial y no se generan pronósticos."
        ),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
