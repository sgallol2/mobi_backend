"""
Escribe la lista de rutas de todos los GTFS de un perfil: codigo, nombre, agencia y de donde sale cada dato.

Junta lo que esta repartido: codigo, nombre y agencia (routes.txt y agency.txt, dentro del zip) con la
clase de los datos (provenance.json: cada registro dice a que entidades aplica).

Salida: ingestion/data/rutas-por-gtfs.csv (se abre en Excel; determinista)

Uso:
  py ingestion\\tools\\routing_data\\inventario_rutas.py [perfil]     (defecto: piloto)
"""

from __future__ import annotations

import csv
import io
import json
import sys
import zipfile

from comun import DATA_DIR, REPO_DIR, ErrorDatos, ejecutar

SALIDA = DATA_DIR / "rutas-por-gtfs.csv"
COLUMNAS = ["gtfs", "route_id", "codigo", "nombre", "agencia", "tipo", "recorrido_y_paradas", "horario_y_frecuencia",
            "tiempo_de_recorrido", "supuestos", "fuente_del_horario"]
TIPOS = {"0": "tranvia", "1": "metro", "2": "tren", "3": "bus", "6": "cable"}
OFICIAL, OBSERVADO, SUPUESTO = "oficial", "observado", "supuesto"


def leer_zip(version: str) -> dict[str, list[dict]]:
    with zipfile.ZipFile(DATA_DIR / "gtfs" / version / "gtfs.zip") as z:
        return {n: list(csv.DictReader(io.TextIOWrapper(z.open(f"{n}.txt"), "utf-8-sig"))) for n in ("agency", "routes", "trips")}


def rutas_de_registro(entidades: list[str], viaje_ruta: dict[str, str]) -> set[str]:
    """Rutas a las que aplica un registro, sea por la ruta, por un viaje o por sus horas."""
    salida = set()
    for e in entidades:
        tipo, _, valor = e.partition(":")
        if tipo == "route":
            salida.add(valor)
        elif tipo == "trip" and valor in viaje_ruta:
            salida.add(viaje_ruta[valor])
        elif tipo == "stop_times" and valor.startswith("route:"):
            salida.add(valor.removeprefix("route:"))
    return salida


def filas_metro(ruta: dict, registros: list[tuple[dict, set]]) -> dict:
    propios = [r["notes"] for r, rutas in registros if r["data_class"] == "ASSUMED" and ruta["route_id"] in rutas]
    return {"recorrido_y_paradas": OFICIAL, "horario_y_frecuencia": OFICIAL, "tiempo_de_recorrido": "corregido" if propios else OFICIAL,
            "supuestos": "; ".join(["calendario extendido a 2027", *(["tiempos corregidos (ver provenance.json)"] if propios else [])]),
            "fuente_del_horario": "GTFS del Metro"}


def filas_alimentadoras(ruta: dict, registros: list[tuple[dict, set]]) -> dict:
    observada = any(r["data_class"] == "OBSERVED" and ruta["route_id"] in rutas for r, rutas in registros)
    clase = OBSERVADO if observada else SUPUESTO
    return {"recorrido_y_paradas": OFICIAL, "horario_y_frecuencia": clase, "tiempo_de_recorrido": clase,
            "supuestos": "fines de semana igual que entre semana" if observada else "operacion completa",
            "fuente_del_horario": "telemetria de marzo de 2026" if observada else "supuesto"}


def filas_buses(ruta: dict, reporte: dict) -> dict:
    s = next(v for k, v in reporte["por_sentido"].items() if k.rsplit("_", 1)[0] == ruta["route_id"])
    velocidad = s.get("velocidad", "supuesta")
    supuestos = {"OBSERVED": ["fines de semana igual que entre semana"], "OFFICIAL": [], "ASSUMED": ["todos los dias igual", "horario y frecuencia"]}[s["operacion"]]
    if "supuesta" in velocidad:
        supuestos = [*supuestos, "12 km/h" if velocidad == "supuesta" else "12 km/h donde no hay medicion"]
    if "provisional" in s.get("acto", ""):
        supuestos = [*supuestos, "correspondencia con el acto provisional"]
    return {"recorrido_y_paradas": OFICIAL,
            "horario_y_frecuencia": {"OBSERVED": OBSERVADO, "OFFICIAL": "oficial (acto legal)", "ASSUMED": SUPUESTO}[s["operacion"]],
            "tiempo_de_recorrido": {"supuesta": SUPUESTO, "observada": OBSERVADO}.get(velocidad, f"estimado: {velocidad}"),
            "supuestos": "; ".join(supuestos),
            "fuente_del_horario": s.get("acto") or ("telemetria de marzo de 2026" if s["operacion"] == "OBSERVED" else "supuesto")}


def main() -> None:
    perfil = json.loads((REPO_DIR / "infra" / "otp" / "perfiles" / f"{sys.argv[1] if len(sys.argv) > 1 else 'piloto'}.json").read_text(encoding="utf-8"))
    filas = []
    for g in perfil["gtfs"]:
        carpeta, datos = DATA_DIR / "gtfs" / g["version"], leer_zip(g["version"])
        prov, rep = (json.loads((carpeta / f"{n}.json").read_text(encoding="utf-8")) for n in ("provenance", "reporte"))
        viaje_ruta = {t["trip_id"]: t["route_id"] for t in datos["trips"]}
        registros = [(r, rutas_de_registro(prov["aplica_a"].get(r["provenance_id"], []), viaje_ruta)) for r in prov["data_provenance"]]
        agencias = {a["agency_id"]: a["agency_name"].replace("_", " ") for a in datos["agency"]}
        for r in datos["routes"]:
            if g["feed_id"] in ("metro", "integrados"):
                clase = filas_metro(r, registros)
            elif g["feed_id"] == "alimentadoras":
                clase = filas_alimentadoras(r, registros)
            elif g["feed_id"] == "buses":
                clase = filas_buses(r, rep)
            else:
                raise ErrorDatos(f"No se como describir el feed {g['feed_id']}")
            filas.append({"gtfs": g["version"], "route_id": r["route_id"], "codigo": r["route_short_name"], "nombre": r["route_long_name"].rstrip("_"),
                          "agencia": agencias[r["agency_id"]], "tipo": TIPOS.get(r["route_type"], r["route_type"]), **clase})
    # utf-8-sig y ';' para que Excel en espanol lo abra bien.
    with SALIDA.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, COLUMNAS, delimiter=";", lineterminator="\n")
        w.writeheader()
        w.writerows(filas)
    print(f"{len(filas)} rutas de {len(perfil['gtfs'])} GTFS -> {SALIDA}")


if __name__ == "__main__":
    ejecutar(main)
