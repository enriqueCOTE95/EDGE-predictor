# OddsPapi — prueba de cuotas de un partido para EDGE
**Fecha de captura:** 2026-12-23  
**Rama:** `edge-v2-development`  
**Workflow:** https://github.com/enriqueCOTE95/EDGE-predictor/actions/runs/51389515495

## Resultado
Prueba exitosa con dos solicitudes facturables:
1. `GET /v4/fixtures`: Liga MX Apertura, próximos partidos, `hasOdds=true`, casas seleccionadas.
2. `GET /v4/odds`: un solo partido, limitado a `bet365,betano.mx,winpot.mx`.

No se consultaron otros fixtures ni se modificó el modelo. La clave no se imprimió. El reporte JSON sanitizado quedó como artefacto de Actions por 14 días.

## Fixture devuelto
- Liga: Liga MX, Apertura (tournamentId 27464)
- Partido: Atlante FC vs Querétaro FC
- fixtureId: `id1002746477839478`
- Inicio: 2027-01-09 01:00 UTC (2027-01-08 19:00 hora del centro de México)
- statusId: 0 (próximo)
- hasOdds: true

## Casas y cobertura
Las tres casas solicitadas regresaron datos, activas y sin suspensión general en el fixture:

| Casa | Mercados activos | Precios activos |
|---|---:|---:|
| Bet365 | 30 | 125 |
| Betano México | 92 | 267 |
| Winpot México | 104 | 314 |

Esto confirma que la API devuelve datos de estas tres casas para al menos un fixture de Liga MX. No demuestra cobertura universal en todas las fechas o partidos.

## 1X2 — ejemplo de comparación sin margen
Los precios decimales encontrados para el mercado `marketId=101` (outcomes 101=1, 102=X, 103=2) fueron:

| Casa | Local | Empate | Visitante | Overround |
|---|---:|---:|---:|---:|
| Bet365 | 2.20 | 3.40 | 3.00 | 8.20% |
| Betano México | 2.25 | 3.50 | 3.10 | 5.27% |
| Winpot México | 2.143 | 3.333 | 3.10 | 8.92% |

Cálculo no-vig por casa: (p_i=(1/cuota_i)/sum_j(1/cuota_j)).

| Casa | Prob. local no-vig | Prob. empate no-vig | Prob. visitante no-vig |
|---|---:|---:|---:|
| Bet365 | 42.01% | 27.18% | 30.81% |
| Betano México | 42.22% | 27.14% | 30.64% |
| Winpot México | 42.84% | 27.54% | 29.62% |

Mediana simple de las tres casas: 42.22% / 27.18% / 30.64%. Renormalizada para sumar exactamente 100%: aproximadamente **42.20% / 27.17% / 30.63%**. Este consenso es solo ilustrativo; no es una evaluación del modelo EDGE ni una señal de apuesta.

## Calidad temporal y cautelas
- La captura API se realizó el 23 de diciembre de 2026 a las 17:04 UTC.
- Los campos `changedAt` de Bet365 y Betano para 1X2 eran del 21 de diciembre; Winpot reportó cambio el 23 de diciembre. Las tres fuentes no estaban sincronizadas en el mismo instante.
- `changedAt` no debe confundirse con la hora de captura del snapshot. El sistema debe guardar ambas.
- En esta primera prueba, el endpoint de cuotas entregó el mismo mercado 1X2 y varios mercados de goles/BTTS en las tres casas, pero no todos los mercados tuvieron la misma cobertura.
- Las cuotas pueden cambiar o suspenderse. Se deben validar `bookmakerIsActive`, `suspended`, `marketActive`, `active`, `mainLine` y `changedAt` antes de incluir un precio.

## Decisiones para el benchmark
1. Usar mercados con correspondencia exacta de periodo, línea y selección.
2. Calcular no-vig por casa y mercado antes de agregar casas.
3. No promediar slugs duplicados ni precios sin independencia comprobada.
4. Guardar timestamp de captura UTC, timestamp de cambio, casa, fixtureId, marketId, outcomeId, línea y precio.
5. Capturar snapshots separados (por ejemplo T-24h, T-60m y cierre) solo en un conjunto de partidos elegido para controlar cuota.
6. Comparar con EDGE únicamente predicciones generadas antes del partido y con el mismo mercado/línea.
7. Mantener las cuotas fuera del ledger de pronósticos hasta que se diseñe y pruebe un almacén separado.

## Estado
- Integración de lectura: demostrada para un fixture.
- Diagnóstico de cuenta posterior a las pruebas: 8 de 250 solicitudes usadas; 242 restantes (el endpoint /account no consume cuota).
- Benchmark histórico/estadístico: aún no ejecutado.
- Modificaciones al modelo: ninguna.
- Rama `main`: sin cambios.
