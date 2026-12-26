# EDGE V2 — capturas prospectivas OddsPapi

## Propósito
Este flujo experimental captura, en una misma ventana temporal, el pronóstico 1X2 de EDGE y el consenso no-vig de casas para el mismo partido en dos hitos: T-24h, T-60m y cierre (última captura previa al inicio).

## Funcionamiento
- Solo examina partidos de fútbol ya presentes en `data/football_live_matches.csv`.
- Solo consulta OddsPapi cuando un partido local entra en una ventana de T-24h, T-60m o los últimos 35 minutos antes del inicio; si no hay partidos en esas ventanas, no consume solicitudes.
- Descubre fixtures próximos con `/v4/fixtures` y solicita precios actuales con `/v4/odds`.
- Acepta coincidencia exacta de local/visitante después de normalizar acentos, puntuación y prefijos/sufijos genéricos de clubes (por ejemplo, FC/AFC), más kickoff dentro de 60 segundos. No hay fuzzy matching. Los candidatos cercanos de partidos no mapeados se guardan solo para revisión manual.
- Usa el mercado 1X2 fulltime verificado (market 101; outcomes 101/102/103).
- Exige dos o más casas con bookmaker activo, mercado activo, selección activa y mercado no suspendido. Elimina vectores de precios idénticos para no contar clones evidentes dos veces.
- Convierte cada vector de cuotas a probabilidades no-vig y calcula la mediana entre casas; normaliza la mediana para que sume 1.
- Genera la predicción EDGE después de capturar el mercado. Así, el timestamp del mercado no es posterior al timestamp del pronóstico. EDGE no consume precios de casas.
- Conserva una sola captura por partido en T-24/T-60 mediante clave estable. En CLOSE permite capturas sucesivas por ejecución programada; la evaluación selecciona la última captura válida anterior al inicio real/scheduled kickoff.
- Escribe únicamente en `data/oddspapi_prospective_snapshots.csv` de `edge-v2-development`.
- Genera `oddspapi_prospective_capture_run.json` en cada ejecución y lo publica como artefacto sanitizado, incluso si no había partidos objetivo o no hubo consenso suficiente.

## Límites y controles
- Tolerancia del hito: ±20 minutos; el desfase real se guarda en cada fila.
- La predicción EDGE debe generarse como máximo 5 minutos después de capturar el mercado; el delta exacto se conserva y las capturas fuera de ese límite se descartan.
- Máximo 20 solicitudes individuales de cuotas por ejecución, además de una consulta de fixtures, para limitar consumo de cuota.
- Una captura sin dos casas independientes se descarta y puede reintentarse en la siguiente ejecución dentro de la ventana.
- Los flags de actividad son la regla de frescura: un `changedAt` antiguo por sí solo no invalida un precio si el proveedor indica que sigue recolectando activamente la casa.
- Las capturas son 1X2 únicamente en esta primera fase. No cambian el modelo, el ledger original ni la interfaz.
- El benchmark solo será evaluable después de que el resultado final se encuentre en el ledger. Se deberá emparejar por fixture y evaluar Log Loss, Brier y calibración sobre exactamente los mismos partidos.
- Los resultados T-24, T-60 y CLOSE deben analizarse por separado. CLOSE solo admite capturas anteriores al inicio y escoge la más reciente disponible; una programación cada 30 minutos no garantiza una captura exactamente a T-1 minuto. No mezclar checkpoints ni seleccionar el que favorezca a EDGE.

## Estado
Experimental y aislado. No se modifica `main`, no se promueve ningún modelo y no se concluye superioridad sobre las casas hasta contar con una muestra prospectiva suficiente y auditada.


## Programación automática
Se añadió únicamente `.github/workflows/edge-oddspapi-scheduled-capture.yml` a `main`, porque GitHub exige que los workflows programados existan en la rama predeterminada. Ese archivo hace checkout explícito de `edge-v2-development`, ejecuta el script de esa rama y confirma únicamente el CSV de capturas en desarrollo. El código, el evaluador, los reportes y los datos permanecen en `edge-v2-development`.


## Persistencia
El workflow sube un artefacto de diagnóstico y copia del CSV en cada ejecución. Antes de publicar nuevas filas, sincroniza con el HEAD más reciente de desarrollo y reintenta el push ante una carrera de commits; los snapshots mantienen una clave idempotente por partido e hito.


## Evaluación cuando finalicen los partidos
Ejecutar `python scripts/run_oddspapi_prospective_evaluation.py` en la rama de desarrollo después de que el ledger registre resultados finales. El evaluador:
- empareja por `fixture_record_key` y usa las probabilidades congeladas de cada captura, no las de revisiones posteriores;
- excluye resultados pendientes, scores conflictivos, capturas fuera de tolerancia y snapshots sin validez temporal;
- evalúa T-24 y T-60 por separado mediante `matched_odds_evaluation.py`;
- produce JSON y Markdown en `reports/oddspapi_prospective_evaluation.*`;
- informa Log Loss, Brier, accuracy, calibración y bootstrap pareado exploratorio cuando hay partidos emparejados.

## Mercados adicionales capturados

El catálogo OddsPapi v4 y la respuesta de prueba de un fixture confirmaron los mercados de tiempo completo. El capturador experimental guarda en `markets_json` las probabilidades EDGE congeladas, el consenso sin margen por mercado, el número de casas independientes y las cuotas/precios y marcas de tiempo por casa.

- 1X2: market 101 (se conserva además en las columnas históricas).
- Ambos equipos marcan: market 104.
- Totales de partido: líneas 0.5 a 7.5, markets 106, 108, 1010, 1012, 1014, 1016, 1018 y 1020.
- Goles del equipo 1/local: líneas 0.5 a 7.5, markets 10224 a 10238.
- Goles del equipo 2/visitante: líneas 0.5 a 7.5, markets 10240 a 10254.
- Draw No Bet: market 10214; los empates se excluyen de la evaluación condicional DNB porque la apuesta se devuelve.

Cada consenso exige al menos dos casas independientes; vectores idénticos se deduplican para no inflar el número de casas. La evaluación adicional calcula Log Loss, Brier, acierto, coincidencia de lado favorito y un diagnóstico de EV/ROI hipotético usando la mejor cuota capturada para la selección más probable de EDGE. Ese ROI es solo retrospectivo y no representa rentabilidad futura ni una recomendación.

Primer goleador está en el catálogo (market 10216), pero no se captura como comparación EDGE hasta que el modelo genere una probabilidad propia de ese mercado.
