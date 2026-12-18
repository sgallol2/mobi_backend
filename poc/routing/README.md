# Prueba de concepto: motor de rutas, mapa y trafico

Pruebas T1 a T14 del documento *Resumen alternativas de mapa, rutas y trafico (A, B y C)*,
seccion 6. Esta carpeta es **desechable**: solo guarda lo propio de las pruebas. Lo que sobrevive
a la prueba vive desde el inicio en su lugar definitivo:

| Pieza reutilizable | Donde vive |
|---|---|
| Versiones fijadas de OTP, OSM, DEM y GTFS | [`infra/otp/versions.json`](../../infra/otp/versions.json) |
| Configuracion de OTP (`build-config`, `router-config`, `otp-config`) | [`infra/otp/config/`](../../infra/otp/config/) |
| Despliegue de OTP en EC2 | [`infra/otp/`](../../infra/otp/) |
| Descarga, recorte y verificacion de OSM y DEM | [`ingestion/tools/routing_data/`](../../ingestion/tools/routing_data/) |
| OTP en local (Docker) con las entradas fijadas; perfiles de grafo | `ingestion/tools/routing_data/otp_local.py`, [`infra/otp/perfiles/`](../../infra/otp/perfiles/) |
| Cliente del motor (si T1 y T2 pasan) | `src/modules/journeys/` (puerto `RoutingEnginePort`, adaptador `infrastructure/adapters/otp/`) |
| Cliente de Google Routes (si T11 y T14 lo aprueban) | `src/modules/journeys/infrastructure/adapters/google-routes/` |

Las consultas `.graphql` que funcionen se mueven al adaptador de OTP al integrar.

## Estructura

| Carpeta | Contenido |
|---|---|
| `fixtures/` | GTFS sinteticos con casos conocidos (T2: paradas `wheelchair_boarding=2`, viajes `wheelchair_accessible=2`) e itinerarios esperados |
| `viajes/` | Viajes reales de la zona piloto para T14 (`origen, destino, hora, fuente`) |
| `queries/` | Consultas GraphQL de OTP (T1, T2, T7, T14) |
| `scripts/` | Ejecucion de T14 contra OTP y contra Google |
| `resultados/` | Resumen por prueba (versionado). Lo crudo va en `resultados/crudo/` (no versionado) |

**Google:** no se guardan respuestas de Routes API (politica de cache). Solo la solicitud y la
evaluacion propia (cubre o no, agencias vistas, duracion aproximada).

## Registro de pruebas

| ID | Estado | Versiones (`versions.json`) | Resultado | Decision |
|---|---|---|---|---|
| T1 | Pendiente | | | |
| T2 | Fixture y grafo listos ([fixtures/gtfs-t2](fixtures/gtfs-t2/README.md)); falta el script que evalua los casos | OSM 2026-12-01, sin DEM, GTFS `t2-sintetico-2026.12.0` | | |
| T5 | Pendiente | | | |
| T7 | Pendiente | | | |
| T9 | Pendiente | | | |
| T11 | Pendiente | | | |
| T13 | Pendiente | | | |
| T14 | Pendiente | | | |
