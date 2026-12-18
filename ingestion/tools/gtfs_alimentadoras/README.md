# GTFS estatico de las rutas alimentadoras (prueba de concepto)

Herramienta de la ingesta que construye el GTFS estatico a partir de las fuentes oficiales. Es la
base del flujo de ingesta 6.3: los mensajes GTFS-RT que lleguen a Monitoreo se emparejan contra
este GTFS. Hoy cubre las rutas 041, 022, 023, 024 y 042 de Transportes Aranjuez Santa Cruz en un
solo feed.

## Principio

**El GTFS estatico solo usa fuentes oficiales**, que deben existir para cualquier ruta que se
integre (aqui, `ingestion/data/raw/red/RUTA_<ruta>.kml`). Lo que la fuente no trae (horarios,
calendario, rotulos) se toma de los `supuestos` de la configuracion y queda registrado como
`ASSUMED` en la proveniencia, para reemplazarlo cuando exista una fuente oficial.

**La telemetria no alimenta el GTFS.** No esta garantizada para todas las rutas. Se usa en tiempo
real (GTFS-RT): Monitoreo compara cada posicion con el trazado oficial y marca las desviaciones.
La reconstruccion de recorridos con telemetria (`diagnosticos/`) queda como herramienta de
diagnostico para reportar a Gestion de la Red diferencias persistentes con el dato oficial.

## Constructor (fuentes oficiales)

Con Docker (recomendado; tambien sirve si Windows bloquea las DLL de `pyproj` en el venv). Desde
la raiz del backend:

```cmd
docker build -t mobi-gtfs-tools ingestion\tools\gtfs_alimentadoras
docker run --rm -v "%cd%\ingestion:/ingestion" mobi-gtfs-tools python construir_gtfs.py config/feed.json
docker run --rm -v "%cd%\ingestion:/ingestion" mobi-gtfs-tools python validar_gtfs.py ../../data/gtfs/alimentadoras-kml-2026.12.0/gtfs.zip
```

Con un entorno local, desde esta carpeta:

```cmd
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python construir_gtfs.py config\feed.json
.venv\Scripts\python validar_gtfs.py ..\..\data\gtfs\alimentadoras-kml-2026.12.0\gtfs.zip
```

El zip es determinista: con las mismas entradas da el mismo SHA-256, que esta registrado en
`infra/otp/versions.json` (`tools/routing_data/verificar_versiones.py` lo comprueba). Si cambia
el feed, subir la version en `config/feed.json` y actualizar esa entrada.

### Configuracion

| Archivo | Contenido |
|---|---|
| `config/feed.json` | Version y fechas del feed, agencia, nombres de los campos del KML (`campos_paradero`), lista de rutas y supuestos comunes (calendario, frecuencias, velocidad, tiempo detenido, `agency_url`) |
| `config/rutas/<ruta>.json` | Una por ruta, todas con el mismo formato: KML, `route_short_name`, `id_gflota`, si es circular y supuestos propios (`route_long_name`, `trip_headsign`). Un supuesto de la ruta reemplaza al comun del mismo nombre |

Para agregar una ruta: dejar su KML en `ingestion/data/raw/red/RUTA_<ruta>.kml`, copiar una de
`config/rutas/`, cambiar `kml`, `source_id`, `route_short_name`, `id_gflota` y los nombres, y
agregarla a `rutas` en `config/feed.json`.

### Reglas

- **Ruta**: se identifica por `ID_GFLOTA` (el nombre de la linea del KML; es el `CODIGO_ID` de
  RECORRIDOS). Los paraderos con ese `ID_GFLOTA` son los **propios** de la ruta: de ellos salen el
  `route_id` (`ID_RUTA`, debe ser unico) y el orden oficial (`NRO_PARADA`).
- **Paraderos compartidos**: el KML de una ruta incluye paraderos que el shapefile asigna a otra
  ruta (llenan los huecos de `NRO_PARADA`). Son parte del recorrido: se conservan con su
  `ID_PARADER`, en su posicion sobre el trazado. Un mismo `ID_PARADER` es una sola parada en
  `stops.txt` aunque lo usen varias rutas.
