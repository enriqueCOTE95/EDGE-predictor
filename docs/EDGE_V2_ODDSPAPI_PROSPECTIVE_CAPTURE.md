# EDGE V2 — capturas prospectivas OddsPapi

## Propósito
Este flujo experimental captura, en una misma ventana temporal, el pronóstico 1X2 de EDGE y el consenso no-vig de casas para el mismo partido en dos hitos: T-24h y T-60m.

## Funcionamiento
- Solo examina partidos de fútbol ya presentes en `data/football_live_matches.csv`.
- Solo consulta OddsPapi cuando un partido local entra en la ventana de T-24h o T-60m; si no hay partidos en esas ventanas, no consume solicitudes.
- Descubre fixtures próximos con `/v4/fixtures` y solicita precios actuales con `/v4/odds`.
- Acepta coincidencia exacta de local/visitante después de normalizar acentos, puntuación y prefijos/sufijos genéricos de clubes (por ejemplo, FC/AFC), más kickoff dentro de 60 segundos. No hay fuzzy matching. Los candidatos cercanos de partidos no mapeados se guardan solo para revisión manual.
- Usa el mercado 1X2 fulltime verificado (market 101; outcomes 101/102/103).
- Exige dos o más casas con bookmaker activo, mercado activo, selección activa y mercado no suspendido. Elimina vectores de precios idénticos para no contar clones evidentes dos veces.
- Convierte cada vector de cuotas a probabilidades no-vig y calcula la mediana entre casas; normaliza la mediana para que sume 1.
- Genera la predicción EDGE después de capturar el mercado. Así, el timestamp del mercado no es posterior al timestamp del pronóstico. EDGE no consume precios de casas.
- Conserva una sola captura por partido e hito mediante una clave estable `fixture_record_key|T24/T60`.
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
- Los resultados T-24 y T-60 deben analizarse por separado. No mezclar checkpoints ni seleccionar el que favorezca a EDGE.

## Estado
Experimental y aislado. No se modifica `main`, no se promueve ningún modelo y no se concluye superioridad sobre las casas hasta contar con una muestra prospectiva suficiente y auditada.


## Limitación de activación automática
El repositorio tiene `main` como rama predeterminada. GitHub solo ejecuta eventos `schedule` y `workflow_dispatch` cuando el archivo de workflow existe en la rama predeterminada. Para respetar el bloqueo de no modificar `main`, este workflow se conserva en desarrollo y no se presenta como una captura periódica ya activa. Los disparadores de desarrollo sirven para pruebas al cambiar el script; la programación recurrente requiere autorización explícita para agregar únicamente el archivo de orquestación a `main`, manteniendo todo el código de captura y los datos en `edge-v2-development`.


## Persistencia
El workflow sube un artefacto de diagnóstico y copia del CSV en cada ejecución. Antes de publicar nuevas filas, sincroniza con el HEAD más reciente de desarrollo y reintenta el push ante una carrera de commits; los snapshots mantienen una clave idempotente por partido e hito.


## Evaluación cuando finalicen los partidos
Ejecutar `python scripts/run_oddspapi_prospective_evaluation.py` en la rama de desarrollo después de que el ledger registre resultados finales. El evaluador:
- empareja por `fixture_record_key` y usa las probabilidades congeladas de cada captura, no las de revisiones posteriores;
- excluye resultados pendientes, scores conflictivos, capturas fuera de tolerancia y snapshots sin validez temporal;
- evalúa T-24 y T-60 por separado mediante `matched_odds_evaluation.py`;
- produce JSON y Markdown en `reports/oddspapi_prospective_evaluation.*`;
- informa Log Loss, Brier, accuracy, calibración y bootstrap pareado exploratorio cuando hay partidos emparejados.
