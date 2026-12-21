# GTFS estatico de las rutas alimentadoras (prueba de concepto)

Herramienta de la ingesta que construye el GTFS estatico a partir de las fuentes oficiales. Es la
base del flujo de ingesta 6.3: los mensajes GTFS-RT que lleguen a Monitoreo se emparejan contra
este GTFS. Hoy cubre las rutas 041, 022, 023, 024 y 042 de Transportes Aranjuez Santa Cruz en un
solo feed.

## Principio

**Trazados y paraderos solo de fuentes oficiales**, que deben existir para cualquier ruta que se
integre (aqui, `ingestion/data/raw/red/RUTA_<ruta>.kml`).

**La operacion (horario, frecuencias y duracion de la vuelta) sale de la telemetria cuando la
hay** (`calibrar_con_telemetria.py`, `data_class` OBSERVED, `method` CALIBRATED_FROM_AVL). La
telemetria no esta garantizada para todas las rutas: una ruta sin ella conserva los `supuestos` de
la configuracion (ASSUMED). Lo demas que la fuente oficial no trae (calendario, rotulos) tambien
queda como ASSUMED en la proveniencia, para reemplazarlo cuando exista una fuente oficial.

La telemetria nunca cambia trazados ni paraderos: las diferencias con el dato oficial (variantes,
paraderos de hecho) se reportan con los diagnosticos (`diagnosticos/`) a Gestion de la Red.

## Constructor (fuentes oficiales)

Con Docker (recomendado; tambien sirve si Windows bloquea las DLL de `pyproj` en el venv). Desde
la raiz del backend:

```cmd
docker build -t mobi-gtfs-tools ingestion\tools\gtfs_alimentadoras
docker run --rm -v "%cd%\ingestion:/ingestion" mobi-gtfs-tools python calibrar_con_telemetria.py config/calibracion.json
docker run --rm -v "%cd%\ingestion:/ingestion" mobi-gtfs-tools python construir_gtfs.py config/feed.json
docker run --rm -v "%cd%\ingestion:/ingestion" mobi-gtfs-tools python validar_gtfs.py ../../data/gtfs/alimentadoras-2026.12.1/gtfs.zip
```

Con un entorno local, desde esta carpeta:

```cmd
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python calibrar_con_telemetria.py config\calibracion.json
.venv\Scripts\python construir_gtfs.py config\feed.json
.venv\Scripts\python validar_gtfs.py ..\..\data\gtfs\alimentadoras-2026.12.1\gtfs.zip
```

El zip es determinista: con las mismas entradas da el mismo SHA-256, que esta registrado en
`infra/otp/versions.json` (`tools/routing_data/verificar_versiones.py` lo comprueba). Si cambia
el feed, subir la version en `config/feed.json` y actualizar esa entrada.

### Configuracion

| Archivo | Contenido |
|---|---|
| `config/feed.json` | Version y fechas del feed, agencia, nombres de los campos del KML (`campos_paradero`), archivo de calibracion, lista de rutas y supuestos comunes (calendario, frecuencias, velocidad, tiempo detenido, `agency_url`) |
| `config/calibracion.json` | Reglas de la calibracion con telemetria: fuente, tipo de dia, dias minimos, franjas, despachos aptos y redondeos |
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
| `stop_times.txt` | Vuelta observada repartida por distancia sobre el trazado (sin telemetria: 15 km/h + 20 s por parada) | telemetria (config) | OBSERVED (ASSUMED) |
| `frequencies.txt` | Horario de servicio e intervalo por franja observados (sin telemetria: cada 600 s de 05:00 a 23:00) | telemetria (config) | OBSERVED (ASSUMED) |
| `calendar.txt` | `DIARIO`, todos los dias, 2026-01-01 a 2027-12-31; fines de semana y festivos con la operacion laboral | config | ASSUMED |
| `feed_info.txt` | Version `alimentadoras-2026.12.1` | config | — |

| Ruta | `ID_GFLOTA` | `route_id` | Nombre (despachos) | Paraderos (propios / compartidos / sin id) | Trazado | Vuelta observada (antes supuesta) |
|---|---|---|---|---|---|---|
| 041 | 121275 | 90210 | Aranjuez Guadalupe | 39 (33 / 0 / 6) | 13.6 km | 77 min (67) |
| 022 | 111225 | 90203 | Santa Cruz - Terminal | 69 (50 / 13 / 6) | 16.6 km | 97 min (90) |
| 023 | 111235 | 90205 | Popular N° 1 | 82 (74 / 2 / 6) | 18.0 km | 104 min (99) |
| 024 | 111255 | 90207 | Playón de los Comuneros - Oriental | 79 (58 / 13 / 8) | 18.4 km | 89 min (100) |
| 042 | 111285 | 90211 | Aranjuez Intermedia | 70 (53 / 6 / 11) | 18.7 km | 112 min (98) |

