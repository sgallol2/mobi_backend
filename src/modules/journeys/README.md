# journeys

Por ahora solo resuelve origen y destino. El resto del modulo (planificacion, viaje activo, tablas y
eventos; ver docs/esquemas-datos.md, seccion 4) esta por crear.

| Metodo y ruta | Respuesta |
|---|---|
| `GET /journeys/places/search?q=&lat=&lon=` | `{ places: Place[] }`, maximo 5, dentro del Valle de Aburra. `q` de 3 a 100 caracteres; `lat`/`lon` opcionales (priorizan lo cercano) |
| `GET /journeys/places/reverse?lat=&lon=` | `{ place: Place \| null }`, direccion (via, barrio, comuna, municipio) a 200 m o menos; sin via cercana, el nombre del sitio |

`Place` es `{ label, context, lat, lon }`. Requieren sesion. Sin Photon responden `503`.
Para la ruta se usan las coordenadas elegidas; el nombre es solo una etiqueta.

## Photon en local

    docker compose --profile geocoding up -d --build photon

La primera vez descarga el volcado de Colombia (unos 94 MB) y lo importa. Con el backend en el host,
`PHOTON_URL=http://localhost:2322` en `.env`. Los datos son de OpenStreetMap: la app debe atribuirlos.

Pendiente: fijar la version del volcado (hoy toma el ultimo semanal) y desplegar Photon en AWS.
