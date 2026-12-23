# OddsPapi historical endpoint probe

Controlled one-fixture diagnostic for the free `/v4/historical-odds` endpoint.

- Uses the fixture ID shown in the official OddsPapi documentation example.
- Makes one request only; the endpoint is documented as quota-free.
- Waits 3.1 seconds before the request to respect the per-key rate limit.
- Requests no more than three bookmakers.
- Saves normalized history entries and timestamp coverage as a private GitHub Actions artifact (14-day retention).
- Does not print credentials, request URLs, headers, raw payloads, or exception details.
- Does not alter forecasts, model code, prediction ledger, UI, or production branch.

The official documentation states that historical entries represent recorded price changes, not fixed-interval snapshots, and that the free plan only serves settled fixtures. We must verify actual response shape and timestamp coverage before designing T-24h/T-60m/closing extraction.

Official docs: https://oddspapi.io/es/docs/get-historical-odds
