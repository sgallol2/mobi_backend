# Entradas del motor de rutas (OSM, DEM, GTFS)

Herramienta de la ingesta que prepara los archivos que consume el motor de planificacion (OTP;
MOTIS como respaldo) y verifica que sean exactamente los fijados en
[`infra/otp/versions.json`](../../../infra/otp/versions.json).

## Principio

**Una sola version de cada entrada para todo el equipo.** `versions.json` es la fuente unica: la
leen Terraform (`infra/otp`), estos scripts, las pruebas de `poc/routing` y la visualizacion de
mapas. Una persona fija cada version (descarga, recorta y registra fecha y SHA-256 en
`versions.json`) y comparte los archivos (S3 Raw, zona `routing_export`). Los demas los copian en
la misma ruta y los comprueban con `verificar_versiones.py`.

## Uso

Solo biblioteca estandar de Python (3.10 o superior); no necesita entorno virtual.

```cmd
rem Quien recibe los archivos: copiarlos a la ruta de versions.json ("path") y comprobar
py verificar_versiones.py

rem Quien fija una version nueva
py descargar_osm.py                      rem extracto mas reciente de Geofabrik
py descargar_osm.py --fecha 2026-12-01   rem o uno con fecha
py descargar_dem.py
py registrar_gtfs.py metro-tumi C:\Descargas\gtfs_metro.zip --fuente "TUMI DataHub"
```

Los scripts de descarga se niegan a cambiar una version ya fijada sin `--reemplazar`, y
`--no-fijar` descarga sin tocar `versions.json` (para pruebas).

| Script | Que hace |
|---|---|
| `descargar_osm.py` | Descarga `colombia-AAMMDD.osm.pbf` de Geofabrik (sin `--fecha`, el que apunta `colombia-latest`), verifica el MD5 publicado, lo recorta con el `bbox` y la `osmium_strategy` de `versions.json` y registra URL con fecha, fecha, ruta, SHA-256 y version de osmium. Sin osmium instalado usa Docker con `ubuntu:24.04` y el `osmium-tool` de apt, la misma version que instala la EC2. |
| `descargar_dem.py` | Descarga la tesela de `versions.json` del bucket publico de Copernicus por HTTPS (sin cuenta de AWS) y registra URL, ruta, SHA-256 y fecha de la fuente. |
| `registrar_gtfs.py` | Registra un GTFS descargado a mano (el del Metro no tiene descarga automatica): comprueba archivos obligatorios, lo copia a `raw/gtfs/<id>-<fecha>.zip` y guarda ruta y SHA-256. |
| `verificar_versiones.py` | Compara cada archivo local con su SHA-256 en `versions.json`: `OK`, `PENDIENTE`, `FALTA` o `DIFERENTE`. Sale con 1 si algo falta o difiere (`--estricto`: tambien si hay pendientes). |

## Archivos

| Entrada | Ruta local (no versionada) | Fuente |
|---|---|---|
| OSM | `ingestion/data/raw/osm/valle-aburra-AAAA-MM-DD.osm.pbf` | Geofabrik, extracto con fecha. Geofabrik conserva los ultimos dias, el primero de cada mes y el 1 de enero de cada ano; el extracto completo queda en `data/cache/osm/` |
| DEM | `ingestion/data/raw/dem/<tesela>.tif` | Copernicus GLO-30 (DSM, geoide EGM2008, metros), `s3://copernicus-dem-30m` |
| GTFS alimentadoras (041, 022, 023, 024, 042) | `ingestion/data/gtfs/alimentadoras-kml-2026.12.0/gtfs.zip` (versionado) | `tools/gtfs_alimentadoras` |
| GTFS Metro | `ingestion/data/raw/gtfs/metro-tumi-AAAA-MM-DD.zip` | TUMI DataHub (descarga manual) |

## Efecto en el despliegue

`infra/otp` toma de `versions.json` la URL de OSM. Al fijar OSM, esa URL pasa de
`colombia-latest` a un archivo con fecha, asi que la EC2 recorta siempre el mismo extracto, pero el
`user_data` cambia y el siguiente `terraform apply` reemplaza la instancia. Revisar con
`terraform plan` antes de aplicar.
