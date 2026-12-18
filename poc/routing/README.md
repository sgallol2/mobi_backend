# Prueba de concepto: motor de rutas, mapa y trafico

Pruebas T1 a T14 del documento *Resumen alternativas de mapa, rutas y trafico (A, B y C)*,
seccion 6. Esta carpeta es **desechable**: solo guarda lo propio de las pruebas del motor de rutas
y de Google. Lo que sobrevive a la prueba vive desde el inicio en su lugar definitivo:

| Pieza reutilizable | Donde vive |
|---|---|
| Versiones fijadas de OTP, OSM, DEM y GTFS | [`infra/otp/versions.json`](../../infra/otp/versions.json) |
| Configuracion de OTP (`build-config`, `router-config`, `otp-config`) | [`infra/otp/config/`](../../infra/otp/config/) |
| Despliegue de OTP en EC2. **Hoy construye el grafo solo con OSM, sin GTFS ni DEM**: hay que alinearlo con el perfil `local` antes de T5 o de que journeys dependa de el | [`infra/otp/`](../../infra/otp/) |
| Descarga, recorte y verificacion de OSM, DEM y GTFS; registro de GTFS descargados a mano | [`ingestion/tools/routing_data/`](../../ingestion/tools/routing_data/) |
| OTP en local (Docker) con las entradas fijadas; perfiles de grafo | `ingestion/tools/routing_data/otp_local.py`, [`infra/otp/perfiles/`](../../infra/otp/perfiles/) |
| GTFS de las alimentadoras (041, 022, 023, 024, 042) desde sus KML | [`ingestion/tools/gtfs_alimentadoras/`](../../ingestion/tools/gtfs_alimentadoras/) |
| GTFS del Metro con calendario extendido y festivos | [`ingestion/tools/gtfs_metro/`](../../ingestion/tools/gtfs_metro/) |
| Cliente del motor (si T1 y T2 pasan) | `src/modules/journeys/` (puerto `RoutingEnginePort`, adaptador `infrastructure/adapters/otp/`) |
| Cliente de Google Routes (si T11 y T14 lo aprueban) | `src/modules/journeys/infrastructure/adapters/google-routes/` |

Las consultas `.graphql` que funcionen se mueven al adaptador de OTP al integrar.

## Estructura

| Carpeta | Contenido |
|---|---|
| `fixtures/` | Diseno de cada prueba con sus casos y resultados esperados, escritos antes de correr OTP. T1: variantes de `router-config` sobre el grafo real. T2: GTFS sintetico con paradas y viajes accesibles, no accesibles y desconocidos (`1`, `2`, `0`) sobre la ruta 041 |
| `viajes/` | Viajes reales de la zona piloto para T14 (`origen, destino, hora, fuente`) |
| `queries/` | Consultas GraphQL de OTP (`t1-plan.graphql`, `t2-plan.graphql`; despues T7, T14) |
| `scripts/` | Generacion de fixtures (`generar_gtfs_t2.py`) y evaluacion de las pruebas (`evaluar_t1.py`, `evaluar_t2.py`); despues T14 contra OTP y contra Google |
| `resultados/` | Resumen por prueba (versionado). Lo crudo va en `resultados/crudo/` (no versionado) |

**Google:** no se guardan respuestas de Routes API (politica de cache). Solo la solicitud y la
evaluacion propia (cubre o no, agencias vistas, duracion aproximada).

## Registro de pruebas

Las 14 pruebas de la seccion 6. Las que no son del motor de rutas ni de Google se registran aqui
solo con su estado y se ejecutan donde se indica.

| ID | Que valida | Estado | Versiones (`versions.json`) | Resultado | Decision |
|---|---|---|---|---|---|
| T1 | Perfiles de accesibilidad por solicitud o fijos en el servidor | Ejecutada 2026-12-18 ([resultado](resultados/t1.md), [hallazgos](fixtures/t1/README.md#resultado-2026-12-18-otp-281)) | OTP 2.8.1, OSM 2026-12-01, DEM Copernicus, GTFS `metro-2025-ext-2026.12.0` y `alimentadoras-kml-2026.12.0` | Por solicitud: silla si/no, velocidad de caminata, transbordos maximos y tiempo de transbordo, con perfiles distintos en paralelo en un servidor. Solo en `router-config` (reinicio de 11-15 s): que tan estricto es el filtro de accesibilidad y la pendiente maxima. 6/7 (A1 falla por un umbral mal calibrado, no por OTP). Con los datos actuales y el filtro por defecto, en silla no hay transporte publico | Por decidir: la pendiente es por usuario en el modelo y por servidor en OTP (post-proceso, una instancia por rango o MOTIS); completar `wheelchair_accessible` del Metro o usar costos |
| T2 | Filtro de accesibilidad en tramos de transporte publico | Ejecutada 2026-12-18 ([resultado](resultados/t2.md), [hallazgos](fixtures/gtfs-t2/README.md#resultado-2026-12-18-otp-281)) | OTP 2.8.1, OSM 2026-12-01, sin DEM, GTFS `t2-sintetico-2026.12.0` | OTP filtra paradas y viajes: 17/17 por coordenada en estricto y costos. Con una parada no accesible como `stopLocation`, estricto no devuelve nada; costos admite viajes no accesibles si no hay otro | Por decidir: cumple el criterio (no hace falta descartar OTP). Propuesta: consultar por coordenadas y marcar en el post-proceso los tramos no accesibles |
| T3 | Arranque de OTP con el grafo guardado en S3 | Pendiente (en AWS, `infra/otp`) | | | |
| T4 | MOTIS: frecuencias y flujo config-import-server | Pendiente | | | |
| T5 | Memoria, arranque y costo de OTP en ECS sobre EC2 | Pendiente (en AWS, `infra/otp`). Referencia local: el grafo `local` (OSM, DEM, Metro y alimentadoras) se construye en ~4 min con 4 GB de heap y pesa 64 MB | | | |
| T6 | TripUpdates asociados por `trip_id` y `stop_id` al GTFS | Pendiente (Monitoreo e ingesta, no en esta carpeta) | | | |
| T7 | Calidad de pendientes con el DEM | Pendiente. Al construir `local`, OTP reporto 15.800 `ElevationFlattened` y 1.768 `ElevationProfileFailure` | | | |
| T8 | Ascensores y pathways del Metro y su estado en tiempo real | Pendiente (datos del Metro; su GTFS no trae `pathways.txt` ni `levels.txt`) | | | |
| T9 | Cobertura de etiquetas de accesibilidad visual en OSM | Pendiente | | | |
| T10 | Aceras y cruces en OSM; mapa con lectores de pantalla | Pendiente (capa de mapa y muestra de campo, no en esta carpeta) | | | |
| T11 | Google: SKU, cobertura en Medellin, terminos y confirmaciones | Pendiente | | | |
| T12 | Origen de las alertas de accesibilidad | Pendiente (reunion con operadores, no en esta carpeta) | | | |
| T13 | Estabilidad de la API y actividad de OTP y MOTIS | Pendiente (revision de repositorios publicos) | | | |
| T14 | Cobertura real de OTP y de Google con viajes de la zona piloto | Pendiente | | | |
