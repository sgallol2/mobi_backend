# journeys

Resuelve origen y destino, planifica la ruta y guarda las alternativas. El resto del modulo (inicio y viaje
activo, progreso y eventos; ver docs/esquemas-datos.md, seccion 4) esta por crear.

| Metodo y ruta | Respuesta |
|---|---|
| `GET /journeys/places/search?q=&lat=&lon=` | `{ places: Place[] }`, maximo 5, dentro del Valle de Aburra. `q` de 3 a 100 caracteres; `lat`/`lon` opcionales (priorizan lo cercano) |
| `GET /journeys/places/reverse?lat=&lon=` | `{ place: Place \| null }`, direccion (via, barrio, comuna, municipio) a 200 m o menos; sin via cercana, el nombre del sitio |

`Place` es `{ label, context, lat, lon }`. Requieren sesion. Sin Photon responden `503`.
Para la ruta se usan las coordenadas elegidas; el nombre es solo una etiqueta.

## Planificacion (`POST /journeys/plan`)

Cuerpo: `{ origin: { lat, lon }, destination: { lat, lon }, departureTime? }` (ISO 8601 con zona; sin
ella, ahora). Respuesta: `{ stepFree, journeyId, itineraries }`, hasta lo que devuelva OTP (se le piden 5). Cada tramo
trae `geometry` (polyline, precision 5), que es con lo que se dibuja el viaje, y `warnings`. Las horas son
las programadas. `route.routeId` va sin el prefijo de feed, como en network.

Cada itinerario trae su `itineraryId`. Se guarda un viaje `PLANNED` en el esquema `journeys`: origen, destino,
restricciones con que se planifico, versiones vigentes de la red y cada alternativa con su detalle completo en
`itinerary.detail`. Sin alternativas no se guarda nada y `journeyId` es `null`. Las versiones son las de la base
de network, que no garantizan ser las del grafo de OTP.

**Expiracion:** un viaje `PLANNED` vence 24 horas despues de lo mas tardio entre la busqueda y la salida pedida.
Pasa a `EXPIRED` y se borran origen, destino, `itinerary.detail` y la copia de restricciones; quedan las cifras de
cada alternativa. Lo hace `JourneyExpiryScheduler` al arrancar y cada hora, solo con `APP_ROLE` `all` o `worker`.

- Del perfil solo se usa `stepFreeRequired`. `maxSlopePct` se ignora por ahora: OTP no lo recibe por solicitud.
- Sin escalones: se pide silla a OTP (ventana de 10 min), se descartan los itinerarios con viaje o parada
  de subida o bajada no accesible y se advierte `ACCESSIBILITY_UNKNOWN` y `STEEP_SLOPE_ESTIMATED` (mas de
  8,3 % en 30 m a pie). El relieve es aproximado. Las paradas intermedias no se revisan.
- `422` `OUT_OF_SERVICE_AREA`: fuera del mapa. `503`: OTP sin configurar, caido, lento (12 s) u ocupado
  (`OTP_MAX_CONCURRENT`, 4 por proceso).

OTP en local: `OTP_BASE_URL=http://localhost:8090` y `docker compose --profile routing up -d --wait otp`
(el grafo, ver [infra/otp/README.md](../../../infra/otp/README.md)).

Pendiente: iniciar el viaje (`POST /journeys/{id}/start`), taxi, cache, una
consulta en curso por usuario y aviso de horarios supuestos. Antes de iniciar hay que pedir a OTP `trip_id`,
los ids de paradas, las paradas intermedias y las instrucciones, que hoy no se traen.

## Photon en local

    docker compose --profile geocoding up -d --build photon

La primera vez descarga el volcado de Colombia (unos 94 MB) y lo importa. Con el backend en el host,
`PHOTON_URL=http://localhost:2322` en `.env`. Los datos son de OpenStreetMap: la app debe atribuirlos.

Pendiente: fijar la version del volcado (hoy toma el ultimo semanal) y desplegar Photon en AWS.
