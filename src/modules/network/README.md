# Gestion de la Red (`network`)

Catalogo GTFS estatico vigente: rutas, viajes, trazados y paraderos, con su version (`feed_info.feed_version`).

| Capa | Archivos |
|---|---|
| `domain/` | `entities/network-catalog.entity.ts` (indices de rutas, viajes, trazados y paraderos de una version; `routeMap()` para mapas) |
| `application/` | `ports/gtfs-feed-source.port.ts` (`GTFS_FEED_SOURCE`), `use-cases/get-active-network-catalog.use-case.ts`, `list-routes`, `get-route-map` |
| `infrastructure/adapters/` | `gtfs-directory/` (lee el GTFS descomprimido de disco; parser CSV RFC 4180) |
| `presentation/` | `network.controller.ts`, `route-geojson.ts` (conversion a GeoJSON RFC 7946) |

**API publica**: `NetworkModule` exporta solo `GetActiveNetworkCatalogUseCase`. Hoy lo usa
`monitoring` a traves de su puerto `NetworkCatalogPort`.

**Endpoints** (publicos, `Cache-Control: public, max-age=300`):

| Ruta | Respuesta |
|---|---|
| `GET /network/routes` | `{ version, routes: [{ routeId, shortName, longName, type, color, textColor }] }`. Sin GTFS: `{ version: null, routes: [] }` |
| `GET /network/routes/:routeId/geojson` | `application/geo+json`: `FeatureCollection` con un `LineString` por trazado (`kind: "shape"`) y un `Point` por paradero (`kind: "stop"`, `sequence`, `wheelchairBoarding` = `UNKNOWN`/`ACCESSIBLE`/`NOT_ACCESSIBLE`). Miembros extra: `gtfsVersion`, `route` y `bbox` (para encuadrar el mapa). `404` si la ruta no existe o no hay GTFS |

Las coordenadas van en `[lon, lat]` (GeoJSON); el dominio usa `[lat, lon]`.

**Configuracion**: `NETWORK_GTFS_DIR` (se acepta `MONITORING_GTFS_DIR` por compatibilidad). Sin ella
no hay catalogo y Monitoreo deja las posiciones `UNMATCHED`.

**Origen del GTFS**: hoy archivos, no la base. `GtfsDirectorySource` lee los `.txt` de
`NETWORK_GTFS_DIR` al arrancar y el catalogo vive en memoria; cambiar de version exige reiniciar.
El diseno objetivo es la base (esquema `network`) como fuente de verdad, cargada por casos de uso
(registrar, validar, cargar, comparar, activar), y un adaptador `GtfsPostgresSource` del mismo
puerto que mantiene el catalogo en memoria y lo recarga al activar una version. Ver
[motor-rutas-gtfs.md, seccion 1.1](../../../docs/motor-rutas-gtfs.md#11-carga-del-gtfs-en-el-backend).

**Pendiente**: la carga en la base y el adaptador de arriba, y endpoints (`GET /network/version`,
`/network/stops`, `/network/gtfs.zip`).
