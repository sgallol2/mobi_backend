"""
Fija la version de OSM del motor de rutas.

1. Elige un extracto de Colombia de Geofabrik con fecha (colombia-AAMMDD.osm.pbf). Sin --fecha usa
   el mas reciente (colombia-latest redirige a el).
2. Lo descarga a ingestion/data/cache/osm/ y verifica el MD5 que publica Geofabrik.
3. Lo recorta con osmium al bbox y la estrategia de versions.json. Si osmium no esta instalado,
   usa Docker con ubuntu:24.04 y el osmium-tool de apt, la misma version que instala la EC2.
4. Escribe ingestion/data/raw/osm/valle-aburra-AAAA-MM-DD.osm.pbf y registra en versions.json la
   URL con fecha, la fecha, la ruta, el SHA-256 y la version de osmium.

Solo se corre para fijar una version nueva. Quien recibe el archivo usa verificar_versiones.py.

Uso:
  py descargar_osm.py                     # el extracto mas reciente
  py descargar_osm.py --fecha 2026-12-01  # un extracto con fecha (Geofabrik guarda los ultimos
                                          # dias, el primero de cada mes y el 1 de enero de cada ano)
  py descargar_osm.py --no-fijar          # descarga y recorta sin tocar versions.json
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
from datetime import date, datetime
from urllib.error import HTTPError

from comun import (
    CACHE_OSM_DIR,
    DATA_DIR,
    OSM_DIR,
    ErrorDatos,
    cargar_versiones,
    descargar,
    ejecutar,
    guardar_versiones,
    leer_texto,
    md5,
    ruta_repo,
    sha256,
    url_final,
)

GEOFABRIK = "https://download.geofabrik.de/south-america/colombia"
REGION = "colombia"
DOCKER_IMAGE = "ubuntu:24.04"


def resolver_fecha(fecha: str | None) -> date:
    if fecha:
        return date.fromisoformat(fecha)
    final = url_final(f"{GEOFABRIK}/{REGION}-latest.osm.pbf")
    m = re.search(rf"{REGION}-(\d{{6}})\.osm\.pbf$", final)
    if not m:
        raise ErrorDatos(f"No se pudo deducir la fecha del extracto mas reciente: {final}")
    return datetime.strptime(m.group(1), "%y%m%d").date()


def descargar_extracto(fecha: date) -> tuple[str, str]:
    nombre = f"{REGION}-{fecha:%y%m%d}.osm.pbf"
    url = f"{GEOFABRIK}/{nombre}"
    try:
        md5_esperado = leer_texto(url + ".md5").split()[0]
    except HTTPError as e:
        raise ErrorDatos(f"Geofabrik no tiene {nombre} ({e.code}). Revisa las fechas en {GEOFABRIK}/") from e

    destino = CACHE_OSM_DIR / nombre
    if destino.exists() and md5(destino) == md5_esperado:
        print(f"Ya descargado: {destino}")
    else:
        print(f"Descargando {url}")
        descargar(url, destino)
        if md5(destino) != md5_esperado:
            destino.unlink()
            raise ErrorDatos(f"El MD5 de {nombre} no coincide con el publicado por Geofabrik")
    return url, md5_esperado


def recortar(fecha: date, bbox: str, estrategia: str) -> tuple[str, str]:
    """Devuelve (archivo recortado relativo a DATA_DIR, version de osmium)."""
    entrada = f"cache/osm/{REGION}-{fecha:%y%m%d}.osm.pbf"
    salida = f"raw/osm/valle-aburra-{fecha.isoformat()}.osm.pbf"
    OSM_DIR.mkdir(parents=True, exist_ok=True)
    args = ["extract", "-b", bbox, f"--strategy={estrategia}", entrada, "-o", salida, "--overwrite"]

    if shutil.which("osmium"):
        version = subprocess.run(["osmium", "--version"], capture_output=True, text=True, check=True)
        subprocess.run(["osmium", *args], cwd=DATA_DIR, check=True)
        return salida, version.stdout.splitlines()[0]

    if not shutil.which("docker"):
        raise ErrorDatos("Se necesita osmium-tool o Docker para recortar el extracto")
    print(f"osmium no esta instalado: se usa Docker ({DOCKER_IMAGE} + osmium-tool de apt)")
    script = (
        "set -e; apt-get update -qq >/dev/null; "
        "DEBIAN_FRONTEND=noninteractive apt-get install -y -qq osmium-tool >/dev/null; "
        "osmium --version | head -1; "
        "osmium " + " ".join(f"'{a}'" for a in args)
    )
    r = subprocess.run(
        ["docker", "run", "--rm", "-v", f"{DATA_DIR}:/data", "-w", "/data", DOCKER_IMAGE, "bash", "-c", script],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise ErrorDatos(f"osmium fallo en Docker:\n{r.stdout}\n{r.stderr}")
    return salida, r.stdout.splitlines()[0]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--fecha", help="fecha del extracto de Geofabrik (AAAA-MM-DD)")
    p.add_argument("--no-fijar", action="store_true", help="no modificar versions.json")
    p.add_argument("--reemplazar", action="store_true", help="reemplazar una version de OSM ya fijada")
    a = p.parse_args()

    versiones = cargar_versiones()
    osm = versiones["osm"]
    if osm.get("sha256") and not (a.no_fijar or a.reemplazar):
        raise ErrorDatos(
            f"OSM ya esta fijado ({osm['date']}, {osm['path']}). Para comprobar tu copia usa "
            "verificar_versiones.py; para fijar otra version, --reemplazar."
        )

    fecha = resolver_fecha(a.fecha)
    url, md5_fuente = descargar_extracto(fecha)
    print(f"Recortando bbox {osm['bbox']} (estrategia {osm['osmium_strategy']})")
    salida, version_osmium = recortar(fecha, osm["bbox"], osm["osmium_strategy"])
    archivo = DATA_DIR / salida
    huella = sha256(archivo)
    print(f"{archivo.name}: {archivo.stat().st_size / 1e6:.1f} MB, sha256 {huella}, {version_osmium}")

    if a.no_fijar:
        print("--no-fijar: versions.json no se modifico")
        return
    osm.update(
        {
            "source": url,
            "source_md5": md5_fuente,
            "date": fecha.isoformat(),
            "path": ruta_repo(archivo),
            "sha256": huella,
            "osmium_version": version_osmium,
        }
    )
    osm.pop("_nota", None)
    guardar_versiones(versiones)
    print("versions.json actualizado. Sube el archivo a la ubicacion compartida y haz commit de versions.json.")


if __name__ == "__main__":
    ejecutar(main)
