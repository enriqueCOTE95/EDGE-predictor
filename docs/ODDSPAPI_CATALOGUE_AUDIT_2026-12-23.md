# EDGE V2 — Auditoría inicial del catálogo OddsPapi
**Fecha:** 2026-12-23  
**Rama:** `edge-v2-development`  
**Workflow:** [Auditoría de catálogo](https://github.com/enriqueCOTE95/EDGE-predictor/actions/runs/51385915304)

## Alcance y consumo
La auditoría terminó correctamente. Ejecutó exactamente cuatro llamadas facturables:
- `GET /v4/sports`
- `GET /v4/markets`
- `GET /v4/tournaments?sportId=10` (fútbol)
- `GET /v4/tournaments?sportId=11` (baloncesto)

No llamó a `/odds`, `/fixtures`, `/odds-by-tournaments` ni a ningún endpoint de cuotas. No consultó ni almacenó la clave API. El diagnóstico de cuenta previo indicó 250 solicitudes de límite y 0 consumidas; tras estas cuatro llamadas exitosas, el saldo esperado es 246. Confirmar mediante `/account` antes de cualquier consulta facturable adicional.

## Deportes
El catálogo general devolvió 75 deportes. La cuenta, en cambio, autorizó los IDs 10–68 (59 IDs); el catálogo general no debe confundirse con los permisos de la suscripción.
- Fútbol: sportId 10 (`soccer`).
- Baloncesto: sportId 11 (`basketball`).

## Mercados
El catálogo devolvió 4,814 definiciones de mercado para fútbol y 8,892 para baloncesto. Estos totales incluyen muchas líneas/handicaps, periodos y mercados de jugadores; no significan que todos estén disponibles en cada evento o casa.

### Fútbol — mercados relevantes para EDGE
| Mercado | marketId | Tipo / periodo | Selecciones |
|---|---:|---|---|
| 1X2 tiempo completo | 101 | `1x2 / fulltime` | 1, X, 2 |
| Ambos equipos marcan | 104 | `bothteamsscore / fulltime` | Sí, No |
| Total goles 0.5 | 106 | `totals / fulltime` | Más, Menos |
| Total goles 1.5 | 108 | `totals / fulltime` | Más, Menos |
| Total goles 2.5 | 1010 | `totals / fulltime` | Más, Menos |
| Total goles 3.5 | 1012 | `totals / fulltime` | Más, Menos |
| DNB / empate no válido | 10214 | `drawnobet / fulltime` | 1, 2 |
| Primer gol | 10216 | `firstgoal / fulltime` | 1, Sin gol, 2 |
| Goles local 0.5/1.5/2.5 | 10224/10226/10228 | `teamtotals-team1 / fulltime` | Más, Menos |
| Goles visitante 0.5/1.5/2.5 | 10240/10242/10244 | `teamtotals-team2 / fulltime` | Más, Menos |
| Doble oportunidad | 101902 | `doublechance / fulltime` | 1X, 12, 2X |

### Baloncesto — mercados relevantes para EDGE
- Ganador incl. prórroga: marketId 111 (`moneyline / result`).
- Resultado tiempo regular: 113 (`1x2 / fulltime`).
- Totales incl. prórroga: marketId 116 y múltiples líneas posteriores (`totals / result`).
- Hándicap incl. prórroga: marketId 11458 y líneas relacionadas (`spreads / result`).
- Totales por equipo: tipos `teamtotals-team1` y `teamtotals-team2`.

Los IDs de mercado son estables según la documentación del proveedor, pero se deben volver a validar contra el JSON real de cada evento y no inferir disponibilidad por el catálogo.

## Competiciones de México encontradas

### Fútbol
| Competición | tournamentId | futureFixtures |
|---|---:|---:|
| Liga MX, Apertura | 27464 | 153 |
| Liga de Expansión MX, Apertura | 27382 | 120 |
| Liga Premier Serie A | 40533 | 140 |
| Liga Premier Serie B | 40535 | 45 |
| Liga Primera Premier | 53070 | 117 |
| Liga MX Femenil, Apertura | 28953 | 1 |

El catálogo marcó 0 eventos en `upcomingFixtures` para estas ligas en la captura; las cantidades de `futureFixtures` son eventos a más de 24 horas según la definición del proveedor. No equivalen a cuotas disponibles.

### Baloncesto
Se encontraron LNBP (1472), LNBPF Women (37003) y Copa Value (41180), pero todas devolvieron 0 en contadores de eventos futuros/próximos/en vivo en esta captura. Por tanto, la cobertura de baloncesto mexicano queda pendiente de verificación por fixtures.

## Casas de apuestas
La respuesta de cuenta previa incluyó 366 slugs. Entre los nombres de interés que aparecen están:
- `bet365`
- `betano.mx`
- `winpot.mx`
- `pinnacle`

No aparecen slugs exactos `caliente` ni `playdoit` en el listado extraído de la cuenta. Los slugs regionales son distintos (por ejemplo, `bet365.es`, `bet365.it`); no deben tratarse como disponibilidad mexicana.

El endpoint de cuenta reportó `has_live_odds=false` para las casas revisadas. Aunque reportó `has_player_props=true` en esos metadatos, la página pública del plan gratuito describe acceso prepartido y reserva live/player props para planes personalizados. No habilitar ni asumir props hasta comprobarlo con una respuesta real y la documentación/soporte del proveedor.

## Restricciones y decisiones
- Esta auditoría es catálogo, no una prueba de cuotas reales.
- No se modificó el modelo EDGE ni la rama `main`.
- No se guardó información de cuotas en el historial de predicciones.
- Los términos públicos prohíben revender, reempaquetar o redistribuir los datos como producto independiente. No publicar cuotas crudas en la app o repositorio.
- Antes de usar snapshots históricos en backtests o mostrar datos de OddsPapi en una aplicación desplegada públicamente, confirmar por escrito que el uso personal/privado y el entorno de despliegue están permitidos.
- Próximo paso: confirmar saldo vía `/account` (sin cuota), revisar documentación de `/fixtures` y `/odds`, y solo después realizar una consulta puntual de fixture/mercado, si la licencia lo permite. Una llamada a `/odds` consume una solicitud.

## Archivos de auditoría
El JSON íntegro de catálogo se conservó como artefacto de GitHub Actions por 14 días: `oddspapi-catalogue-audit`. No se incorporó al repositorio para evitar duplicar datos de proveedor.
