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


## Resultado observado (23-12-2026)

La consulta de prueba del fixture de documentación `id1000001761301153` terminó correctamente y devolvió 19,315 entradas:
- Bet365: 409
- Betano MX: 3,461
- Winpot MX: 15,445
- Primera marca temporal: 2026-03-14T17:30:14.165Z
- Última marca temporal: 2026-04-13T20:51:02.235Z
- Consumo de cuota mensual: 0

El fixture de documentación corresponde a Liverpool FC vs Manchester United, kickoff programado 2026-04-13T19:00:00Z; mercado 101 y outcomes 101/102/103 corresponden a 1X2 en esta muestra.

### Frescura observada cerca del kickoff

| Casa | T-60m: antigüedad de 1/X/2 | Cierre: antigüedad de 1/X/2 |
|---|---:|---:|
| Bet365 | 716.8 / 716.8 / 1438.8 min | 776.8 / 776.8 / 1498.8 min |
| Betano MX | 5.0 / 5.0 / 5.0 min | 15.1 / 4.2 / 4.2 min |
| Winpot | 5.9 / 5.9 / 5.9 min | 48.1 / 48.1 / 48.1 min |

Esto demuestra que el historial no garantiza igual frescura entre casas ni entre outcomes del mismo mercado. No se debe incluir Bet365 en un consenso de cierre para esta muestra. La selección del último precio anterior al cutoff debe conservar su antigüedad individual y permitir marcarlo como obsoleto.

### Ejemplo ilustrativo de 1X2 sin margen

Para el cutoff T-60m, normalizando las probabilidades implícitas por casa:
- Betano MX: 57.09% / 23.84% / 19.07%.
- Winpot: 57.44% / 24.18% / 18.38%.

Para el último precio anterior al kickoff:
- Betano MX: 57.88% / 23.01% / 19.10%.
- Winpot: 57.44% / 24.18% / 18.38%.

Son ejemplos descriptivos de un solo partido, no un benchmark de rendimiento ni un consenso definitivo. Las edades por outcome deben validarse contra el umbral de frescura antes de agregar casas.

### Decisión técnica

- El almacén histórico guarda eventos de precio individuales; no sintetiza capturas inexistentes.
- Los snapshots T-24h/T-60m/cierre se reconstruyen tomando, por casa y selección, la última observación con timestamp `<= cutoff`.
- Se conserva `snapshot_age_seconds`; la observación se marca fuera de tolerancia si supera el umbral configurable. Nunca se sustituye por un precio posterior al cutoff.
- La elegibilidad de mercado y los límites de frescura se aplicarán antes de calcular el no-vig y el consenso.
