"""Diagnóstico seguro de la cuenta OddsPapi v4; no consulta ni consume cuotas."""
from __future__ import annotations

import json
import os
import sys

import requests

BASE_URL = "https://api.oddspapi.io/v4"
SECRET_ENV = "ODDSPAPI_API_KEY"


def build_safe_report(payload: dict) -> dict:
    """Extrae únicamente metadatos de plan; nunca devuelve la clave ni IDs privados."""
    subscriptions = payload.get("subscriptions") or []
    safe_subscriptions = []
    for subscription in subscriptions:
        bookmakers = subscription.get("bookmakers") or {}
        safe_subscriptions.append(
            {
                "is_active": subscription.get("is_active"),
                "valid_from": subscription.get("valid_from"),
                "valid_until": subscription.get("valid_until"),
                "request_limit": subscription.get("request_limit"),
                "request_count": subscription.get("request_count"),
                "remaining_requests": (
                    max(
                        0,
                        int(subscription.get("request_limit") or 0)
                        - int(subscription.get("request_count") or 0),
                    )
                    if subscription.get("request_limit") is not None
                    and subscription.get("request_count") is not None
                    else None
                ),
                "sport_ids": subscription.get("sport_ids") or [],
                "bookmakers": sorted(bookmakers.keys()),
                "bookmaker_features": {
                    name: {
                        "has_live_odds": details.get("has_live_odds"),
                        "has_player_props": details.get("has_player_props"),
                    }
                    for name, details in bookmakers.items()
                    if isinstance(details, dict)
                },
                "websocket_access": subscription.get("websocket_access"),
            }
        )
    return {
        "status": "authenticated",
        "language_code": payload.get("language_code"),
        "language_name": payload.get("language_name"),
        "subscriptions": safe_subscriptions,
        "security": "API key and subscription identifiers intentionally omitted",
    }


def main() -> int:
    api_key = os.environ.get(SECRET_ENV, "").strip()
    if not api_key:
        print(json.dumps({"status": "error", "message": f"Missing {SECRET_ENV} secret"}))
        return 2

    try:
        response = requests.get(
            f"{BASE_URL}/account",
            params={"apiKey": api_key},
            timeout=20,
        )
    except requests.RequestException:
        # Do not print the exception: request URLs can contain the secret query parameter.
        print(json.dumps({"status": "error", "message": "Connection to OddsPapi failed; details suppressed to protect the API key"}))
        return 3

    if response.status_code != 200:
        # Never print the response body or request URL; either could echo credentials.
        print(json.dumps({"status": "error", "http_status": response.status_code, "message": "OddsPapi rejected the account request; response body suppressed"}))
        return 4

    try:
        payload = response.json()
    except ValueError:
        print(json.dumps({"status": "error", "http_status": 200, "message": "OddsPapi returned invalid JSON"}))
        return 5

    if not isinstance(payload, dict):
        print(json.dumps({"status": "error", "message": "Unexpected account response format"}))
        return 6

    print(json.dumps(build_safe_report(payload), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
