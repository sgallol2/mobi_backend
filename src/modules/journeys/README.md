# journeys

Resuelve origen y destino y planifica la ruta, sin guardar nada. El resto del modulo (viaje activo,
tablas y eventos; ver docs/esquemas-datos.md, seccion 4) esta por crear.

| Metodo y ruta | Respuesta |
|---|---|
| `GET /journeys/places/search?q=&lat=&lon=` | `{ places: Place[] }`, maximo 5, dentro del Valle de Aburra. `q` de 3 a 100 caracteres; `lat`/`lon` opcionales (priorizan lo cercano) |
| `GET /journeys/places/reverse?lat=&lon=` | `{ place: Place \| null }`, direccion (via, barrio, comuna, municipio) a 200 m o menos; sin via cercana, el nombre del sitio |

`Place` es `{ label, context, lat, lon }`. Requieren sesion. Sin Photon responden `503`.
Para la ruta se usan las coordenadas elegidas; el nombre es solo una etiqueta.

## Planificacion (`POST /journeys/plan`)

Cuerpo: `{ origin: { lat, lon }, destination: { lat, lon }, departureTime? }` (ISO 8601 con zona; sin
ella, ahora). Respuesta: `{ stepFree, itineraries }`, hasta lo que devuelva OTP (se le piden 5). Cada tramo
trae `geometry` (polyline, precision 5), que es con lo que se dibuja el viaje, y `warnings`. Las horas son
las programadas. `route.routeId` va sin el prefijo de feed, como en network. No se guarda nada.

- Del perfil solo se usa `stepFreeRequired`. `maxSlopePct` se ignora por ahora: OTP no lo recibe por solicitud.
- Sin escalones: se pide silla a OTP (ventana de 10 min), se descartan los itinerarios con viaje o parada
  de subida o bajada no accesible y se advierte `ACCESSIBILITY_UNKNOWN` y `STEEP_SLOPE_ESTIMATED` (mas de
  8,3 % en 30 m a pie). El relieve es aproximado. Las paradas intermedias no se revisan.
- `422` `OUT_OF_SERVICE_AREA`: fuera del mapa. `503`: OTP sin configurar, caido, lento (12 s) u ocupado
  (`OTP_MAX_CONCURRENT`, 4 por proceso).

OTP en local: `OTP_BASE_URL=http://localhost:8090` y `docker compose --profile routing up -d --wait otp`
(el grafo, ver [infra/otp/README.md](../../../infra/otp/README.md)).

Pendiente: taxi, cache, una consulta en curso por usuario y aviso de horarios supuestos.

## Photon en local

    docker compose --profile geocoding up -d --build photon

La primera vez descarga el volcado de Colombia (unos 94 MB) y lo importa. Con el backend en el host,
`PHOTON_URL=http://localhost:2322` en `.env`. Los datos son de OpenStreetMap: la app debe atribuirlos.

Pendiente: fijar la version del volcado (hoy toma el ultimo semanal) y desplegar Photon en AWS.
