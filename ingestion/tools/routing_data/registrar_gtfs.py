"""
Registra en versions.json un GTFS descargado a mano (p. ej. el del Metro desde TUMI DataHub, que
no tiene descarga automatica).

Copia el zip a ingestion/data/raw/gtfs/<id>-<fecha>.zip, comprueba que tenga los archivos
obligatorios y guarda en versions.json la fuente, la fecha, la ruta y el SHA-256. Si el id ya
existe, lo reemplaza solo con --reemplazar.

Los GTFS que genera el propio repositorio (p. ej. alimentadoras-kml-*, de tools/gtfs_alimentadoras) ya tienen su
entrada en versions.json con la ruta dentro de ingestion/data/gtfs/.

Uso:
  py registrar_gtfs.py metro-tumi C:\\Descargas\\gtfs_metro.zip --fecha 2026-12-16 --fuente "TUMI DataHub"
"""

from __future__ import annotations

import argparse
import zipfile
from datetime import date
from pathlib import Path

from comun import (
    GTFS_DIR,
    ErrorDatos,
    cargar_versiones,
    copiar,
    ejecutar,
    guardar_versiones,
    hoy,
    ruta_repo,
    sha256,
)

OBLIGATORIOS = {"agency.txt", "routes.txt", "trips.txt", "stops.txt", "stop_times.txt"}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("id", help="identificador del feed en versions.json (p. ej. metro-tumi)")
    p.add_argument("archivo", type=Path, help="zip GTFS descargado")
    p.add_argument("--fecha", default=hoy(), help="fecha de descarga (AAAA-MM-DD); por defecto hoy")
    p.add_argument("--fuente", help="origen del feed (portal o URL)")
    p.add_argument("--reemplazar", action="store_true", help="reemplazar un feed ya registrado")
    a = p.parse_args()

    fecha = date.fromisoformat(a.fecha).isoformat()
    if not a.archivo.is_file():
        raise ErrorDatos(f"No existe {a.archivo}")
    try:
        with zipfile.ZipFile(a.archivo) as z:
            nombres = {Path(n).name for n in z.namelist()}
    except zipfile.BadZipFile as e:
        raise ErrorDatos(f"{a.archivo} no es un zip valido") from e
    faltan = OBLIGATORIOS - nombres
    if faltan:
        raise ErrorDatos(f"Al GTFS le faltan archivos obligatorios: {', '.join(sorted(faltan))}")
    if not ({"calendar.txt", "calendar_dates.txt"} & nombres):
        raise ErrorDatos("Al GTFS le falta calendar.txt o calendar_dates.txt")

    versiones = cargar_versiones()
    feeds = versiones["gtfs"]
    actual = next((f for f in feeds if f["id"] == a.id), None)
    if actual and actual.get("sha256") and not a.reemplazar:
        raise ErrorDatos(f"El feed {a.id} ya esta registrado ({actual.get('path')}). Usa --reemplazar.")

    destino = GTFS_DIR / f"{a.id}-{fecha}.zip"
    copiar(a.archivo, destino)
    entrada = {
        "id": a.id,
        "source": a.fuente or (actual or {}).get("source"),
        "date": fecha,
        "path": ruta_repo(destino),
        "sha256": sha256(destino),
    }
    if actual:
        actual.clear()
        actual.update(entrada)
    else:
        feeds.append(entrada)
    guardar_versiones(versiones)
    print(f"{a.id}: {entrada['path']}, sha256 {entrada['sha256']}")
    print("versions.json actualizado. Sube el archivo a la ubicacion compartida y haz commit de versions.json.")


if __name__ == "__main__":
    ejecutar(main)
