# Gestion de la Red (`network`)

Catalogo GTFS estatico vigente: rutas, viajes y trazados, con su version (`feed_info.feed_version`).

| Capa | Archivos |
|---|---|
| `domain/` | `entities/network-catalog.entity.ts` (indices de rutas, viajes y trazados de una version) |
| `application/` | `ports/gtfs-feed-source.port.ts` (`GTFS_FEED_SOURCE`), `use-cases/get-active-network-catalog.use-case.ts` |
| `infrastructure/adapters/` | `gtfs-directory/` (lee el GTFS descomprimido de disco; parser CSV RFC 4180) |

**API publica**: `NetworkModule` exporta solo `GetActiveNetworkCatalogUseCase`. Hoy lo usa
`monitoring` a traves de su puerto `NetworkCatalogPort`.

**Configuracion**: `NETWORK_GTFS_DIR` (se acepta `MONITORING_GTFS_DIR` por compatibilidad). Sin ella
no hay catalogo y Monitoreo deja las posiciones `UNMATCHED`.

**Pendiente**: cargar el GTFS desde S3 (`raw/gtfs/` del bucket de ingesta) o la base, cambio de
version en caliente y endpoints (`GET /network/version`, `/network/routes`, `/network/stops`,
`/network/gtfs.zip`).
