# EDGE V2 — Protocolo de benchmark contra el mercado de apuestas

## Objetivo
Medir si EDGE aporta información predictiva adicional frente a las probabilidades implícitas de las casas, sin confundir porcentaje de acierto con calidad probabilística ni rentabilidad.

Este protocolo es de investigación. No activa mercados, no recomienda apuestas y no modifica el modelo de producción.

## Regla de datos antes de programar el comparador
No incorporar cuotas históricas de un proveedor hasta verificar por escrito que su licencia permite el uso previsto en EDGE, incluso si el proyecto es personal y no comercial. Registrar proveedor, licencia/permiso, fecha de consulta y restricciones. No automatizar scraping ni reutilizar datos con términos incompatibles.

## Unidad de observación
Una observación debe identificar inequívocamente:
- deporte y competición;
- partido y equipos local/visitante;
- kickoff UTC;
- mercado y periodo (90 minutos, tiempo reglamentario, primera mitad, etc.);
- línea exacta cuando aplique (por ejemplo, total 2.5);
- resultado posible (local/empate/visitante, over/under, sí/no);
- casa y cuota decimal;
- timestamp UTC de captura de la cuota;
- proveedor e identificador original del evento;
- estado de liquidación y resultado, si ya existe.

No emparejar partidos solo por nombres aproximados. Normalizar nombres y horarios, conservar los IDs originales y enviar ambigüedades a revisión manual.

## Ventanas de comparación
Conservar snapshots separados:
1. T-24h: snapshot más cercano disponible sin ser posterior a kickoff menos 24 horas.
2. T-60m: snapshot más cercano disponible sin ser posterior a kickoff menos 60 minutos.
3. Cierre: último snapshot prepartido disponible, siempre anterior al kickoff.

La predicción EDGE debe compararse con el snapshot del mercado que corresponda al momento en que EDGE habría emitido esa predicción. El cierre se reporta también como benchmark final, pero nunca se usa como entrada para una predicción emitida antes.

## Conversión de cuotas a probabilidades
- Cuotas decimales válidas: mayores que 1.00.
- Quitar el margen de cada casa por separado antes de agregar casas.
- Para 1X2: normalizar las tres probabilidades implícitas de cada casa para que sumen 1; después calcular consenso mediano por resultado y renormalizar la terna.
- Para mercados de dos vías: quitar margen entre Over/Under o Sí/No por casa y línea exacta.
- No combinar mercados, periodos o líneas diferentes.
- Conservar las probabilidades originales con margen y las probabilidades sin margen.
- Para líneas con push o asiáticas, evaluar con liquidación correcta (win/half-win/push/half-loss/loss); no tratarlas como binarias simples.

## Métricas obligatorias
Para cada mercado y ventana temporal, siempre sobre el mismo conjunto de partidos:
- Log Loss y Brier Score (primarios para calidad probabilística).
- Accuracy (secundaria; no sustituye calibración).
- Curvas de calibración y error por bandas de probabilidad.
- Tamaño de muestra y cobertura de datos.
- Intervalos de confianza pareados por bootstrap, agrupando por partido y preservando bloques temporales/competición cuando sea posible.

Para 1X2, comparar vectores completos de tres probabilidades. No calibrar local/empate/visitante como tres modelos binarios independientes.

Para goles, comparar únicamente líneas idénticas. Separar goles totales, goles por equipo, BTTS y primera mitad. Reportar cada mercado por separado.

ROI solo se calcula si existen cuotas ejecutables observadas antes del kickoff, reglas de liquidación completas y una política de selección definida de antemano. Reportar yield, número de apuestas, turnover y drawdown; no inferir rentabilidad de Log Loss o accuracy.

## Diseño estadístico
- Walk-forward estricto: entrenamiento y ajuste solo con fechas anteriores al partido evaluado.
- EDGE y mercado deben evaluarse en la misma muestra emparejada.
- Publicar resultados globales y por competición/temporada, sin seleccionar subgrupos después de ver los resultados.
- Separar una ventana prospectiva intocable para confirmar cualquier hallazgo.
- Reportar diferencias EDGE menos mercado y sus intervalos; no declarar superioridad por una diferencia puntual pequeña.
- Congelar la versión del modelo, calibrador, fuente de cuotas y reglas antes de abrir la ventana prospectiva.

## Criterios para declarar una mejora
No declarar EDGE superior por mayor accuracy aislada. La evidencia mínima debe mostrar:
1. mejora consistente de Log Loss y Brier frente al consenso sin margen en la misma muestra;
2. calibración no inferior y estable por bandas;
3. resultado consistente en más de una temporada/competición con cobertura suficiente;
4. intervalo de confianza de la diferencia que descarte una ventaja atribuible al ruido, o una conclusión explícita de evidencia insuficiente;
5. confirmación prospectiva independiente.

## Estado
- El repositorio ya contiene funciones neutrales para quitar margen y calcular probabilidades justas/EV en `odds_analysis.py`.
- Aún no se ha confirmado una fuente autorizada de snapshots históricos ni existe un ledger de cuotas históricas emparejado con los pronósticos EDGE.
- Por tanto, todavía no es válido afirmar que EDGE iguala o supera a las casas.
- Este documento define el protocolo; no modifica cálculos ni activa ningún mercado.


## Implementación de snapshots históricos binarios (24-12-2026)

Se añadieron `build_historical_two_way_snapshots` y `analyze_historical_two_way_snapshot` en `historical_odds_benchmark.py`, junto con `analyze_two_way_market_no_vig` en `odds_analysis.py`.

La capa:
- requiere exactamente dos IDs de outcome confirmados por mercado;
- conserva el player_id para no mezclar líneas/selecciones distintas;
- recibe periodo y línea como metadatos explícitos del catálogo, no los infiere;
- exige ambas cuotas, activas y frescas, por casa;
- excluye una casa completa si una selección está ausente, inactiva o stale;
- deduplica vectores de precios idénticos;
- exige dos casas independientes para publicar consenso mediano sin margen.

Se limita a mercados binarios mutuamente excluyentes/exhaustivos sin push. No se debe usar directamente para hándicap asiático, líneas enteras con devolución, cuartos de línea ni liquidaciones half-win/half-loss. Esas familias requieren modelar su distribución de liquidación, no solo una probabilidad binaria.

Pruebas añadidas en `tests/test_historical_odds_benchmark.py`. Aún no existe emparejamiento con resultados ni evaluación Log Loss/Brier frente a EDGE; esta etapa solo reconstruye y resume snapshots. La ejecución CI del commit más reciente debe finalizar antes de darla por validada.
