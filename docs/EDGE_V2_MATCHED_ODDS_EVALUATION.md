# EDGE V2 — evaluación emparejada contra el consenso 1X2

## Objetivo
Evaluar EDGE y el consenso no-vig de las casas en exactamente los mismos partidos, resultados y snapshots prepartido. Este módulo es puro: no consulta APIs, no escribe archivos, no modifica el ledger ni el modelo.

## Contrato de entrada
- Filas del ledger data/football_predictions.csv ya evaluadas (snapshot_status=EVALUATED), con record_key, kickoff_utc, generated_at_utc, model_version, probabilidades home/draw/away y marcador final.
- Snapshots históricos previamente reconstruidos y analizados, con fixture_id, cutoff_utc, status=ok y market_analysis.consensus_median_no_vig.
- Mapeo explícito y verificado fixture_id -> record_key. No se hace fuzzy matching de equipos ni fechas.

## Controles contra leakage
1. El pronóstico EDGE debe tener generated_at_utc < kickoff_utc.
2. El snapshot de mercado debe tener cutoff_utc < kickoff_utc.
3. Para la comparación contemporánea por defecto, cutoff_utc <= generated_at_utc: el mercado no puede utilizar información posterior al pronóstico EDGE.
4. Si OddsPapi proporciona trueStartTime, la validación de prepartido utiliza esa hora real; de lo contrario utiliza el kickoff del ledger. El cierre se reconstruye con la última observación estrictamente anterior al inicio real.
5. Solo se admiten resultados finales del ledger y vectores completos que sumen 1.
6. Cada par conserva versión del modelo, timestamps, fixture y record_key.
7. Un snapshot sin consenso suficiente o sin mapeo explícito se excluye con motivo auditable.

Para un benchmark de cierre separado se puede desactivar el control 3, pero el resultado debe etiquetarse como benchmark de cierre y nunca interpretarse como información disponible al generar EDGE.

## Métricas
- Log Loss multicategoría 1X2.
- Brier multicategoría como suma de errores cuadrados de las tres clases.
- Accuracy como métrica secundaria.
- Calibración por clase y bandas de probabilidad.
- Diferencias EDGE menos mercado sobre el mismo conjunto emparejado.
- Intervalos exploratorios bootstrap pareados al nivel de partido (2,000 réplicas, semilla fija); no ajustan agrupamiento por competición/jornada.

## Límites
Los intervalos bootstrap son exploratorios, a nivel de partido y no ajustan dependencia por competición o jornada. Una muestra pequeña o seleccionada no demuestra superioridad. Antes de comparar resultados reales se requiere confirmar licencia/uso permitido de la fuente, catálogo de mercado, mapeo de fixture y cobertura temporal. La confirmación definitiva requiere holdout prospectivo independiente.
