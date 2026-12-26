# EDGE V2 — evaluación prospectiva OddsPapi

**Estado:** evaluated
**Capturas registradas:** 3
**Comparaciones emparejadas:** 2
**Partidos pendientes de resultado:** 1

| Hito | Capturas | Emparejados | Pendientes | Log Loss EDGE | Log Loss mercado | Brier EDGE | Brier mercado |
|---|---:|---:|---:|---:|---:|---:|---:|
| T24 | 1 | 0 | 1 | — | — | — | — |
| T60 | 1 | 1 | 0 | 1.5199 | 1.5629 | 0.9680 | 1.0446 |
| CLOSE | 1 | 1 | 0 | 0.6031 | 0.7198 | 0.3078 | 0.3951 |

| Hito | Acuerdo EDGE-mercado sobre favorito | Acierto favorito EDGE | Acierto favorito mercado |
|---|---:|---:|---:|
| T24 | — | — | — |
| T60 | 1.0000 | 0.0000 | 0.0000 |
| CLOSE | 1.0000 | 1.0000 | 1.0000 |

| Hito | Mercado | N | Acuerdo de lado | Log Loss EDGE | Log Loss mercado | Brier EDGE | Brier mercado | EV medio EDGE | ROI hipotético |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CLOSE | away_goals_0.5 | 1 | 1.0000 | 0.1846 | 0.2007 | 0.0568 | 0.0661 | -0.0439 | 0.1500 |
| CLOSE | away_goals_1.5 | 1 | 1.0000 | 0.6324 | 0.5995 | 0.4393 | 0.4067 | -0.0861 | 0.7200 |
| CLOSE | away_goals_2.5 | 1 | 1.0000 | 0.3067 | 0.3593 | 0.1395 | 0.1822 | -0.0139 | 0.3400 |
| CLOSE | away_goals_3.5 | 1 | 1.0000 | 0.1116 | 0.1462 | 0.0223 | 0.0370 | -0.0161 | 0.1000 |
| CLOSE | away_goals_4.5 | 1 | 1.0000 | 0.0356 | 0.0736 | 0.0025 | 0.0101 | -0.0109 | 0.0250 |
| CLOSE | away_goals_5.5 | 1 | 1.0000 | 0.0099 | 0.0441 | 0.0002 | 0.0037 | -0.0039 | 0.0060 |
| CLOSE | btts | 1 | 1.0000 | 0.6202 | 0.4827 | 0.4272 | 0.2932 | -0.1771 | 0.5300 |
| CLOSE | dnb | 1 | 1.0000 | 0.3381 | 0.4444 | 0.1646 | 0.2575 | 0.0483 | 0.4700 |
| CLOSE | home_goals_0.5 | 1 | 1.0000 | 0.4356 | 0.3387 | 0.2494 | 0.1651 | -0.1397 | 0.3300 |
| CLOSE | home_goals_1.5 | 1 | 1.0000 | 0.3275 | 0.4932 | 0.1560 | 0.3031 | 0.1027 | 0.5300 |
| CLOSE | home_goals_2.5 | 1 | 1.0000 | 0.0921 | 0.1982 | 0.0155 | 0.0647 | 0.0397 | 0.1400 |
| CLOSE | home_goals_3.5 | 1 | 1.0000 | 0.0218 | 0.0749 | 0.0009 | 0.0104 | 0.0078 | 0.0300 |
| CLOSE | home_goals_4.5 | 1 | 1.0000 | 0.0043 | 0.0441 | 0.0000 | 0.0037 | 0.0016 | 0.0060 |
| CLOSE | total_0.5 | 1 | 1.0000 | 0.0614 | 0.0756 | 0.0071 | 0.0106 | -0.0219 | 0.0400 |
| CLOSE | total_1.5 | 1 | 1.0000 | 0.2581 | 0.2086 | 0.1035 | 0.0709 | -0.0807 | 0.1900 |
| CLOSE | total_2.5 | 1 | 1.0000 | 0.6244 | 0.5075 | 0.4313 | 0.3168 | -0.1430 | 0.6000 |
| CLOSE | total_3.5 | 1 | 1.0000 | 0.3751 | 0.5083 | 0.1957 | 0.3176 | 0.0995 | 0.6000 |
| CLOSE | total_4.5 | 1 | 1.0000 | 0.1692 | 0.2642 | 0.0485 | 0.1078 | 0.0470 | 0.2400 |
| CLOSE | total_5.5 | 1 | 1.0000 | 0.0693 | 0.1422 | 0.0090 | 0.0351 | 0.0263 | 0.1000 |
| CLOSE | total_6.5 | 1 | 1.0000 | 0.0256 | 0.0704 | 0.0013 | 0.0092 | 0.0040 | 0.0300 |
| CLOSE | total_7.5 | 1 | 1.0000 | 0.0085 | 0.0467 | 0.0001 | 0.0042 | 0.0014 | 0.0100 |

T-24, T-60 y CLOSE se evalúan por separado. CLOSE selecciona la última captura válida anterior al inicio. Un resultado pendiente no se interpreta como acierto ni fallo.
El acuerdo de favorito mide coincidencia de la clase con mayor probabilidad; no mide por sí solo calidad probabilística.
EV y ROI son diagnósticos retrospectivos de elegir siempre el lado más probable de EDGE al mejor precio capturado; no son recomendaciones ni prueban rentabilidad futura.
Los intervalos bootstrap son exploratorios y no ajustan el agrupamiento por competición o jornada.
Esta evaluación no demuestra superioridad general ni rentabilidad.
