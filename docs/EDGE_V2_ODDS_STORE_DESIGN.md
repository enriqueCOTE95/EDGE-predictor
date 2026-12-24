# EDGE V2 — diseño del almacén independiente de cuotas

**Estado:** primera capa de normalización; no conectada a la aplicación ni al ledger de pronósticos.  
**Rama:** `edge-v2-development`.

## Objetivo y límites

Crear una representación auditable de las cuotas para compararlas después con predicciones EDGE de la misma observación. Las cuotas no se escriben en `prediction_ledger.py`, no alimentan el modelo y no se muestran como recomendaciones.

## Fuente y restricciones técnicas verificadas

- OddsPapi v4 `GET /odds` devuelve fixture, casas, mercados, outcomes y players anidados. Cada precio incluye `active`, `price`, `mainLine`, `changedAt` y, opcionalmente, `bookmakerChangedAt`. Se conserva captura UTC por separado. Fuente: https://oddspapi.io/en/docs/get-odds
- El endpoint `GET /historical-odds` devuelve arrays de precios históricos por player, con `createdAt`, `price`, `active`, `id` y `limit`. En el plan gratuito solo admite fixtures liquidados (`statusId=2)); cubre datos desde enero de 2026, máximo tres casas por llamada y exige esperar al menos 3 segundos entre llamadas. No consume cuota mensual. Fuente: https://oddspapi.io/es/docs/get-historical-odds
- El historial es útil para reconstruir movimientos y cierres, pero no se debe suponer que contiene snapshots exactos T-24h/T-60m para cada fixture hasta inspeccionar la granularidad real.
- La licencia y el uso permitido deben permanecer documentados antes de cualquier uso fuera del análisis privado previsto. No redistribuir cuotas.

## Esquema normalizado por selección

| Campo | Uso |
|---|---|
| provider, fixture_id | Proveedor e ID original del evento |
| sport_id, tournament_id, season_id | Contexto deportivo |
| participant1/2_id, home_name, away_name | Identidad de participantes |
| start_time_utc | Inicio programado UTC |
| bookmaker_slug, bookmaker_fixture_id | Casa y evento de la casa |
| market_id, bookmaker_market_id | Mercado de proveedor y mercado de casa |
| outcome_id, player_id, bookmaker_outcome_id | Selección exacta |
| decimal_price, active, main_line | Precio y estado |
| bookmaker_active, bookmaker_suspended, market_active | Estado de casa y mercado |
| changed_at_utc, bookmaker_changed_at_utc | Relojes de proveedor y casa |
| captured_at_utc | Instante de captura por EDGE |
| period, line_value | Periodo y línea; null si no se conocen |
| line_source | Procedencia de la línea |
| limit | Límite informado, si existe |

## Reglas de integridad

1. Nunca emparejar por nombre aproximado solamente; conservar fixtureId y participant IDs.
2. El partido debe coincidir y el mercado debe coincidir en periodo, línea y definición (incluida prórroga en NBA).
3. `changedAt` no sustituye a `capturedAt`; conservar ambos y medir retraso.
4. No asumir que `playerId=0` define una línea. Si el payload no expone línea, dejarla desconocida y excluirla de una comparación de totales/hándicap hasta resolverla con el catálogo/documentación.
5. Conservar flags inactivos para auditoría; el consenso actual solo admite casa activa, mercado activo, selección activa, sin suspensión y línea principal.
6. Quitar margen por casa y mercado antes de agregar casas. Detectar clones por vector completo de precios; no contar copias idénticas como votos independientes.
7. Mantener cada snapshot como observación inmutable. No sobrescribir un precio anterior.
8. Almacén separado del ledger EDGE; cualquier persistencia futura tendrá clave de idempotencia y control de duplicados.

## Ventanas de benchmark

- T-24h y T-60m: seleccionar la última captura no posterior al límite respectivo.
- Cierre: última captura estrictamente anterior al kickoff.
- El historial retrospectivo puede usarse para auditoría exploratoria, pero el holdout prospectivo debe registrar captura real y predicción EDGE emitida antes del kickoff.

## Estado de implementación

- `odds_store.py`: normalizador puro del payload actual `/odds`, sin llamadas de red ni escritura.
- `tests/test_odds_store.py`: pruebas de aplanado, UTC, filtros de elegibilidad, líneas desconocidas y precios inválidos.
- Aún no hay persistencia, sincronizador histórico, emparejamiento automático con EDGE ni comparador visible.
- No se modifica el modelo, el ledger de pronósticos, la interfaz ni `main`.


## Implementación histórica 1X2 (24-12-2026)

Se añadió `historical_odds_benchmark.py` como primera etapa pura del comparador retrospectivo:

- Reconstruye la última observación por casa y outcome con timestamp `<= cutoff`; nunca usa una cuota futura.
- Exige una terna 1X2 completa para cada casa y conserva timestamp/antigüedad por outcome.
- Excluye la casa completa si alguna selección está inactiva, falta o supera el umbral de frescura configurado. No retrocede a una cuota activa más antigua cuando la observación más reciente ya está inactiva.
- Recibe explícitamente el mapa `home/draw/away -> outcome_id`; no generaliza IDs entre deportes o mercados sin catálogo confirmado.
- Deduplica vectores idénticos de cuotas para no contar clones como casas independientes.
- Calcula no-vig por casa y consenso mediano únicamente con las casas elegibles. Si no hay datos suficientes, devuelve `insufficient_data` sin inventar consenso.

Pruebas nuevas: `tests/test_historical_odds_benchmark.py`. La reconstrucción aún no consulta APIs, no persiste históricos, no empareja resultados/ledger, no se conecta a Streamlit y no modifica el modelo ni `main`. La prueba automática del commit debe terminar antes de considerar esta capa validada.
