# EDGE V2 — evaluación prospectiva OddsPapi

**Estado:** evaluated
**Capturas registradas:** 3
**Comparaciones emparejadas:** 1
**Partidos pendientes de resultado:** 2

| Hito | Capturas | Emparejados | Pendientes | Log Loss EDGE | Log Loss mercado | Brier EDGE | Brier mercado |
|---|---:|---:|---:|---:|---:|---:|---:|
| T24 | 1 | 0 | 1 | — | — | — | — |
| T60 | 1 | 1 | 0 | 1.5199 | 1.5629 | 0.9680 | 1.0446 |
| CLOSE | 1 | 0 | 1 | — | — | — | — |

| Hito | Acuerdo EDGE-mercado sobre favorito | Acierto favorito EDGE | Acierto favorito mercado |
|---|---:|---:|---:|
| T24 | — | — | — |
| T60 | 1.0000 | 0.0000 | 0.0000 |
| CLOSE | — | — | — |

| Hito | Mercado | N | Acuerdo de lado | Log Loss EDGE | Log Loss mercado | Brier EDGE | Brier mercado | EV medio EDGE | ROI hipotético |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|

T-24, T-60 y CLOSE se evalúan por separado. CLOSE selecciona la última captura válida anterior al inicio. Un resultado pendiente no se interpreta como acierto ni fallo.
El acuerdo de favorito mide coincidencia de la clase con mayor probabilidad; no mide por sí solo calidad probabilística.
EV y ROI son diagnósticos retrospectivos de elegir siempre el lado más probable de EDGE al mejor precio capturado; no son recomendaciones ni prueban rentabilidad futura.
Los intervalos bootstrap son exploratorios y no ajustan el agrupamiento por competición o jornada.
Esta evaluación no demuestra superioridad general ni rentabilidad.
