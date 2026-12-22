# Datos de la prueba de concepto

Todo lo que usan el constructor GTFS (`ingestion/tools/gtfs_alimentadoras`) y la ingesta esta en esta
carpeta. Ningun componente lee archivos de fuera del repositorio.

| Ruta | Contenido | Clase | Origen |
|---|---|---|---|
| `raw/red/RUTA_041.kml` | Paraderos oficiales (`ID_PARADER`, `NRO_PARADA`, ...) y trazado de la ruta 041 | OFFICIAL | Exportacion KML del shapefile de la ruta (archivo original `RUTA 041.kml`) |
| `raw/red/RUTA_022.kml`, `RUTA_023.kml`, `RUTA_024.kml`, `RUTA_042.kml` | Paraderos y trazado de las rutas 022, 023, 024 y 042 (`ID_GFLOTA` 111225, 111235, 111255, 111285). Incluyen paraderos compartidos que el shapefile asigna a otra ruta | OFFICIAL | Exportacion KML del shapefile de cada ruta (archivos originales `RUTA 0NN.kml`) |
| `raw/secretaria/PASAJEROS_TRANSPORTES_ARANJUEZ_SANTA_CRUZ.csv` | Pings: un evento de puerta con posicion por fila (246.048 filas, 16-27 mar 2026) | Fuente de telemetria | Secretaria de Movilidad (`;`, latin-1, coma decimal) |
| `raw/secretaria/RECORRIDOS_TRANSPORTES_ARANJUEZ_SANTA_CRUZ.csv` | Despachos: una vuelta de un bus por fila (`idvehiculo`, hora de salida) | Fuente de telemetria | Secretaria de Movilidad |
| `raw/flota/placas_accesibles.csv` | 44 placas de buses accesibles | CURATED | Lista usada en la fase 1 del proyecto; por confirmar con el operador |
| `gtfs/alimentadoras-2026.12.1/` | GTFS estatico de las rutas 041, 022, 023, 024 y 042 (`*.txt`, `gtfs.zip`, `provenance.json`, `reporte.json`) | Derivado | `tools/gtfs_alimentadoras`: trazados y paraderos de los KML (OFFICIAL), operacion de la calibracion (OBSERVED) y el resto de supuestos `ASSUMED` |
| `calibracion/telemetria-secretaria-2026-03.json` | Horario, frecuencias por franja y vuelta observados por `ID_GFLOTA` (dias laborales del 16 al 27 de marzo de 2026) | Derivado | `tools/gtfs_alimentadoras/calibrar_con_telemetria.py` a partir de los CSV de la Secretaria |
| `gtfs/metro-2025-ext-2026.12.0/` | GTFS del Metro con calendario extendido a 2027 (`provenance.json`, `reporte.json`; el `gtfs.zip` no se versiona por licencia) | Derivado | `tools/gtfs_metro` a partir de `raw/gtfs/metro-medellin-2025-*.zip` + supuestos `ASSUMED` |
| `gtfs/integrados-2024-ext-2026.12.0/` | 45 rutas integradas del Metro (MDO y SAO) del GTFS 2024 con calendario extendido a 2027 (`provenance.json`, `reporte.json`; el `gtfs.zip` no se versiona por licencia). Solo en el perfil `local-integrados` | Derivado | `tools/gtfs_metro` (filtro por agencia) a partir de `raw/gtfs/metro-medellin-2024-*.zip` + supuestos `ASSUMED` |
| `gtfs/colectivos-ct-2026.12.0/` | Buses colectivos de Medellin del GTFS comunitario de ColombiaTransit, sin nuestras alimentadoras (`provenance.json`, `reporte.json`; el `gtfs.zip` no se versiona: sin licencia). Solo en el perfil `local-colectivos` | Derivado (PoC) | `tools/gtfs_colectivos` a partir de `raw/gtfs/colectivos-colombiatransit-*.zip` |

Generado localmente y no versionado (`.gitignore`):

| Ruta | Lo genera |
|---|---|
| `trabajo/` | `ingestion preparar` y `tick`: particiones del replay, cuarentena, manifest y checkpoints (en AWS es el bucket de trabajo) |
| `diagnosticos/gtfs_041/` | Diagnosticos AVL de la 041 (`tools/gtfs_alimentadoras/diagnosticos`: mapas, shapes reconstruidos) |
| `cache/osm/` | Red vial de OpenStreetMap descargada por `diag2_osm.py` |
| `raw/osm/`, `raw/dem/`, `raw/gtfs/` | Entradas del motor de rutas (OSM recortado, DEM, GTFS de otras agencias). No se generan aqui: se copian del archivo compartido y se verifican contra `infra/otp/versions.json` (ver `tools/routing_data`) |

Notas:

- Los `.txt` de `gtfs/` se versionan con LF (`.gitattributes`): el `gtfs.zip` se arma con esos bytes.
- Los CSV ocupan 38 MB; los dos pasan el limite de 100 MB por archivo de GitHub.
- En RECORRIDOS, `CODIGO_ID` es el `ID_GFLOTA` de los KML: `041 I` = 121275 (Aranjuez Guadalupe,
  el KML de la 041) y `041 D` = 121265 (Aranjuez Anillo, sin KML); la 024 del KML es
  `024 PLAYÓN ORIENTAL` (111255). `CODIGORUTA` de PASAJEROS es constante (121265) y no sirve.
- La 041 alterna de variante por dia: `041 D` los dias pares (16, 18, 20, 24, 26 de marzo) y
  `041 I` los impares (17, 19, 21, 25, 27); el 23 (festivo) operaron ambas.
