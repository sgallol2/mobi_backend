# Entradas del motor de rutas (OSM, DEM, GTFS)

Herramienta de la ingesta que prepara los archivos que consume el motor de planificacion (OTP;
MOTIS como respaldo) y verifica que sean exactamente los fijados en
[`infra/otp/versions.json`](../../../infra/otp/versions.json).

## Principio

**Una sola version de cada entrada para todo el equipo.** `versions.json` es la fuente unica: la
leen Terraform (`infra/otp`), esta herramienta, las pruebas de `poc/routing` y la visualizacion de
mapas. `colombia-latest.osm.pbf` cambia cada dia, asi que no se descarga por separado: una persona
descarga y recorta una vez, registra fecha y SHA-256 en `versions.json` y comparte el archivo
(S3 Raw, zona `routing_export`). Los demas lo copian y lo verifican.

## Archivos

| Entrada | Destino local (no versionado) | Fuente | Version |
|---|---|---|---|
| OSM | `ingestion/data/raw/osm/<file>` | Geofabrik, extracto de Colombia recortado con `osmium extract -b <bbox> --strategy=<osmium_strategy>` | `versions.json` → `osm` |
| DEM | `ingestion/data/raw/dem/<file>` | Copernicus GLO-30, bucket publico `s3://copernicus-dem-30m` (`--no-sign-request`) | `versions.json` → `dem` |
| GTFS 041 | `ingestion/data/gtfs/<id>/gtfs.zip` (versionado) | `tools/gtfs_041` | `versions.json` → `gtfs` |
| GTFS Metro | `ingestion/data/raw/gtfs/<file>` | TUMI DataHub | `versions.json` → `gtfs` |

## Pasos previstos (por implementar)

| Script | Que hace |
|---|---|
| `descargar_osm.py` | Descarga el extracto de Colombia, lo recorta con el bbox y la estrategia de `versions.json`, nombra el archivo con la fecha y escribe el SHA-256. Solo se corre al fijar una version nueva. |
| `descargar_dem.py` | Descarga la tesela de `versions.json` y escribe el SHA-256. |
| `verificar_versiones.py` | Compara los archivos locales con `versions.json` y falla si alguno falta o no coincide. Es lo que corre quien recibe los archivos. |

Requisitos externos: `osmium-tool` (o la imagen Docker `stefda/osmium-tool`) y AWS CLI.

Verificacion manual mientras no existan los scripts:

```powershell
Get-FileHash .\ingestion\data\raw\osm\valle-aburra-AAAA-MM-DD.osm.pbf -Algorithm SHA256
```
