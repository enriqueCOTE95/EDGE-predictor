# EDGE V2 — Estrategia de datos multifuente

## Principios
- Consultar fuentes disponibles y autorizadas sin prometer cobertura no ofrecida.
- Guardar proveedor e ID original por registro.
- No tratar IDs de proveedores distintos como equivalentes.
- Mantener observaciones de cada proveedor separadas hasta resolver identidades de partidos.
- Un error HTTP, JSON inválido o cuota excedida nunca significa cero partidos.
- Los campos ausentes permanecen vacíos; no se inventan.
- Los registros de calendario son mutables; los futuros snapshots de pronóstico serán inmutables.

## Almacenamiento aislado
- data/football_history.csv: histórico cerrado y protegido.
- data/football_progress.json: progreso del histórico, protegido.
- data/football_live_matches.csv: calendario y resultados recientes por proveedor.
- data/football_sync_state.json: auditoría de ventanas, fuentes y estado.

El sincronizador no llama al colector histórico y no escribe sus archivos.

## Fuentes iniciales
Football-Data.org aporta el primer flujo de fútbol. La cobertura depende del plan, competición y temporada habilitados.
API-Sports dispone de adaptadores para fútbol y baloncesto. Solo se activa si existe API_SPORTS_KEY y EDGE_SYNC_API_SPORTS=true. Se consulta por día y consume cuota; por defecto está desactivado.

## Identidad y actualización
La clave primaria es source:sport:source_match_id. Esto evita colisiones entre proveedores. La nueva respuesta del mismo proveedor reemplaza el estado mutable anterior para reflejar cambios de horario, estado y marcador. Los registros de otras fuentes permanecen separados.

## Seguridad y operación
- El script exige EDGE_GITHUB_BRANCH=edge-v2-development.
- El token de escritura se entrega como secreto EDGE_GITHUB_TOKEN.
- La automatización creada es manual (workflow_dispatch) en la rama de desarrollo.
- No se configura schedule todavía: GitHub ejecuta los workflows programados desde la rama predeterminada. Automatizar sin tocar main requiere una decisión explícita sobre un workflow disparador en la rama predeterminada o un scheduler externo.
- Secretos requeridos en GitHub Actions: EDGE_GITHUB_TOKEN y FOOTBALL_DATA_TOKEN. API_SPORTS_KEY es opcional.
- El token debe tener Contents: Read and write únicamente para EDGE-predictor.

## Ventana inicial
Cada ejecución consulta desde el 4 de diciembre de 2026 (fecha siguiente al histórico cerrado) hasta 10 días después de la fecha local. La ventana se recalcula para recoger resultados recientes y calendario futuro.

## Siguientes etapas
1. Ejecutar pruebas unitarias y sincronización manual.
2. Verificar cuota y cobertura de cada proveedor.
3. Resolver partidos coincidentes entre proveedores sin perder procedencia.
4. Conectar datos validados a los modelos y guardar snapshots prepartido.
