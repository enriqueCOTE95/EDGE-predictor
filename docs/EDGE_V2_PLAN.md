# EDGE V2 — Plan de arquitectura y desarrollo

## Objetivo

Convertir EDGE en una plataforma de consulta y análisis de partidos de fútbol y baloncesto, con centro de partidos, pronósticos completos, explicaciones, seguimiento de resultados y actualización automática.

Decisiones de producto confirmadas:
- Partidos: todas las competiciones disponibles en las fuentes conectadas.
- Pronósticos: análisis completo.
- Actualización: automática, diaria y sin depender de que Streamlit esté abierto.
- La experiencia principal será un centro de partidos con vistas Hoy, En vivo, Próximos, Resultados y calendario.
- Cada partido tendrá una pantalla de detalle con probabilidades, métricas, factores y nivel de confianza.
- Los pronósticos prepartido se conservarán como snapshots inmutables para poder medir el rendimiento real del modelo.

## Reglas de protección de datos

1. No modificar ni borrar `data/football_history.csv` ni `data/football_progress.json` durante las primeras etapas.
2. No ejecutar recopilaciones históricas desde la nueva interfaz mientras se construye EDGE V2.
3. Todo desarrollo se realiza en `edge-v2-development`; no hacer commits directos a `main`.
4. Antes de cambiar almacenamiento, separar explícitamente la rama de desarrollo de la rama de producción. Nunca asumir que cambiar de rama en GitHub cambia automáticamente la rama usada por la aplicación.
5. Las nuevas actualizaciones de calendario/resultados deben vivir en un flujo distinto del recopilador histórico.
6. No inventar cuotas, alineaciones, lesiones ni datos que la fuente no proporcione. Mostrar "No disponible" cuando corresponda.
7. Los pronósticos deben usar únicamente información disponible antes del inicio del partido. Los datos posteriores no pueden filtrarse al cálculo prepartido.

## Arquitectura objetivo

- `app.py`: punto de entrada Streamlit, navegación y composición de pantallas.
- `pages/` o módulos de vistas: centro de partidos, detalle del partido, rendimiento del modelo y configuración.
- `api_client.py`: clientes de proveedores deportivos y normalización de errores.
- `football_data_client.py`: integración existente con Football-Data.org.
- `football_collector.py`: recopilador histórico existente; se conserva aislado.
- `football_scheduler.py`: actualización incremental de calendario y resultados.
- `football_validator.py`: validación de datos, duplicados, estados y marcadores.
- `football_model.py`: cálculo de probabilidades usando datos históricos disponibles.
- `match_analysis.py`: forma reciente, local/visitante, descanso, H2H y factores explicativos.
- `prediction_storage.py`: creación y consulta de snapshots inmutables de pronósticos.
- `github_storage.py`: persistencia con rama/configuración explícita y controles de seguridad.
- `.github/workflows/`: automatizaciones programadas y verificables.

## Modelo de datos propuesto

### Partido normalizado
Identificador del proveedor, deporte, competición, temporada, fecha UTC, zona horaria de presentación, IDs y nombres de equipos, estado, marcador y marca de última actualización.

### Snapshot de pronóstico
ID del partido, fecha/hora de cálculo, versión del modelo, versión de datos, probabilidades 1X2, goles/puntos esperados, mercados calculados, factores disponibles, confianza, estado prepartido y cuotas solo si existe una fuente real.

Un snapshot prepartido nunca se sobrescribe. Una nueva ejecución genera otro snapshot relacionado con el mismo partido.

### Resultado y evaluación
El resultado final se almacena separado del snapshot. La evaluación compara el pronóstico original con el resultado confirmado y permite métricas por mercado, competición, rango de probabilidad y versión del modelo.

## Etapas de desarrollo

### Etapa 0 — Protección y auditoría
- Rama de desarrollo creada desde `main`.
- Verificar permisos, archivos y dependencias.
- Identificar cualquier ruta de escritura que apunte directamente a producción.
- Mantener intactos los datos históricos.

### Etapa 1 — Separación segura de entornos y almacenamiento
- Hacer que la rama/entorno de almacenamiento sea configurable.
- Evitar que la app de desarrollo escriba en `main`.
- Añadir pruebas para confirmar que lectura y escritura apuntan al destino configurado.
- No cambiar los archivos históricos.

### Etapa 2 — Capa de datos y actualización diaria
- Normalizar calendario y resultados.
- Actualizar partidos futuros y resultados recientes de forma incremental.
- Validar antes de guardar.
- Crear workflow diario con secretos de GitHub Actions y registros de ejecución.
- No alterar el progreso del recopilador histórico.

### Etapa 3 — Centro de partidos
- Vistas Hoy, En vivo, Próximos, Resultados y calendario.
- Filtros por deporte, fecha, país/área, competición y equipo.
- Estados claros y horarios mostrados en hora de Ciudad de México.

### Etapa 4 — Análisis y pronóstico
- Conectar el modelo a la base histórica, sin usar información futura.
- Calcular forma reciente, rendimiento local/visitante, goles, descanso y H2H cuando haya datos suficientes.
- Mostrar 1X2, goles esperados, over/under 2.5 y BTTS para fútbol.
- Mostrar mercados de baloncesto únicamente cuando el modelo y los datos estén validados.
- Explicar factores y limitaciones; no presentar confianza como garantía.

### Etapa 5 — Historial y evaluación
- Guardar snapshots prepartido inmutables.
- Asociar resultados confirmados.
- Medir calibración, Brier score, log loss y rendimiento por mercado/competición.
- Mostrar historial de versiones y cambios del modelo.

### Etapa 6 — Interfaz final y despliegue
- Diseño responsive y navegación por partido.
- Pruebas de extremo a extremo.
- Revisión de secretos, límites de API, cuotas y errores.
- Integración a producción solo mediante revisión y pull request.

## Criterios para considerar lista cada etapa

- Los cambios se realizan solo en la rama de desarrollo.
- Se valida el comportamiento con pruebas o verificaciones reproducibles.
- No se pierden ni duplican registros históricos.
- Los errores de proveedor no se interpretan como cero partidos ni como una actualización exitosa.
- Se documenta qué fuente respalda cada dato visible.
- No se activa una automatización hasta comprobar límites, secretos y destino de escritura.
