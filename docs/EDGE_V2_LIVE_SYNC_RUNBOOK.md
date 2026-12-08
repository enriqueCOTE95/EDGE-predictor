# EDGE V2 — Guía de primera sincronización

## Alcance y protecciones

- Ejecutar únicamente el workflow `.github/workflows/edge-live-sync.yml` desde `edge-v2-development`.
- El sincronizador lee y escribe únicamente `data/football_live_matches.csv` y `data/football_sync_state.json`.
- No modifica `data/football_history.csv` ni `data/football_progress.json`.
- La escritura de calendario y estado se publica en un solo commit.
- No activar la fuente opcional API-Sports en la primera ejecución.

## Secrets requeridos en GitHub Actions

En el repositorio, abrir **Settings → Secrets and variables → Actions → New repository secret** y crear:

1. `EDGE_GITHUB_TOKEN`: token con acceso de escritura a Contents del repositorio `enriqueCOTE95/EDGE-predictor`. El workflow usa este token para publicar los dos archivos de datos.
2. `FOOTBALL_DATA_TOKEN`: token personal de Football-Data.org para consultar partidos.

No pegar estos valores en issues, archivos del repositorio, notebooks, ni conversaciones. No imprimirlos en logs.

Opcionales, no necesarios para la primera ejecución:
- `API_SPORTS_KEY`: clave de API-Sports.
- Para habilitar esa fuente en una ejecución manual, seleccionar `true` en el input `include_api_sports`. Consume cuota adicional y consulta fútbol y baloncesto.

## Ejecutar manualmente

1. Abrir **Actions → EDGE V2 - Live data sync**.
2. Seleccionar **Run workflow**.
3. Elegir la rama `edge-v2-development`.
4. Mantener `include_api_sports = false` para la primera ejecución.
5. Ejecutar y revisar el resumen del job. No compartir logs que contengan información privada.

## Validación posterior

- El job debe finalizar en verde.
- Revisar que se hayan creado/actualizado solamente:
  - `data/football_live_matches.csv`
  - `data/football_sync_state.json`
- Verificar en la página **Centro de partidos** que se leen registros y estado de la última ejecución.
- Si falla, no repetir varias veces a ciegas: revisar el mensaje de error, los permisos del token y la cuota/respuesta del proveedor.

## Ventana de consulta

La sincronización consulta desde el 4 de diciembre de 2026 como límite inferior, con tres días de retroceso desde la fecha local de México y diez días hacia adelante. Las solicitudes a Football-Data.org se dividen en bloques de hasta diez días.
