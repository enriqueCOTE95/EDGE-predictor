# OddsPapi — prueba de cuotas de un partido NBA para EDGE
**Fecha de captura:** 2026-12-23  
**Rama:** `edge-v2-development`  
**Workflow:** https://github.com/enriqueCOTE95/EDGE-predictor/actions/runs/51389952883

## Resultado
Prueba exitosa con dos solicitudes facturables:
1. `GET /v4/fixtures`: NBA (tournamentId 132), próximos partidos con cuotas para las tres casas elegidas.
2. `GET /v4/odds`: un único partido y las casas `bet365,betano.mx,winpot.mx`.

No se consultaron más fixtures ni se modificó el modelo. La clave no se imprimió. El JSON completo y sanitizado está en el artefacto de Actions por 14 días.

## Fixture
- NBA: Atlanta Hawks vs Detroit Pistons
- fixtureId: `id1100013273720028`
- Inicio: 2026-12-24 00:00 UTC (2026-12-23 18:00 hora del centro de México)
- statusId: 0; `hasOdds=true`

## Casas y cobertura
| Casa | Mercados activos | Precios activos |
|---|---:|---:|
| Bet365 | 469 | 2,422 |
| Betano México | 320 | 1,267 |
| Winpot México | 270 | 1,818 |

Las tres casas regresaron datos, activas y sin suspensión general en el fixture. Esto confirma cobertura en al menos un partido NBA, no en todos los juegos ni en todos los mercados.

## Ganador incluyendo prórroga
Mercado `marketId=111`, periodo `result`: outcome 111 = participante local; outcome 112 = visitante.

| Casa | Atlanta | Detroit | Overround |
|---|---:|---:|---:|
| Bet365 | 1.74 | 2.15 | 3.98% |
| Betano México | 1.75 | 2.10 | 4.76% |
| Winpot México | 1.69 | 2.10 | 6.79% |

Probabilidades no-vig por casa:

| Casa | Atlanta | Detroit |
|---|---:|---:|
| Bet365 | 55.27% | 44.73% |
| Betano México | 54.55% | 45.45% |
| Winpot México | 55.41% | 44.59% |

La mediana por selección queda en **55.27% / 44.73%**. Es una referencia descriptiva de este snapshot, no una evaluación de EDGE ni una recomendación de apuesta.

## Mercados de baloncesto identificados
El catálogo permite mapear ganador incl. prórroga (`moneyline/result`), resultado tiempo regular (`1x2/fulltime`), totales (`totals/result`) y hándicap (`spreads/result`). El test encontró datos en el mercado de ganador para las tres casas. La cobertura de totales y hándicaps debe comprobarse por línea exacta en cada partido.

## Cautelas y decisiones
- Los precios son snapshots; conservar timestamp de captura y `changedAt` por selección.
- Comparar solo la misma definición de mercado: tiempo regular vs incluyendo prórroga no son equivalentes.
- El consenso se calcula después de quitar margen individual por casa.
- La muestra de un partido solo demuestra conectividad y forma de respuesta, no rendimiento predictivo.
- No se alteró el modelo EDGE ni `main`.

## Estado
- Integración de lectura prematch: demostrada en un partido de fútbol y uno de baloncesto.
- Benchmark estadístico independiente: pendiente.
- No-vig: fórmula comprobada con ejemplos de ambos deportes.
