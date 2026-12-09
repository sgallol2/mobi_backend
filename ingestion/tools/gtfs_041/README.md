# GTFS estatico de la ruta 041 (prueba de concepto)

Herramienta de la ingesta que construye el GTFS estatico a partir de la fuente oficial. Es la
base del flujo de ingesta 6.3: los mensajes
GTFS-RT que lleguen a Monitoreo se emparejan contra este GTFS.

## Principio

**El GTFS estatico solo usa fuentes oficiales**, que deben existir para cualquier ruta que se
integre (aqui, `ingestion/data/raw/red/RUTA_041.kml`). Lo que la fuente no trae (horarios, calendario, rotulos) se toma
de la seccion `supuestos` de la configuracion y queda registrado como `ASSUMED` en la
proveniencia, para reemplazarlo cuando exista una fuente oficial.

**La telemetria no alimenta el GTFS.** No esta garantizada para todas las rutas. Se usa en tiempo
real (GTFS-RT): Monitoreo compara cada posicion con el trazado oficial y marca las desviaciones.
La reconstruccion de recorridos con telemetria (`diagnosticos/`) queda como herramienta de
diagnostico para reportar a Gestion de la Red diferencias persistentes con el dato oficial.

## Constructor (fuentes oficiales)

```cmd
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python construir_gtfs.py config\ruta_041.json
.venv\Scripts\python validar_gtfs.py ..\..\data\gtfs\041-kml-2026.12.0\gtfs.zip
```

Para otra ruta: dejar su KML en `ingestion/data/raw/red/`, copiar `config/ruta_041.json`, apuntar
`fuente_oficial.kml` a el (relativo a `ingestion/data/`) y ajustar
los nombres de los campos del KML (`campos_paradero`) y los supuestos.

### Que sale de cada fuente

| Archivo GTFS | Contenido | Fuente | `data_class` |
|---|---|---|---|
| `agency.txt` | Transportes Aranjuez Santa Cruz S.A., `America/Bogota` | KML (descripcion) + config | OFFICIAL; `agency_url` ASSUMED |
| `routes.txt` | `route_id=90210` (`ID_RUTA`), `041`, color `C2185B` (estilo de la linea) | KML | OFFICIAL; `route_long_name` ASSUMED |
| `stops.txt` | 39 paraderos: 33 con `ID_PARADER`, 6 sin id (se genera `KML-<nombre>`) | KML | OFFICIAL |
| `shapes.txt` | Trazado del KML (13.6 km), rotado para empezar en la parada 1 | KML | OFFICIAL |
| `trips.txt` | Un viaje modelo `90210_CIRCULAR` | config | ASSUMED (headsign) |
| `stop_times.txt` | 40 paradas (vuelve a la parada 1); tiempos por distancia a 15 km/h + 20 s por parada | config | ASSUMED |
| `frequencies.txt` | Cada 600 s de 05:00 a 23:00 | config | ASSUMED |
| `calendar.txt` | `DIARIO`, todos los dias, 2026-01-01 a 2027-12-31 | config | ASSUMED |
| `feed_info.txt` | Version `041-kml-2026.12.0` | config | — |

`wheelchair_boarding` y `wheelchair_accessible` quedan en `0` (sin informacion): el KML no
describe la accesibilidad de paraderos ni flota. La accesibilidad de cada bus se informara en
tiempo real (`VehicleDescriptor.wheelchair_accessible`).

### Salidas (`ingestion/data/gtfs/<version>/`, versionadas: la ingesta las usa)

| Archivo | Contenido |
|---|---|
| `*.txt`, `gtfs.zip` | El feed |
| `provenance.json` | Registros `data_provenance` (uno OFFICIAL del KML, uno ASSUMED de la config), a que entidades aplican, checksum del zip y los supuestos con su motivo |
| `reporte.json` | Paraderos, distancia paradero-trazado (max 7.3 m), ids generados, duracion supuesta de la vuelta (67 min) y advertencias |

### Validacion

`validar_gtfs.py` cubre un subconjunto de las reglas de MobilityData: archivos y campos
obligatorios, ids unicos, referencias, zona horaria, URL y colores, coordenadas, secuencia y
tiempos de `stop_times`, `shape_dist_traveled` creciente, distancia paradero-trazado,
frecuencias sin traslapes y fechas. Resultado actual: **PASSED (0 errores, 0 avisos)**.
Cuando haya Java, correr tambien el validador oficial
(`gtfs-validator-cli.jar -i gtfs.zip -o reporte/`).

## Implicaciones para el tiempo real

- La telemetria trae `rutaot = "041 I"` y `"041 D"`; ambos se emparejan con `route_id=90210` y
  el viaje modelo `90210_CIRCULAR`. El GTFS oficial no distingue esas variantes, asi que el
  emparejamiento esperado es `ROUTE_ONLY`, con el despacho (`nombrearchivo`) como instancia de
  viaje (`start_time` = hora de despacho).
- El diagnostico muestra que **ninguna variante sigue el trazado oficial completo**: `041 I`
  coincide con el 57 % y `041 D` con el 50 %. Monitoreo deberia marcar como fuera del trazado
  cerca de la mitad de cada vuelta. Es el caso que el GTFS-RT debe hacer visible.

## Diagnostico con telemetria (opcional, no alimenta el GTFS)

Lee los CSV de `ingestion/data/raw/secretaria/` y descarga la red vial de OSM a `ingestion/data/cache/osm/`.
Las salidas quedan en `ingestion/data/diagnosticos/gtfs_041/` (no versionadas).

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
