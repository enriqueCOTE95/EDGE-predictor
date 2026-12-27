# EDGE V2 — evaluación prospectiva OddsPapi

**Estado:** evaluated
**Capturas registradas:** 7
**Comparaciones emparejadas:** 5
**Partidos pendientes de resultado:** 2

| Hito | Capturas | Emparejados | Pendientes | Log Loss EDGE | Log Loss mercado | Brier EDGE | Brier mercado |
|---|---:|---:|---:|---:|---:|---:|---:|
| T24 | 1 | 1 | 0 | 1.0592 | 0.7759 | 0.6435 | 0.4374 |
| T60 | 3 | 2 | 1 | 1.2896 | 1.1696 | 0.8057 | 0.7412 |
| CLOSE | 3 | 2 | 1 | 0.8312 | 0.7121 | 0.4756 | 0.3892 |

| Hito | Acuerdo EDGE-mercado sobre favorito | Acierto favorito EDGE | Acierto favorito mercado |
|---|---:|---:|---:|
| T24 | 0.0000 | 0.0000 | 1.0000 |
| T60 | 0.5000 | 0.0000 | 0.5000 |
| CLOSE | 0.5000 | 0.5000 | 1.0000 |

| Hito | Mercado | N | Acuerdo de lado | Log Loss EDGE | Log Loss mercado | Brier EDGE | Brier mercado | EV medio EDGE | ROI hipotético |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| T60 | away_goals_0.5 | 1 | 1.0000 | 1.1573 | 1.2309 | 0.9403 | 1.0024 | -0.0949 | -1.0000 |
| T60 | away_goals_1.5 | 1 | 1.0000 | 0.3884 | 0.4745 | 0.2072 | 0.2855 | 0.0172 | 0.5000 |
| T60 | away_goals_2.5 | 1 | 1.0000 | 0.1181 | 0.1823 | 0.0248 | 0.0556 | -0.0047 | 0.1200 |
| T60 | away_goals_3.5 | 1 | 1.0000 | 0.0306 | 0.0725 | 0.0018 | 0.0098 | -0.0059 | 0.0250 |
| T60 | btts | 1 | 0.0000 | 0.6178 | 0.9278 | 0.4248 | 0.7311 | 0.2777 | 1.3700 |
| T60 | dnb | 1 | 0.0000 | 0.7228 | 0.4700 | 0.5296 | 0.2812 | 0.3122 | -1.0000 |
| T60 | home_goals_0.5 | 1 | 1.0000 | 0.3973 | 0.2263 | 0.2150 | 0.0821 | -0.2068 | 0.1800 |
| T60 | home_goals_1.5 | 1 | 0.0000 | 1.1824 | 0.6529 | 0.9618 | 0.4597 | 0.3522 | -1.0000 |
| T60 | home_goals_2.5 | 1 | 1.0000 | 0.1083 | 0.3254 | 0.0211 | 0.1543 | 0.1665 | 0.3000 |
| T60 | home_goals_3.5 | 1 | 1.0000 | 0.0273 | 0.1276 | 0.0014 | 0.0287 | 0.0607 | 0.0900 |
| T60 | home_goals_4.5 | 1 | 1.0000 | 0.0058 | 0.0668 | 0.0001 | 0.0083 | 0.0191 | 0.0250 |
| T60 | home_goals_5.5 | 1 | 1.0000 | 0.0010 | 0.0441 | 0.0000 | 0.0037 | 0.0040 | 0.0050 |
| T60 | total_0.5 | 1 | 1.0000 | 0.1088 | 0.0850 | 0.0212 | 0.0133 | -0.0582 | 0.0500 |
| T60 | total_1.5 | 1 | 1.0000 | 0.4113 | 0.2379 | 0.2275 | 0.0897 | -0.1914 | 0.2200 |
| T60 | total_2.5 | 1 | 0.0000 | 0.5053 | 0.8584 | 0.3147 | 0.6639 | 0.3877 | 1.3000 |
| T60 | total_3.5 | 1 | 1.0000 | 0.2170 | 0.4603 | 0.0761 | 0.2722 | 0.2235 | 0.5200 |
| T60 | total_4.5 | 1 | 1.0000 | 0.0840 | 0.2405 | 0.0130 | 0.0914 | 0.1125 | 0.2100 |
| T60 | total_5.5 | 1 | 1.0000 | 0.0289 | 0.1246 | 0.0016 | 0.0275 | 0.0492 | 0.0800 |
| T60 | total_6.5 | 1 | 1.0000 | 0.0088 | 0.0642 | 0.0002 | 0.0077 | 0.0209 | 0.0300 |
| CLOSE | away_goals_0.5 | 2 | 1.0000 | 0.6709 | 0.7075 | 0.4985 | 0.5274 | -0.0649 | -0.4250 |
| CLOSE | away_goals_1.5 | 2 | 1.0000 | 0.5104 | 0.5267 | 0.3233 | 0.3365 | -0.0345 | 0.6100 |
| CLOSE | away_goals_2.5 | 2 | 1.0000 | 0.2124 | 0.2611 | 0.0822 | 0.1137 | -0.0049 | 0.2350 |
| CLOSE | away_goals_3.5 | 2 | 1.0000 | 0.0711 | 0.1093 | 0.0121 | 0.0234 | -0.0110 | 0.0625 |
| CLOSE | away_goals_4.5 | 2 | 1.0000 | 0.0212 | 0.0577 | 0.0013 | 0.0067 | -0.0063 | 0.0150 |
| CLOSE | away_goals_5.5 | 1 | 1.0000 | 0.0099 | 0.0441 | 0.0002 | 0.0037 | -0.0039 | 0.0060 |
| CLOSE | btts | 2 | 0.5000 | 0.6190 | 0.6933 | 0.4260 | 0.5006 | 0.0584 | 0.9650 |
| CLOSE | dnb | 2 | 0.5000 | 0.5305 | 0.4379 | 0.3471 | 0.2515 | 0.2574 | -0.2650 |
| CLOSE | home_goals_0.5 | 2 | 1.0000 | 0.4164 | 0.2697 | 0.2322 | 0.1156 | -0.1833 | 0.2400 |
| CLOSE | home_goals_1.5 | 2 | 0.5000 | 0.7549 | 0.5497 | 0.5589 | 0.3582 | 0.2691 | -0.2350 |
| CLOSE | home_goals_2.5 | 2 | 1.0000 | 0.1002 | 0.2752 | 0.0183 | 0.1205 | 0.1166 | 0.2350 |
| CLOSE | home_goals_3.5 | 2 | 1.0000 | 0.0245 | 0.1105 | 0.0012 | 0.0237 | 0.0391 | 0.0650 |
| CLOSE | home_goals_4.5 | 2 | 1.0000 | 0.0051 | 0.0583 | 0.0001 | 0.0068 | 0.0104 | 0.0155 |
| CLOSE | home_goals_5.5 | 1 | 1.0000 | 0.0010 | 0.0441 | 0.0000 | 0.0037 | 0.0050 | 0.0060 |
| CLOSE | total_0.5 | 2 | 1.0000 | 0.0851 | 0.0765 | 0.0142 | 0.0108 | -0.0445 | 0.0400 |
| CLOSE | total_1.5 | 2 | 1.0000 | 0.3347 | 0.2202 | 0.1655 | 0.0783 | -0.1427 | 0.1950 |
| CLOSE | total_2.5 | 2 | 0.5000 | 0.5648 | 0.6974 | 0.3730 | 0.5044 | 0.1374 | 0.9750 |
| CLOSE | total_3.5 | 2 | 1.0000 | 0.2961 | 0.4978 | 0.1359 | 0.3076 | 0.1816 | 0.5850 |
| CLOSE | total_4.5 | 2 | 1.0000 | 0.1266 | 0.2562 | 0.0307 | 0.1022 | 0.0889 | 0.2350 |
| CLOSE | total_5.5 | 2 | 1.0000 | 0.0491 | 0.1346 | 0.0053 | 0.0318 | 0.0426 | 0.0950 |
| CLOSE | total_6.5 | 2 | 1.0000 | 0.0172 | 0.0695 | 0.0007 | 0.0090 | 0.0124 | 0.0300 |
| CLOSE | total_7.5 | 2 | 1.0000 | 0.0055 | 0.0462 | 0.0001 | 0.0041 | 0.0045 | 0.0100 |

T-24, T-60 y CLOSE se evalúan por separado. CLOSE selecciona la última captura válida anterior al inicio. Un resultado pendiente no se interpreta como acierto ni fallo.
El acuerdo de favorito mide coincidencia de la clase con mayor probabilidad; no mide por sí solo calidad probabilística.
EV y ROI son diagnósticos retrospectivos de elegir siempre el lado más probable de EDGE al mejor precio capturado; no son recomendaciones ni prueban rentabilidad futura.
Los intervalos bootstrap son exploratorios y no ajustan el agrupamiento por competición o jornada.
Esta evaluación no demuestra superioridad general ni rentabilidad.
