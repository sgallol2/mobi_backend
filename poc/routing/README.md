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
| `scripts/` | Generacion de fixtures (`generar_gtfs_t2.py`), evaluacion de las pruebas (`evaluar_t1.py`, `evaluar_t2.py`, `evaluar_viajes.py`, `probar_clave_google.py`) y analisis de datos del mapa (`analizar_datos_mapa.py`, con su imagen en `datos_mapa/`); despues T14 contra OTP y contra Google |
| `resultados/` | Resumen por prueba (versionado). Lo crudo va en `resultados/crudo/` (no versionado) |

**Google:** no se guardan respuestas de Routes API (politica de cache). Solo la solicitud y la
evaluacion propia (cubre o no, agencias vistas, duracion aproximada).

## Registro de pruebas

Las 14 pruebas de la seccion 6, agrupadas para ejecutarlas juntas cuando comparten datos o
despliegue. Solo se ejecuta una prueba si su resultado cambia una decision.

### Ejecutadas

| ID | Que valida | Estado | Versiones (`versions.json`) | Resultado | Decision |
|---|---|---|---|---|---|
| T1 | Perfiles de accesibilidad por solicitud o fijos en el servidor | Ejecutada 2026-12-18 ([resultado](resultados/t1.md), [hallazgos](fixtures/t1/README.md#resultado-2026-12-18-otp-281)) | OTP 2.8.1, OSM 2026-12-01, DEM Copernicus, GTFS `metro-2025-ext-2026.12.0` y `alimentadoras-kml-2026.12.0` | Por solicitud: silla si/no, velocidad de caminata, transbordos maximos y tiempo de transbordo, con perfiles distintos en paralelo en un servidor. Solo en `router-config` (reinicio de 11-15 s): que tan estricto es el filtro de accesibilidad y la pendiente maxima. 6/7 (A1 falla por un umbral mal calibrado, no por OTP). Con los datos actuales y el filtro por defecto, en silla no hay transporte publico | Por decidir: la pendiente es por usuario en el modelo y por servidor en OTP (post-proceso, una instancia por rango o MOTIS); completar `wheelchair_accessible` del Metro o usar costos |
| T2 | Filtro de accesibilidad en tramos de transporte publico | Ejecutada 2026-12-18 ([resultado](resultados/t2.md), [hallazgos](fixtures/gtfs-t2/README.md#resultado-2026-12-18-otp-281)) | OTP 2.8.1, OSM 2026-12-01, sin DEM, GTFS `t2-sintetico-2026.12.0` | OTP filtra paradas y viajes: 17/17 por coordenada en estricto y costos. Con una parada no accesible como `stopLocation`, estricto no devuelve nada; costos admite viajes no accesibles si no hay otro | Por decidir: cumple el criterio (no hace falta descartar OTP). Propuesta: consultar por coordenadas y marcar en el post-proceso los tramos no accesibles |

### Pendientes, por grupo

En el orden sugerido:

| Grupo | Pruebas | Que valida | Como se ejecuta | Estado |
|---|---|---|---|---|
| 1. Calidad de datos del mapa | T7, T9, T10 (datos) | Pendientes con el DEM; cobertura de etiquetas de accesibilidad visual; aceras y cruces en OSM | `scripts/analizar_datos_mapa.py` sobre el OSM y el DEM fijados, en una franja de 400 m alrededor de las alimentadoras | Ejecutado 2026-12-18 ([resultado](resultados/datos-mapa.md), [hallazgos](fixtures/datos-mapa/README.md#resultado-2026-12-18)). T7 pobre segun el criterio pero con referencia debil (`incline` de OSM). Comparado con FABDEM: igual frente a OSM (se queda Copernicus), pero los dos DEM discrepan en 13 % de las calles respecto a 8,3 %: falta la muestra de campo en esos tramos. T9 baja (tactil 11 %, sonoro 13 %, bordillo 2 %): relevamiento propio. T10 aceras baja (29 %), cruces 59 % |
| 2. Viajes reales | T14, T11 (cobertura) | Cobertura real de OTP y de Google en la zona piloto; p95 del tiempo de planificacion (meta del §3 de [motor-rutas-gtfs.md](../../docs/motor-rutas-gtfs.md): menos de 3 s); `via` y exclusion de paradas por solicitud | Un conjunto de viajes en `viajes/`, consultado en OTP local y en Google | Ejecutado 2026-12-21, falta la revision humana ([resultado](resultados/viajes.md), [viajes y criterio](viajes/README.md)). Cobertura: OTP 15/26, OTP con silla 0/26, Google 26/26; consenso 6/26. OTP p95 0,50 s (solo el motor). A OTP le faltan los buses urbanos e integrados que Google si tiene. Con silla y router-config `costos` OTP cubre 12/26, pero su p95 sube a 4,7 s ([resultado](resultados/viajes-costos.md)). Con las rutas integradas del GTFS 2024 OTP pasa a 16/26 ([resultado](resultados/viajes-integrados.md)); con los buses colectivos del GTFS comunitario, a 21/26 y consenso 13/26 ([resultado](resultados/viajes-colectivos.md)). En silla con costos y colectivos: 17/26, con 6 consultas de mas de 60 s ([resultado](resultados/viajes-colectivos-costos.md)); con ventana de busqueda de 10 min, 17/26 y p95 de 3,4 s ([hallazgo 9](viajes/README.md)) |
| 3. OTP en AWS | T3, T5 | Arranque con el grafo guardado en S3; memoria, arranque y costo en ECS sobre EC2 | Un solo despliegue de `infra/otp`, despues de decidir el `router-config` y de alinear la EC2 con el perfil `local` (GTFS y DEM) | Pendiente. Referencia local: el grafo `local` se construye en ~4 min con 4 GB de heap, pesa 64 MB y carga en 11-15 s |
| 4. Revision de documentos | T13, T11 (SKU, terminos y confirmaciones), T4 | Estabilidad de la API y actividad de OTP y MOTIS; precios y terminos de Google; frecuencias y flujo config-import-server de MOTIS | Lectura de repositorios, precios y terminos, sin codigo. T4 solo se monta si se elige MOTIS (hoy la unica razon es la pendiente por usuario de T1) | Pendiente |

### Fuera de la PoC del motor

Se registran aqui solo para seguirlas; las resuelve otro modulo o persona.

| ID | Que valida | Quien lo resuelve | Estado |
|---|---|---|---|
| T6 | TripUpdates asociados por `trip_id` y `stop_id` al GTFS | Monitoreo e ingesta | Pendiente |
| T8 | Ascensores y pathways del Metro y su estado en tiempo real | Solicitud de datos al Metro (su GTFS no trae `pathways.txt` ni `levels.txt`) | Pendiente |
| T10 (lectores de pantalla) | Mapa usable con lectores de pantalla | App movil, cuando exista la capa de mapa | Pendiente |
| T12 | Origen de las alertas de accesibilidad | Reunion con operadores | Pendiente |
