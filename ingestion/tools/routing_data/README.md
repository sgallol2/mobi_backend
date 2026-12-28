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
py registrar_gtfs.py metro-medellin-2025 C:\Descargas\gtfs_metro.zip --fuente "Datos Abiertos Metro"
```

Para correr OTP en local con esas entradas (Docker), desde la raiz de `mobi_backend`:

```cmd
py ingestion\tools\routing_data\otp_local.py servir local      rem construye si hace falta; http://localhost:8090/
py ingestion\tools\routing_data\otp_local.py servir poc\routing\fixtures\gtfs-t2\perfil-otp.json --variante costos --puerto 8091
py ingestion\tools\routing_data\otp_local.py detener local
```

Los scripts de descarga se niegan a cambiar una version ya fijada sin `--reemplazar`, y
`--no-fijar` descarga sin tocar `versions.json` (para pruebas).

| Script | Que hace |
|---|---|
| `descargar_osm.py` | Descarga `colombia-AAMMDD.osm.pbf` de Geofabrik (sin `--fecha`, el que apunta `colombia-latest`), verifica el MD5 publicado, lo recorta con el `bbox` y la `osmium_strategy` de `versions.json` y registra URL con fecha, fecha, ruta, SHA-256 y version de osmium. Sin osmium instalado usa Docker con `ubuntu:24.04` y el `osmium-tool` de apt, la misma version que instala la EC2. |
| `descargar_dem.py` | Descarga la tesela de `versions.json` del bucket publico de Copernicus por HTTPS (sin cuenta de AWS) y registra URL, ruta, SHA-256 y fecha de la fuente. |
| `registrar_gtfs.py` | Registra un GTFS descargado a mano (el del Metro no tiene descarga automatica): comprueba archivos obligatorios, lo copia a `raw/gtfs/<id>-<fecha>.zip` y guarda ruta y SHA-256. |
| `otp_local.py` | Construye y sirve un grafo de OTP en Docker con la imagen y las entradas de `versions.json`, comprobadas por SHA-256. Un perfil dice que entra en el grafo (`infra/otp/perfiles/local.json`: OSM, DEM, Metro y alimentadoras; `poc/routing/fixtures/gtfs-t2/perfil-otp.json`: T2) y las variantes de `router-config`, que se eligen al servir sin reconstruir. El grafo queda en `ingestion/data/trabajo/otp/<perfil>/` y solo se reconstruye si cambian sus entradas. `construir`, `servir` (puerto 8090; 8080 es de docker-compose), `detener`. |
| `grafo_compartido.py` | Grafo de la aplicacion (perfil `piloto`): `fijar` la version, `construir-aws` en una EC2 temporal, `descargar`, `construir-local` y `verificar` contra `infra/otp/grafo.json`. Lo sirven la EC2 y docker-compose ([guia](../../../infra/otp/README.md)). |
| `inventario_rutas.py` | Escribe [`ingestion/data/rutas-por-gtfs.csv`](../../data/rutas-por-gtfs.csv): codigo, agencia, origen de cada dato y supuestos de todas las rutas de un perfil (defecto `piloto`). Repetir al cambiar un GTFS. |
| `mapa_rutas.py` | Dibuja [`ingestion/data/mapa-rutas.png`](../../data/mapa-rutas.png): las rutas de un perfil, juntas y por GTFS, sobre comunas y municipios de OpenStreetMap. Usa el entorno de `gtfs_alimentadoras`. |
| `verificar_versiones.py` | Compara cada archivo local con su SHA-256 en `versions.json`: `OK`, `PENDIENTE`, `FALTA` o `DIFERENTE`. Sale con 1 si algo falta o difiere (`--estricto`: tambien si hay pendientes). |

## Archivos

| Entrada | Ruta local (no versionada) | Fuente |
|---|---|---|
| OSM | `ingestion/data/raw/osm/valle-aburra-AAAA-MM-DD.osm.pbf` | Geofabrik, extracto con fecha. Geofabrik conserva los ultimos dias, el primero de cada mes y el 1 de enero de cada ano; el extracto completo queda en `data/cache/osm/` |
| DEM | `ingestion/data/raw/dem/<tesela>.tif` | Copernicus GLO-30 (DSM, geoide EGM2008, metros), `s3://copernicus-dem-30m` |
| GTFS alimentadoras (041, 022, 023, 024, 042) | `ingestion/data/gtfs/alimentadoras-2026.12.1/gtfs.zip` (versionado) | `tools/gtfs_alimentadoras` |
| GTFS Metro | `ingestion/data/raw/gtfs/metro-medellin-AAAA-AAAA-MM-DD.zip` | Datos Abiertos del Metro de Medellin (descarga manual, `registrar_gtfs.py`) |
| GTFS Metro con calendario extendido | `ingestion/data/gtfs/metro-2025-ext-2026.12.1/gtfs.zip` (solo `provenance.json` y `reporte.json` versionados) | `tools/gtfs_metro` |

## Efecto en el despliegue

La EC2 no lee estas entradas: sirve el grafo fijado en `infra/otp/grafo.json`. Cambiar OSM, DEM o GTFS no
la afecta hasta `fijar` una version nueva y correr `infra/otp/desplegar.sh`.