- **Puntos sin `ID_PARADER`**: se conservan con un id `KML-<nombre>`.
- **Orden**: por la posicion de cada paradero sobre el trazado. En un circuito el trazado se rota
  para empezar en el paradero propio de menor `NRO_PARADA`; el viaje vuelve a ese paradero.

### Que sale de cada fuente

| Archivo GTFS | Contenido | Fuente | `data_class` |
|---|---|---|---|
| `agency.txt` | Transportes Aranjuez Santa Cruz S.A., `America/Bogota` | KML (descripcion) + config | OFFICIAL; `agency_url` ASSUMED |
| `routes.txt` | Una por ruta: `route_id` = `ID_RUTA`, color del estilo de la linea | KML | OFFICIAL; `route_long_name` ASSUMED (nombre en los despachos) |
| `stops.txt` | 238 paradas; 25 sin id (`KML-<nombre>`) | KML | OFFICIAL |
| `shapes.txt` | Trazado de cada KML, rotado para empezar en la parada 1 | KML | OFFICIAL |
| `trips.txt` | Un viaje modelo por ruta (`<route_id>_CIRCULAR`) | config | ASSUMED (headsign) |
| `stop_times.txt` | Tiempos por distancia a 15 km/h + 20 s por parada | config | ASSUMED |
| `frequencies.txt` | Cada 600 s de 05:00 a 23:00 | config | ASSUMED |
| `calendar.txt` | `DIARIO`, todos los dias, 2026-01-01 a 2027-12-31 | config | ASSUMED |
| `feed_info.txt` | Version `alimentadoras-kml-2026.12.0` | config | — |

| Ruta | `ID_GFLOTA` | `route_id` | Nombre (despachos) | Paraderos (propios / compartidos / sin id) | Trazado | Vuelta supuesta |
|---|---|---|---|---|---|---|
| 041 | 121275 | 90210 | Aranjuez Guadalupe | 39 (33 / 0 / 6) | 13.6 km | 67 min |
| 022 | 111225 | 90203 | Santa Cruz - Terminal | 69 (50 / 13 / 6) | 16.6 km | 90 min |
| 023 | 111235 | 90205 | Popular N° 1 | 82 (74 / 2 / 6) | 18.0 km | 99 min |
| 024 | 111255 | 90207 | Playón de los Comuneros - Oriental | 79 (58 / 13 / 8) | 18.4 km | 100 min |
| 042 | 111285 | 90211 | Aranjuez Intermedia | 70 (53 / 6 / 11) | 18.7 km | 98 min |

`wheelchair_boarding` y `wheelchair_accessible` quedan en `0` (sin informacion): el KML no
describe la accesibilidad de paraderos ni flota. La accesibilidad de cada bus se informara en
tiempo real (`VehicleDescriptor.wheelchair_accessible`).

### Salidas (`ingestion/data/gtfs/<version>/`, versionadas: la ingesta y el modulo network las usan)

| Archivo | Contenido |
|---|---|
| `*.txt`, `gtfs.zip` | El feed (el modulo network lee los `.txt`; la ingesta y OTP, el zip) |
| `provenance.json` | Registros `data_provenance` por ruta (uno OFFICIAL del KML, uno ASSUMED de la config), a que entidades aplican, checksum del zip y los supuestos con su motivo |
| `reporte.json` | Por ruta: paraderos por tipo, compartidos con su ruta duena, ids generados, distancia paradero-trazado (max 8.7 m), duracion supuesta de la vuelta y advertencias |

### Validacion

`validar_gtfs.py` cubre un subconjunto de las reglas de MobilityData: archivos y campos
obligatorios, ids unicos, referencias, zona horaria, URL y colores, coordenadas, secuencia y
tiempos de `stop_times`, `shape_dist_traveled` creciente, distancia paradero-trazado,
frecuencias sin traslapes y fechas. Resultado actual: **PASSED (0 errores, 0 avisos)**.
El validador oficial (Docker `ghcr.io/mobilitydata/gtfs-validator`) da 0 errores y 3 avisos
menores: sin correo de contacto en `feed_info`, un `stop_name` en mayusculas del KML y 25
paraderos sin id con nombre igual a la descripcion.