`wheelchair_boarding` y `wheelchair_accessible` quedan en `0` (sin informacion): el KML no
describe la accesibilidad de paraderos ni flota. La accesibilidad de cada bus se informara en
tiempo real (`VehicleDescriptor.wheelchair_accessible`).

### Salidas (`ingestion/data/gtfs/<version>/`, versionadas: la ingesta y el modulo network las usan)

| Archivo | Contenido |
|---|---|
| `*.txt`, `gtfs.zip` | El feed (el modulo network lee los `.txt`; la ingesta y OTP, el zip) |
| `provenance.json` | Registros `data_provenance` por ruta (uno OFFICIAL del KML, uno ASSUMED de la config y, si esta calibrada, uno OBSERVED de la telemetria), a que entidades aplican, checksum del zip y de la calibracion, y los supuestos con su motivo |
| `reporte.json` | Por ruta: paraderos por tipo, compartidos con su ruta duena, ids generados, distancia paradero-trazado (max 8.7 m), origen de la operacion (OBSERVED o ASSUMED), duracion de la vuelta, frecuencias y advertencias |

### Validacion

`validar_gtfs.py` cubre un subconjunto de las reglas de MobilityData: archivos y campos
obligatorios, ids unicos, referencias, zona horaria, URL y colores, coordenadas, secuencia y
tiempos de `stop_times`, `shape_dist_traveled` creciente, distancia paradero-trazado,
frecuencias sin traslapes y fechas. Resultado actual: **PASSED (0 errores, 0 avisos)**.
El validador oficial (Docker `ghcr.io/mobilitydata/gtfs-validator`) da 0 errores y 3 avisos
menores: sin correo de contacto en `feed_info`, un `stop_name` en mayusculas del KML y 25
paraderos sin id con nombre igual a la descripcion.

## Calibracion con telemetria

`calibrar_con_telemetria.py` lee los pings (PASAJEROS) y los despachos (RECORRIDOS) de la
Secretaria y escribe `ingestion/data/calibracion/telemetria-secretaria-2026-03.json` (versionado:
el GTFS depende de el y su SHA-256 queda en `provenance.json`). Reglas en `config/calibracion.json`:

- **Ruta del despacho:** su `CODIGO_ID` en RECORRIDOS (= `ID_GFLOTA` del KML). Si falta, se
  infiere de `RUTAOT` solo cuando corresponde a un unico `CODIGO_ID` (482 despachos); los 221 de
  la 024 sin cruce se descartan porque `024` agrupa tres variantes. Asi las variantes sin KML
  (`041 D`, `024 PLAYÓN`, `024 BARRIAL`) no calibran rutas que no siguen; igual se calibran y
  quedan en el archivo como informacion.
- **Solo dias laborales** (9 en el periodo, frente a 1 sabado y 2 domingos o festivos). El GTFS
  sigue con un calendario diario: fines de semana y festivos usan la operacion laboral (ASSUMED).
- **Horario:** mediana diaria del primer y del ultimo despacho. **Frecuencias:** por franja
  (madrugada, 6-9, 9-16, 16-19, noche), duracion de la franja / mediana diaria de despachos.
- **Vuelta:** mediana de los despachos aptos (al menos 10 pings, 30 a 180 min) entre el primer y
  el ultimo evento de puerta, repartida por distancia sobre el trazado del KML. La velocidad
  medida con los pings (8-9 km/h) queda solo como referencia: la linea recta entre eventos de
  puerta subestima la distancia en ~15 %.
- **Un solo viaje modelo por ruta:** la ingesta asigna el `trip_id` solo cuando la ruta tiene un
  unico viaje, y la vuelta no varia por franja en un viaje con `frequencies.txt`. La vuelta por
  franja queda en el archivo de calibracion (`franjas`).

| Ruta | Servicio observado | Intervalo por franja (min) | Antes (supuesto) |
|---|---|---|---|
| 041 (`041 I`) | 03:55-21:20 | 8 / 5 / 6 / 6 / 16 | 05:00-23:00 cada 10 |
| 022 | 03:45-20:45 | 8 / 8 / 10 / 11 / 18 | 05:00-23:00 cada 10 |
| 023 | 04:20-21:05 | 6 / 5 / 7 / 8 / 18 | 05:00-23:00 cada 10 |
| 024 (`024 PLAYÓN ORIENTAL`) | 04:00-20:50 | 15 / 15 / 18 / 22 / 22 | 05:00-23:00 cada 10 |
| 042 | 04:30-20:50 | 9 / 9 / 12 / 12 / 28 | 05:00-23:00 cada 10 |

Limitaciones: 12 dias de marzo de 2026 de un solo operador; el fin de semana no esta calibrado; la
041 alterna de variante por dia, asi que su horario sale solo de los dias en que opero `041 I`.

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

## Diagnostico de recorridos con telemetria (opcional, no alimenta el GTFS)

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
