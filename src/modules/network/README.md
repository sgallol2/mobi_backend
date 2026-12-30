# Gestion de la Red (`network`)

La red de transporte vigente (rutas, trazados, paraderos y viajes del GTFS estatico): su carga en la base y su consulta.

| Capa | Archivos |
|---|---|
| `domain/` | `entities/` (`feed-version`, `network-feed`: lo que se guarda; `network-catalog`: tipos del mapa; `route-line`: lo que usa monitoring), `services/` (validar, agrupar en patrones, comparar versiones) |
| `application/` | `ports/`, `use-cases/` (consulta: `list-routes`, `get-route-map`, `list-route-maps`, `get-route-lines`, `list-active-feeds`; carga: `*-feed-version`) |
| `infrastructure/adapters/` | `postgres/` (consulta y carga), `gtfs-zip/` (lee `gtfs.zip`), `gtfs-directory/` (parser CSV RFC 4180 y lector de GTFS descomprimidos, solo para pruebas) |
| `presentation/` | `network.controller.ts`, `route-geojson.ts` (GeoJSON RFC 7946), `cli/` (comando `network:gtfs`) |

**Puertos**

| Puerto | Para que | Adaptador |
|---|---|---|
| `NetworkRepository` | Consultar la red vigente (mapa y monitoring) | `PostgresNetworkRepository` |
| `FeedVersionRepository` | Registrar, preparar y activar versiones | `PostgresFeedVersionRepository` |
| `GtfsArchiveSource` | Abrir un `gtfs.zip` | `GtfsZipSource` |

**API publica**: `NetworkModule` exporta `GetRouteLinesUseCase` (trazados y viajes de las rutas pedidas) y
`ListActiveFeedsUseCase` (version vigente de cada feed). Los usa `monitoring` a traves de su puerto `NetworkCatalogPort`.

**Endpoints** (publicos, comprimidos, `Cache-Control: public, max-age=300`):

| Ruta | Respuesta |
|---|---|
| `GET /network/routes` | `{ version, feeds: [{ feedId, version }], routes: [{ routeId, shortName, longName, type, color, textColor }] }`. `version` une las versiones vigentes con `+`. Sin GTFS cargado: `{ version: null, feeds: [], routes: [] }` |
| `GET /network/routes/:routeId/geojson` | `application/geo+json`: `FeatureCollection` con un `LineString` por trazado (`kind: "shape"`) y un `Point` por paradero (`kind: "stop"`, `sequence`, `wheelchairBoarding` = `UNKNOWN`/`ACCESSIBLE`/`NOT_ACCESSIBLE`). Miembros extra: `gtfsVersion` (la del feed de la ruta), `route` y `bbox` (para encuadrar el mapa). `404` si la ruta no existe |
| `GET /network/routes/geojson` | Todas las rutas juntas. Los trazados llevan `routeId` y `color`; cada paradero sale una vez, con `routeIds` en vez de `sequence`. Miembros extra: `routes` (con su `gtfsVersion`) y `bbox` |

Las coordenadas van en `[lon, lat]` (GeoJSON); el dominio usa `[lat, lon]`. Los paraderos van por sentido, primero los del
recorrido con mas paradas.

Con los cuatro feeds (29 de diciembre de 2026, en local), todas las rutas juntas pesan 1,8 MB (0,3 MB comprimidas) y tardan
unos 95 ms; una ruta, 8 ms.

## Cargar la red

El mapa y monitoring leen las tablas del esquema `network`: **sin cargar un GTFS, el mapa sale vacio y las posiciones
quedan `UNMATCHED`**. Con las migraciones aplicadas, en la carpeta
del backend:

```cmd
npm run network:gtfs -- registrar --feed alimentadoras --zip ingestion/data/gtfs/alimentadoras-2026.12.1/gtfs.zip
npm run network:gtfs -- validar --feed alimentadoras --version alimentadoras-2026.12.1
npm run network:gtfs -- preparar --feed alimentadoras --version alimentadoras-2026.12.1
npm run network:gtfs -- comparar --feed alimentadoras --version alimentadoras-2026.12.1
npm run network:gtfs -- activar --feed alimentadoras --version alimentadoras-2026.12.1 --aprobado-por <nombre>
```

Con Docker Compose, el servicio `network-init` carga las alimentadoras si la base no tiene ninguna version activa de ese
feed. Los demas se cargan dentro del contenedor, donde los GTFS estan en `gtfs/`: `docker compose exec backend node
dist/cli/network-gtfs registrar --feed metro --zip gtfs/<version>/gtfs.zip`, y asi cada paso.

Una version activada se ve sin reiniciar: el mapa, en la siguiente consulta; monitoring, en un minuto como maximo. Los GTFS del Metro, integradas y buses no se versionan (licencia): cada persona
necesita sus zips. Detalle de los pasos en
[motor-rutas-gtfs.md, seccion 1.1](../../../docs/motor-rutas-gtfs.md#11-carga-del-gtfs-en-el-backend).

## Memoria

El backend no carga la red al arrancar. `monitoring` guarda solo las rutas con telemetria (ver su README). Medido con los
cuatro feeds (29 de diciembre de 2026, en local, sin telemetria):

| | Antes (catalogo en memoria) | Ahora |
|---|---|---|
| Memoria estable del proceso | 210 MB | 87 MB |
| Pico al arrancar | 406 MB | 119 MB |

**Pendiente**: endpoints `GET /network/version`, `/network/stops` y `/network/gtfs.zip`.
