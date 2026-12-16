"""
Fija la version del modelo de elevacion (DEM) del motor de rutas.

Descarga la tesela de versions.json (Copernicus GLO-30 por defecto) del bucket publico
s3://copernicus-dem-30m por HTTPS (no requiere cuenta de AWS) a ingestion/data/raw/dem/ y registra
en versions.json la URL, la ruta, el SHA-256 y la fecha de la fuente (Last-Modified).

GLO-30 cubre teselas de 1 x 1 grado; el Valle de Aburra cae en N06 W076. Las alturas son
ortometricas (geoide EGM2008) en metros: en build-config.json de OTP se dejan
elevationUnitMultiplier = 1.0 e includeEllipsoidToGeoidDifference = false.

Uso:
  py descargar_dem.py
  py descargar_dem.py --no-fijar
"""

from __future__ import annotations

import argparse
from email.utils import parsedate_to_datetime

from comun import (
    DEM_DIR,
    ErrorDatos,
    cabeceras,
    cargar_versiones,
    descargar,
    ejecutar,
    guardar_versiones,
    ruta_repo,
    sha256,
)

BUCKET_HTTPS = "https://copernicus-dem-30m.s3.amazonaws.com"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--no-fijar", action="store_true", help="no modificar versions.json")
    p.add_argument("--reemplazar", action="store_true", help="reemplazar un DEM ya fijado")
    a = p.parse_args()

    versiones = cargar_versiones()
    dem = versiones["dem"]
    if dem.get("sha256") and not (a.no_fijar or a.reemplazar):
        raise ErrorDatos(
            f"El DEM ya esta fijado ({dem['path']}). Para comprobar tu copia usa "
            "verificar_versiones.py; para fijar otro, --reemplazar."
        )

    tesela = dem["tile"]
    url = f"{BUCKET_HTTPS}/{tesela}/{tesela}.tif"
    fecha_fuente = parsedate_to_datetime(cabeceras(url)["Last-Modified"]).date().isoformat()
    destino = DEM_DIR / f"{tesela}.tif"
    print(f"Descargando {url}")
    descargar(url, destino)
    huella = sha256(destino)
    print(f"{destino.name}: {destino.stat().st_size / 1e6:.1f} MB, sha256 {huella}, fuente del {fecha_fuente}")

    if a.no_fijar:
        print("--no-fijar: versions.json no se modifico")
        return
    dem.update(
        {
            "source": url,
            "source_last_modified": fecha_fuente,
            "path": ruta_repo(destino),
            "sha256": huella,
        }
    )
    guardar_versiones(versiones)
    print("versions.json actualizado. Sube el archivo a la ubicacion compartida y haz commit de versions.json.")


if __name__ == "__main__":
    ejecutar(main)
