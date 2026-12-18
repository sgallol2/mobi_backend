"""
Descarga FABDEM V1-2 (Copernicus GLO-30 sin edificios ni arboles; Universidad de Bristol y
Fathom) como DEM candidato y lo registra en versions.json en "dem_candidatos". No reemplaza el DEM
fijado ("dem"): sirve para compararlo (prueba T7 de la PoC).

FABDEM se distribuye en zips de 10 x 10 grados (el del Valle de Aburra pesa ~2 GB). El servidor
acepta peticiones por rangos, asi que se lee el indice del zip y se baja solo la tesela de 1 x 1
grado que hace falta (N06W076, la misma que la de Copernicus).

Licencia: CC BY-NC-SA 4.0 (uso no comercial). Alturas en metros sobre EGM2008, como Copernicus.

Uso:
  py descargar_fabdem.py
"""

from __future__ import annotations

import io
import shutil
import urllib.request
import zipfile
from email.utils import parsedate_to_datetime

from comun import DEM_DIR, USER_AGENT, cabeceras, cargar_versiones, ejecutar, guardar_versiones, ruta_repo, sha256

DATASET = "https://data.bris.ac.uk/datasets/s5hqmjcdj8yo2ibzi9b4ew3sn"
ZIP = "N00W080-N10W070_FABDEM_V1-2.zip"
TESELA = "N06W076_FABDEM_V1-2.tif"
ID = "fabdem-v1-2"


class ArchivoRemoto(io.RawIOBase):
    """Archivo de solo lectura sobre HTTP con Range: zipfile lee solo el indice y un miembro."""

    def __init__(self, url: str, tamano: int):
        self.url, self.tamano, self.pos = url, tamano, 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        self.pos = {0: offset, 1: self.pos + offset, 2: self.tamano + offset}[whence]
        return self.pos

    def readinto(self, b) -> int:
        if self.pos >= self.tamano or not len(b):
            return 0
        fin = min(self.pos + len(b), self.tamano) - 1
        req = urllib.request.Request(self.url, headers={"User-Agent": USER_AGENT, "Range": f"bytes={self.pos}-{fin}"})
        with urllib.request.urlopen(req, timeout=120) as r:
            datos = r.read()
        b[: len(datos)] = datos
        self.pos += len(datos)
        return len(datos)


def main() -> None:
    url = f"{DATASET}/{ZIP}"
    h = cabeceras(url)
    fecha_fuente = parsedate_to_datetime(h["Last-Modified"]).date().isoformat()
    remoto = io.BufferedReader(ArchivoRemoto(url, int(h["Content-Length"])), buffer_size=8 * 1024 * 1024)
    destino = DEM_DIR / TESELA
    parcial = destino.with_name(destino.name + ".part")
    DEM_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(remoto) as z:
        info = z.getinfo(TESELA)
        print(f"{ZIP} ({int(h['Content-Length']) / 1e9:.1f} GB): se baja solo {TESELA} ({info.compress_size / 1e6:.0f} MB)")
        with z.open(info) as origen, parcial.open("wb") as f:
            shutil.copyfileobj(origen, f, 8 * 1024 * 1024)
    parcial.replace(destino)
    huella = sha256(destino)
    print(f"{destino.name}: {destino.stat().st_size / 1e6:.1f} MB, sha256 {huella}, fuente del {fecha_fuente}")

    versiones = cargar_versiones()
    candidatos = [c for c in versiones.get("dem_candidatos", []) if c["id"] != ID]
    candidatos.append({
        "id": ID,
        "product": "FABDEM V1-2 (Copernicus GLO-30 sin edificios ni arboles, geoide EGM2008, metros)",
        "license": "CC BY-NC-SA 4.0",
        "source": f"{url} (miembro {TESELA})",
        "source_last_modified": fecha_fuente,
        "path": ruta_repo(destino),
        "sha256": huella,
    })
    versiones["dem_candidatos"] = candidatos
    guardar_versiones(versiones)
    print("versions.json actualizado (dem_candidatos).")


if __name__ == "__main__":
    ejecutar(main)