## Implicaciones para el tiempo real

- En RECORRIDOS, `CODIGO_ID` es el `ID_GFLOTA` del KML. Las variantes de la telemetria son rutas
  distintas: `041 I` es Aranjuez Guadalupe (121275, el KML de la 041) y `041 D` es Aranjuez
  Anillo (121265, sin KML); `024 PLAYÓN ORIENTAL` es la 024 del feed (111255), mientras que
  `024 PLAYÓN` (111245) y `024 BARRIAL` (113136) no tienen KML.
- Hoy la ingesta empareja por `route_short_name` (prefijo numerico de `rutaot`), asi que
  `041 D` cae en la 041 y las tres variantes de la 024 en la 024. El emparejamiento esperado es
  `ROUTE_ONLY`, con el despacho (`nombrearchivo`) como instancia de viaje (`start_time` = hora de
  despacho).
- El diagnostico muestra que **ninguna variante sigue el trazado oficial completo**: `041 I`
  coincide con el 57 % y `041 D` con el 50 %. Monitoreo deberia marcar como fuera del trazado
  cerca de la mitad de cada vuelta. Es el caso que el GTFS-RT debe hacer visible.

## Diagnostico con telemetria (opcional, no alimenta el GTFS)

Lee los CSV de `ingestion/data/raw/secretaria/` y descarga la red vial de OSM a `ingestion/data/cache/osm/`.
Por ahora solo cubren la 041 (sentidos `041 I` y `041 D`). Las salidas quedan en
`ingestion/data/diagnosticos/gtfs_041/` (no versionadas).

```cmd
.venv\Scripts\python diagnosticos\diag1_despachos.py
.venv\Scripts\python diagnosticos\diag2_osm.py
.venv\Scripts\python diagnosticos\diag3_shapes.py
.venv\Scripts\python diagnosticos\diag4_revision.py
.venv\Scripts\python diagnosticos\diag4b_imagen.py
```

- **Despacho**: una vuelta de un bus; una fila de RECORRIDOS; llave `nombrearchivo`
  (NIT + placa + fecha + hora de salida). Un bus hace ~7 despachos al dia.
- **Ping**: un registro del bus (posicion, hora, velocidad, pasajeros); una fila de PASAJEROS.
  Se generan con eventos de puerta, no cada N segundos (mediana de 71 s entre pings).

Pasos: limpieza de despachos y pings (`diag1`), red vial dirigida de OSM (`diag2`),
map-matching HMM de los 25 despachos con mas pings, eleccion de semilla y refinamiento por
consenso con pings de todos los despachos (`diag3`), y mapas de revision (`diag4`, `diag4b`).

| Variante | Longitud | Pings a <30 m | Despachos con >=90 % de pings ajustados | Coincide con el KML |
|---|---|---|---|---|
| 041 I | 13.48 km | 99.2 % | 99 % | 57 % |
| 041 D | 15.00 km | 98.8 % | 99 % | 50 % |

Hallazgos para reportar a Gestion de la Red:

- `041 I` y `041 D` son dos circuitos distintos, no la misma ruta en sentidos opuestos. `041 I`
  solo sirve los paraderos 1-9 del KML y `041 D` los 12-37; el 99.6 % de los despachos figura
  con `RECORRIDOINCUMPLIDO = S`.
- Cerca de la estacion Universidad del Metro, el 16 % de los despachos de `041 D` deja pasajeros
  a ~100 m del recorrido tipico (punto de transbordo sin paradero oficial).
- El 7 % de los despachos de `041 I` termina en (6.2883, -75.5510), fuera del circuito tipico.
- La 041 alterna de variante por dia: `041 D` los dias pares (16, 18, 20, 24, 26 de marzo) y
  `041 I` los impares (17, 19, 21, 25, 27); el 23 (festivo) operaron ambas.
