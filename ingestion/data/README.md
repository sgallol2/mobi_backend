# Datos de la prueba de concepto

Todo lo que usan los constructores de GTFS y la ingesta esta en esta carpeta. Ningun componente lee
archivos de fuera del repositorio.

**Por donde empezar**

- Que rutas hay, de que agencia y con que supuestos: [rutas-por-gtfs.csv](rutas-por-gtfs.csv).
- Que falta y como se cubre mientras tanto: [datos-faltantes.md](datos-faltantes.md).

**Contenido:** [Carpetas](#carpetas) · [raw](#raw-datos-originales) · [operacion](#operacion-horarios-legales) ·
[calibracion](#calibracion-lo-medido-con-telemetria) · [gtfs](#gtfs-lo-que-consume-el-motor-de-rutas) · [Notas](#notas)

## Carpetas

Los datos van de `raw` a `gtfs`: lo original se lee, se completa con `operacion` y `calibracion`, y sale un GTFS.

| Carpeta | Que contiene | En Git |
|---|---|---|
| [raw](#raw-datos-originales) | Datos originales, tal como los entrego cada fuente. No se editan | En parte |
| [operacion](#operacion-horarios-legales) | Horarios e intervalos de los buses segun las resoluciones de la Secretaria de Movilidad | Si |
| [calibracion](#calibracion-lo-medido-con-telemetria) | Horarios, frecuencias y velocidades medidos con la telemetria de los buses | Si |
| [gtfs](#gtfs-lo-que-consume-el-motor-de-rutas) | GTFS construidos por nuestras herramientas, una carpeta por version | En parte |
| trabajo | Resultados intermedios: grafos de OTP y particiones del replay. En AWS, el replay va al bucket de trabajo | No |
| lago | Copia local de los eventos de telemetria que guarda `lake-sink`. En AWS es S3 | No |
| diagnosticos | Mapas y tablas para revisar la telemetria de la 041 | No |
| cache | Descargas de OpenStreetMap que se reutilizan | No |

`trabajo`, `lago`, `diagnosticos` y `cache` se generan al ejecutar las herramientas.

## raw: datos originales

### Buses (red, secretaria, flota)

| Dato | Contenido | Origen |
|---|---|---|
| [KML 041](raw/red/RUTA_041.kml) | Recorrido y paraderos oficiales, con `ID_PARADER` y `NRO_PARADA` | Exportacion KML (Google My Maps) del shapefile de la ruta |
| KML [022](raw/red/RUTA_022.kml), [023](raw/red/RUTA_023.kml), [024](raw/red/RUTA_024.kml), [042](raw/red/RUTA_042.kml) | Lo mismo para las otras cuatro rutas (`ID_GFLOTA` 111225, 111235, 111255 y 111285). Incluyen paraderos compartidos que el shapefile asigna a otra ruta | Igual que el anterior |
| [Rutas MR](raw/red/alcaldia-rutas-mr-2026-12-22.geojson) | 252 rutas de buses colectivos, con ida y vuelta separadas. `id_ruta` es el de los KML e `id_gflota` el de la telemetria. EPSG:9377, sin horarios | Datos abiertos de la Alcaldia (GeoMedellin), CC BY-SA, 2026-12-22. sha256 `bce26bff89ce` |
| [Paraderos MR](raw/red/alcaldia-paraderos-mr-2026-12-22.geojson) | 10.498 paradas ordenadas de esas rutas. EPSG:9377, con `longitud` y `latitud`; sin accesibilidad | Igual que el anterior. sha256 `f194e4b15980` |
| [Pings](raw/secretaria/PASAJEROS_TRANSPORTES_ARANJUEZ_SANTA_CRUZ.csv) | Un evento de puerta con posicion por fila: 246.048 filas, del 16 al 27 de marzo de 2026 | Telemetria de la Secretaria de Movilidad (`;`, latin-1, coma decimal) |
| [Despachos](raw/secretaria/RECORRIDOS_TRANSPORTES_ARANJUEZ_SANTA_CRUZ.csv) | Una vuelta de un bus por fila: `idvehiculo` y hora de salida | Igual que el anterior |
| [Placas](raw/flota/placas_accesibles.csv) | 44 placas de buses accesibles | Lista de la fase 1 del proyecto; por confirmar con el operador |

### Metro y motor de rutas (metro, gtfs, osm, dem)

No se versionan. Los del motor de rutas se copian del archivo compartido y se comprueban contra
`infra/otp/versions.json` ([como hacerlo](../tools/routing_data/README.md)).

| Dato | Contenido | Origen |
|---|---|---|
| Alimentadoras | `alimentadoras-rutas-2026-12-22.geojson` y `alimentadoras-paradas-2026-12-22.geojson`: 47 rutas (103 itinerarios) y 1.836 registros de parada de las cuencas 3 y 6, en WGS84. Sin horarios ni accesibilidad | ArcGIS del Metro, 2026-12-22 ([items](#notas)). Sin licencia declarada |
| Tarifas | `tarifas-rutas-integradas-2026.xlsx`: tarifas por cuenca y empresa integrada. No trae rutas ni horarios | ArcGIS del Metro, 2026-12-22 ([item](#notas)) |
| GTFS de otros | GTFS del Metro de 2024 y 2025, y el comunitario de ColombiaTransit | Datos abiertos del Metro y ColombiaTransit |
| Mapa | OpenStreetMap recortado al Valle de Aburra | Geofabrik, extracto del 2026-12-01 |
| Elevacion | Modelo de Copernicus. Tambien puede estar FABDEM, usado solo para comparar en la PoC (licencia no comercial) | Copernicus GLO-30 y FABDEM |

## operacion: horarios legales

Lo que cada empresa esta autorizada a cumplir, no lo observado en la calle. Lo usa el feed `buses-oficiales`.

| Archivo | Contenido | Origen |
|---|---|---|
| [Resoluciones](operacion/resoluciones-2025.json) | Horario e intervalo maximo de 14 rutas por tipo de dia, con la equivalencia de codigos y su certeza | Cuatro resoluciones de 2025 en ASTREA (2026-12-22). Las lee [extraer_resoluciones.py](../tools/gtfs_buses_oficiales/extraer_resoluciones.py) |
| [Fichas](operacion/fichas-transcritas.json) | Horario, despachos por dia e intervalo de otras 13 rutas | Resoluciones de 2015, 2025 y 2026, leidas a mano porque traen las tablas como imagen o solo estan en la Gaceta (2026-12-28) |

## calibracion: lo medido con telemetria

Sale de los pings y despachos de la Secretaria: dias laborales del 16 al 27 de marzo de 2026.

| Archivo | Contenido | Lo genera |
|---|---|---|
| [Operacion](calibracion/telemetria-secretaria-2026-03.json) | Horario, frecuencia por franja y duracion de la vuelta de cada `ID_GFLOTA` | [calibrar_con_telemetria.py](../tools/gtfs_alimentadoras/calibrar_con_telemetria.py) |
| [Velocidad](calibracion/velocidad-por-calle-2026-03.json) | Segundos por metro en cada tramo de 50 m de las rutas de `buses-oficiales` por donde pasan buses medidos, y la validacion del metodo | [velocidad_por_calle.py](../tools/gtfs_buses_oficiales/velocidad_por_calle.py) |

## gtfs: lo que consume el motor de rutas

Los cuatro primeros forman el grafo de la aplicacion (perfil `piloto`): 93 rutas.

| Feed | Contenido | Lo genera |
|---|---|---|
| [metro](gtfs/metro-2025-ext-2026.12.1/) 2026.12.1 | 12 lineas del Metro, con calendario extendido a 2027 y tiempos de la linea A corregidos | [gtfs_metro](../tools/gtfs_metro/README.md), del GTFS 2025 del Metro |
| [integrados](gtfs/integrados-2024-ext-2026.12.1/) 2026.12.1 | 45 rutas integradas (Masivo de Occidente y SAO6), con calendario extendido a 2027 y la parada final de tres circulares | [gtfs_metro](../tools/gtfs_metro/README.md), del GTFS 2024 del Metro |
| [alimentadoras](gtfs/alimentadoras-2026.12.1/) 2026.12.1 | 022, 023, 024, 041 y 042: recorrido oficial y operacion observada | [gtfs_alimentadoras](../tools/gtfs_alimentadoras/README.md), de los KML y la calibracion |
| [buses](gtfs/buses-oficiales-2026.12.2/) 2026.12.2 | 31 rutas de la zona piloto con recorrido oficial. Horario observado en 2, legal en 27 y supuesto en 2; velocidad estimada con telemetria en 3 | [gtfs_buses_oficiales](../tools/gtfs_buses_oficiales/README.md), de las capas de la Alcaldia y del Metro |
| [colectivos](gtfs/colectivos-ct-2026.12.0/) 2026.12.0 | Buses de ColombiaTransit, sin nuestras alimentadoras. Solo para comparar en la PoC (perfil `local-colectivos`) | [gtfs_colectivos](../tools/gtfs_colectivos/README.md) |

Las versiones anteriores de `metro`, `integrados` y `buses` se conservan porque con ellas se obtuvieron
resultados de la PoC. Solo se versiona el `gtfs.zip` de `alimentadoras`; los demas incluyen datos sin
licencia de redistribucion declarada.

### Que zonas cubren

![Mapa de las 93 rutas de la aplicacion, por GTFS](mapa-rutas.png)

Lo genera [mapa_rutas.py](../tools/routing_data/mapa_rutas.py): hay que repetirlo al cambiar un GTFS. Omite un punto
mal ubicado en la linea 1 de Metroplus, que viene asi en el GTFS del Metro.

### En que se diferencian

Cada feed agrupa rutas segun **de donde salieron los datos**, no segun el tipo de bus.

| Feed | Quien opera las rutas | Red del Metro | En la aplicacion |
|---|---|---|---|
| metro | Metro de Medellin: metro, cables, tranvia y Metroplus | Si | Si |
| integrados | Masivo de Occidente y SAO6: los buses que llevan a las estaciones | Si | Si |
| alimentadoras | Transportes Aranjuez Santa Cruz, empresa privada | **No** | Si |
| buses | 13 empresas de buses; todas menos SAO6, ajenas al Metro | Solo la C6-016A | Si |
| colectivos | 36 empresas de todo tipo | Algunas | No, solo para comparar |

- **`alimentadoras` no son las alimentadoras del Metro**; esas son las de `integrados`. Las cinco son buses al
  Centro, del mismo tipo que las de `buses`. Estan aparte porque tienen KML y telemetria propios.
- **`buses` y `colectivos` son en gran parte las mismas rutas:** 30 de las 31 de `buses` estan en `colectivos`.
  `buses` usa fuentes oficiales; `colectivos` viene de ColombiaTransit, que no es oficial.
- **Independiente no significa sin conexion:** algunas rutas de `buses`, como la 260i, llegan a una estacion.

### Archivos de cada feed

Los escribe la herramienta al construir; no se editan a mano.

| Archivo | Que responde |
|---|---|
| `gtfs.zip` | El GTFS. Codigo, nombre y agencia de cada ruta estan adentro, en `routes.txt` y `agency.txt` |
| `provenance.json` | **De donde salio cada dato y cuanto confiar.** `data_provenance` tiene una entrada por fuente; `aplica_a` dice a que rutas, viajes o paradas corresponde; `supuestos`, los valores supuestos (alimentadoras y buses). Alimentara la tabla `data_provenance` del backend |
| `reporte.json` | **Como quedo la construccion:** paraderos, largo, duracion y advertencias; en los del Metro, festivos agregados y correcciones. Es para revisar; ningun componente lo consume |

### Clases de dato

| Clase | Significa |
|---|---|
| `OFFICIAL` | Lo publica una entidad |
| `OBSERVED` | Medido con telemetria |
| `ESTIMATED` | Calculado a partir de mediciones |
| `CURATED` | Recopilado por terceros |
| `ASSUMED` | Supuesto nuestro |

[rutas-por-gtfs.csv](rutas-por-gtfs.csv) resume todo esto por ruta (separado por `;`). Lo genera
[inventario_rutas.py](../tools/routing_data/inventario_rutas.py): hay que repetirlo al cambiar un GTFS.

## Notas

**Telemetria**

- `CODIGO_ID` de los despachos es el `ID_GFLOTA` de los KML: `041 I` = 121275 (Aranjuez Guadalupe, el KML
  de la 041) y `041 D` = 121265 (Aranjuez Anillo, sin KML). La 024 del KML es `024 PLAYÓN ORIENTAL` (111255).
- `CODIGORUTA` de los pings es constante (121265) y no sirve.
- La 041 alterna de variante por dia: `041 D` los pares (16, 18, 20, 24 y 26 de marzo) y `041 I` los
  impares (17, 19, 21, 25 y 27). El 23, festivo, operaron ambas.

**Archivos**

- Los `.txt` de `gtfs/` se versionan con LF (`.gitattributes`): el `gtfs.zip` se arma con esos bytes.
- Los dos CSV de telemetria suman 38 MB, por debajo del limite de GitHub (100 MB por archivo).

**Capas del Metro en ArcGIS**

- Rutas de alimentadoras: item `890bb205825b44019510b8d8954a7e81`, sha256 `57b7b3184745`.
- Paradas de alimentadoras: item `5ab395db7e30403bb85fe599d6af66bd`, sha256 `14cdc3f7e46c`.
- Tarifas: item `952b5888f780434185afbcc0c69dee6a`, sha256 `56c333ebc960`.
- El mismo conjunto de alimentadoras en MEData, de 2023, es CC BY-SA 4.0.
