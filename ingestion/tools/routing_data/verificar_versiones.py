"""
Comprueba que los archivos locales del motor de rutas sean exactamente los fijados en
infra/otp/versions.json (OSM, DEM y cada GTFS), comparando el SHA-256.

Lo corre quien recibe los archivos compartidos (p. ej. para la visualizacion de mapas) y
cualquiera antes de construir un grafo o correr una prueba de poc/routing.

Estados: OK, PENDIENTE (aun no fijado en versions.json), FALTA (no esta el archivo),
DIFERENTE (el SHA-256 no coincide). Sale con codigo 1 si hay FALTA o DIFERENTE, y tambien con
PENDIENTE si se pasa --estricto.

Uso:
  py verificar_versiones.py
  py verificar_versiones.py --estricto
"""

from __future__ import annotations

import argparse
import sys

from comun import cargar_versiones, desde_repo, ejecutar, sha256


def estado(entrada: dict) -> tuple[str, str]:
    path = entrada.get("path")
    esperado = entrada.get("sha256")
    if not path or not esperado:
        return "PENDIENTE", "sin fijar en versions.json"
    archivo = desde_repo(path)
    if not archivo.is_file():
        return "FALTA", path
    if sha256(archivo) != esperado:
        return "DIFERENTE", f"{path} (no es la version fijada)"
    return "OK", path


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--estricto", action="store_true", help="fallar tambien si hay entradas pendientes")
    a = p.parse_args()

    v = cargar_versiones()
    print(f"OTP {v['otp']['image']}:{v['otp']['tag']}")
    entradas = [("osm", v["osm"]), ("dem", v["dem"])] + [(f"gtfs {g['id']}", g) for g in v["gtfs"]]
    resultados = []
    for nombre, entrada in entradas:
        e, detalle = estado(entrada)
        resultados.append(e)
        print(f"  {e:<10} {nombre:<20} {detalle}")

    fallos = {"FALTA", "DIFERENTE"} | ({"PENDIENTE"} if a.estricto else set())
    if fallos & set(resultados):
        print("Hay archivos que no coinciden con versions.json: pide los archivos compartidos.")
        sys.exit(1)


if __name__ == "__main__":
    ejecutar(main)
