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

**Pendiente**: cargar el GTFS desde S3 (`raw/gtfs/` del bucket de ingesta) o la base, cambio de
version en caliente y endpoints (`GET /network/version`, `/network/stops`, `/network/gtfs.zip`).
