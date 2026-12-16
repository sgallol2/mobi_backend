"""
Rutas, lectura y escritura de versions.json y utilidades de descarga compartidas por los
scripts de routing_data. Solo usa la biblioteca estandar.

versions.json (infra/otp/versions.json) es la fuente unica de versiones del motor de rutas.
Las rutas de archivo que guarda ("path") son relativas a la raiz de mobi_backend.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import urllib.request
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_DIR = HERE.parents[2]  # routing_data -> tools -> ingestion -> mobi_backend
VERSIONS_JSON = REPO_DIR / "infra" / "otp" / "versions.json"

DATA_DIR = REPO_DIR / "ingestion" / "data"
OSM_DIR = DATA_DIR / "raw" / "osm"
DEM_DIR = DATA_DIR / "raw" / "dem"
GTFS_DIR = DATA_DIR / "raw" / "gtfs"
CACHE_OSM_DIR = DATA_DIR / "cache" / "osm"  # extracto completo de Colombia (no versionado)

USER_AGENT = "mobi-routing-data/1.0"


class ErrorDatos(Exception):
    """Error esperado que se informa al usuario sin traza."""


def cargar_versiones() -> dict:
    with VERSIONS_JSON.open(encoding="utf-8") as f:
        return json.load(f)


def guardar_versiones(versiones: dict) -> None:
    texto = json.dumps(versiones, indent=2, ensure_ascii=False) + "\n"
    with VERSIONS_JSON.open("w", encoding="utf-8", newline="\n") as f:
        f.write(texto)


def ruta_repo(path: Path) -> str:
    """Ruta relativa a mobi_backend con '/' (la forma que se guarda en versions.json)."""
    return path.resolve().relative_to(REPO_DIR).as_posix()


def desde_repo(path_relativa: str) -> Path:
    return REPO_DIR / Path(path_relativa)


def hoy() -> str:
    return date.today().isoformat()


def _hash(path: Path, algoritmo: str) -> str:
    h = hashlib.new(algoritmo)
    with path.open("rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


def sha256(path: Path) -> str:
    return _hash(path, "sha256")


def md5(path: Path) -> str:
    return _hash(path, "md5")


def _request(url: str, method: str = "GET") -> urllib.request.Request:
    return urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})


def leer_texto(url: str) -> str:
    with urllib.request.urlopen(_request(url), timeout=60) as r:
        return r.read().decode("utf-8")


def url_final(url: str) -> str:
    """URL despues de seguir las redirecciones (p. ej. *-latest -> archivo con fecha)."""
    with urllib.request.urlopen(_request(url, "HEAD"), timeout=60) as r:
        return r.geturl()


def cabeceras(url: str) -> dict[str, str]:
    with urllib.request.urlopen(_request(url, "HEAD"), timeout=60) as r:
        return dict(r.headers.items())


def descargar(url: str, destino: Path) -> None:
    """Descarga a un archivo .part y lo renombra al terminar, para no dejar archivos a medias."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".part")
    with urllib.request.urlopen(_request(url), timeout=120) as r, parcial.open("wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        leido = 0
        ultimo = -1
        while bloque := r.read(1024 * 1024):
            f.write(bloque)
            leido += len(bloque)
            if total:
                pct = leido * 100 // total
                if pct != ultimo and pct % 5 == 0:
                    print(f"\r  {destino.name}: {pct}% de {total / 1e6:.0f} MB", end="", flush=True)
                    ultimo = pct
    print()
    parcial.replace(destino)


def copiar(origen: Path, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(origen, destino)


def ejecutar(main) -> None:
    try:
        main()
    except ErrorDatos as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
