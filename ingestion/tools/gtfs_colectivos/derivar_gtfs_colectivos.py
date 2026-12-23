"""
Deriva del GTFS comunitario de los buses colectivos de Medellin (ColombiaTransit) un feed para
OTP sin las rutas que ya tenemos con mejor dato.

El feed fuente (ingestion/data/raw/gtfs/, registrado en infra/otp/versions.json) se copia sin
cambiar ninguna fila salvo:

  rutas excluidas     las de excluir_rutas_de.gtfs_id (nuestras alimentadoras), reconocidas por
                      el id de ArcGIS al final del route_id; se quitan con sus viajes, horarios,
                      frecuencias, tarifas y lo que solo ellas usan
  paradas             solo las que usa algun viaje (el fuente trae paradas sin horarios)
  feed_info.txt       version y publicador del derivado

Salidas en ingestion/data/gtfs/<version>/ (gtfs.zip no se versiona: el fuente no tiene licencia):
  gtfs.zip         zip determinista
  provenance.json  registros data_provenance
  reporte.json     que se quito y cuanto queda

Y registra el feed derivado en versions.json.

Uso:
  py derivar_gtfs_colectivos.py config\\colectivos_colombiatransit.json
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import uuid
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "routing_data"))
sys.path.insert(0, str(HERE.parent / "gtfs_metro"))
from comun import DATA_DIR, ErrorDatos, cargar_versiones, desde_repo, ejecutar, guardar_versiones, ruta_repo, sha256  # noqa: E402
from derivar_gtfs_metro import csv_bytes, leer_fuente, tabla, zip_determinista  # noqa: E402

GTFS_DIR = DATA_DIR / "gtfs"
PROV_NS = uuid.UUID("6f1c2a52-6a0e-4c35-9a52-0b6d1f3c0a41")  # el mismo de tools/gtfs_alimentadoras


def prov_id(*partes: object) -> str:
    return str(uuid.uuid5(PROV_NS, "|".join(map(str, partes))))


def rutas_de(gtfs_id: str) -> set[str]:
    entrada = next((g for g in cargar_versiones()["gtfs"] if g["id"] == gtfs_id), None)
    if not entrada:
        raise ErrorDatos(f"{gtfs_id} no esta en versions.json")
    with zipfile.ZipFile(desde_repo(entrada["path"])) as z:
        _, filas = tabla(z.read("routes.txt"))
    return {f["route_id"] for f in filas}


def filtrar(archivos: dict[str, bytes], quitar_rutas: set[str]) -> dict:
    def leer(n):
        return tabla(archivos[n])

    campos, rutas = leer("routes.txt")
    quitadas = [r for r in rutas if r["route_id"] in quitar_rutas]
    rutas = [r for r in rutas if r["route_id"] not in quitar_rutas]
    ids_rutas = {r["route_id"] for r in rutas}
    archivos["routes.txt"] = csv_bytes(campos, rutas)

    campos, viajes = leer("trips.txt")
    viajes = [v for v in viajes if v["route_id"] in ids_rutas]
    ids_viajes = {v["trip_id"] for v in viajes}
    archivos["trips.txt"] = csv_bytes(campos, viajes)

    campos, horarios = leer("stop_times.txt")
    horarios = [h for h in horarios if h["trip_id"] in ids_viajes]
    archivos["stop_times.txt"] = csv_bytes(campos, horarios)
    usadas = {h["stop_id"] for h in horarios}

    campos, paradas = leer("stops.txt")
    padres = {p["parent_station"] for p in paradas if p["stop_id"] in usadas and p.get("parent_station")}
    total_paradas = len(paradas)
    paradas = [p for p in paradas if p["stop_id"] in usadas | padres]
    archivos["stops.txt"] = csv_bytes(campos, paradas)

    servicios = {v["service_id"] for v in viajes}
    trazados = {v["shape_id"] for v in viajes if v.get("shape_id")}
    agencias = {r["agency_id"] for r in rutas}
    for nombre, clave, validos in (("frequencies.txt", "trip_id", ids_viajes),
                                   ("calendar.txt", "service_id", servicios),
                                   ("calendar_dates.txt", "service_id", servicios),
                                   ("shapes.txt", "shape_id", trazados),
                                   ("fare_rules.txt", "route_id", ids_rutas),
                                   ("agency.txt", "agency_id", agencias)):
        if nombre in archivos:
            campos, filas = leer(nombre)
            archivos[nombre] = csv_bytes(campos, [f for f in filas if f[clave] in validos])
    if "fare_attributes.txt" in archivos and "fare_rules.txt" in archivos:
        _, reglas = leer("fare_rules.txt")
        campos, filas = leer("fare_attributes.txt")
        archivos["fare_attributes.txt"] = csv_bytes(campos, [f for f in filas if f["fare_id"] in {r["fare_id"] for r in reglas}])

    con_viajes = {v["route_id"] for v in viajes}
    return {
        "rutas_quitadas": [f"{r['route_id']} ({r['route_short_name']})" for r in quitadas],
        "rutas": len(rutas), "rutas_con_viajes": len(con_viajes), "rutas_sin_viajes": len(rutas) - len(con_viajes),
        "viajes": len(viajes), "paradas": len(paradas), "paradas_sin_horario_quitadas": total_paradas - len(paradas),
        "agencias": len(agencias), "rutas_por_agencia": dict(sorted(Counter(r["agency_id"] for r in rutas).items())),
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("config", type=Path)
    p.add_argument("--no-registrar", action="store_true", help="no modificar versions.json")
    p.add_argument("--reemplazar", action="store_true", help="reemplazar el registro si el SHA-256 cambio")
    a = p.parse_args()

    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    fuente_cfg, excl, feed = cfg["fuente"], cfg["excluir_rutas_de"], cfg["feed"]
    fuente, archivos = leer_fuente(fuente_cfg["gtfs_id"])

    propias = rutas_de(excl["gtfs_id"])
    _, rutas = tabla(archivos["routes.txt"])
    quitar = {r["route_id"] for r in rutas if r["route_id"].rsplit("_", 1)[-1] in propias}
    if len(quitar) != len(propias):
        raise ErrorDatos(f"Se esperaba encontrar {len(propias)} rutas propias en el fuente y hay {len(quitar)}: {sorted(quitar)}")
    resumen = filtrar(archivos, quitar)

    _, info = tabla(archivos["feed_info.txt"])
    version_fuente = info[0].get("feed_version", "")
    info[0].update({"feed_publisher_name": feed["publisher_name"], "feed_publisher_url": feed["publisher_url"],
                    "feed_lang": feed["lang"], "feed_version": feed["version"]})
    archivos["feed_info.txt"] = csv_bytes(list(info[0]), info)

    salida = GTFS_DIR / feed["version"]
    zip_path = salida / "gtfs.zip"
    zip_determinista(zip_path, archivos)
    checksum = sha256(zip_path)

    p_fuente = prov_id(fuente_cfg["source_id"], fuente["sha256"])
    proveniencia = {
        "feed_version": {"feed_id": feed["feed_id"], "version": feed["version"], "checksum_sha256": checksum,
                         "generado_en": datetime.now(timezone.utc).isoformat(timespec="seconds")},
        "data_provenance": [
            {"provenance_id": p_fuente, "source_id": fuente_cfg["source_id"],
             "source_ref": f"{fuente['path']} (sha256 {fuente['sha256']}, feed_version {version_fuente})",
             "data_class": "CURATED", "method": "EXPERT_ESTIMATE", "confidence": "LOW",
             "notes": fuente_cfg["descripcion"]},
        ],
        "aplica_a": {p_fuente: ["feed"]},
    }
    reporte = {
        "fuente": {"gtfs_id": fuente["id"], "path": fuente["path"], "sha256": fuente["sha256"], "feed_version": version_fuente},
        "excluidas_por": excl,
        **resumen,
        "archivos": sorted(archivos),
    }
    for nombre, contenido in (("provenance.json", proveniencia), ("reporte.json", reporte)):
        (salida / nombre).write_text(json.dumps(contenido, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{zip_path}: sha256 {checksum}")
    print(f"{resumen['rutas']} rutas ({resumen['rutas_con_viajes']} con viajes), {resumen['paradas']} paradas; "
          f"quitadas: {', '.join(resumen['rutas_quitadas'])}")

    if a.no_registrar:
        return
    versiones = cargar_versiones()
    actual = next((g for g in versiones["gtfs"] if g["id"] == feed["version"]), None)
    if actual and actual.get("sha256") == checksum:
        print("versions.json ya tiene este feed")
        return
    if actual and not a.reemplazar:
        raise ErrorDatos(f"{feed['version']} ya esta registrado con otro SHA-256. Usa --reemplazar.")
    entrada = {"id": feed["version"], "derived_from": fuente["id"], "path": ruta_repo(zip_path), "sha256": checksum}
    if actual:
        actual.clear()
        actual.update(entrada)
    else:
        versiones["gtfs"].append(entrada)
    guardar_versiones(versiones)
    print("versions.json actualizado")


if __name__ == "__main__":
    ejecutar(main)
