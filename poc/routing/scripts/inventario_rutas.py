"""Inventario de las rutas de bus que faltan en la zona piloto: que hay de fuente oficial y que falta.

El GTFS comunitario de ColombiaTransit se usa solo como INDICE (que rutas pasan por la zona y que
acto oficial cita para cada una); ningun recorrido ni frecuencia se toma de el.

Seleccion: rutas con al menos 3 paradas a menos de 400 m de las cinco alimentadoras, al norte de la
latitud 6,265 (barrios, sin el Centro), mas las rutas que conectan con destinos de los 26 viajes.

Entradas: ingestion/data/gtfs/{alimentadoras,colectivos-ct,integrados-2024-ext}-*/gtfs.zip, ingestion/data/raw/metro/ y
          ingestion/data/raw/red/alcaldia-*-mr-*.geojson.
Salida:   poc/routing/viajes/rutas-por-conseguir.csv
Uso (desde mobi_backend): py poc\\routing\\scripts\\inventario_rutas.py
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DATOS = REPO / "ingestion" / "data"
SALIDA = REPO / "poc" / "routing" / "viajes" / "rutas-por-conseguir.csv"
FRANJA_M, LAT_BARRIOS, PARADAS_MIN = 400, 6.265, 3
CONEXION = {"130i", "225i-1", "260i"}
# Conexiones que piden los destinos de los viajes y que ninguna de nuestras fuentes trae
SIN_INDICE = [("Integrada a Envigado", "V10: Parque de Envigado", "Sotrames (publica mapa y frecuencias de El Salado), AMVA o Envigado"), ("Integrada del sur", "V09 y V26: Clinica Las Americas del Sur", "AMVA / Envigado"),
              ("Bus de Bello", "V13: Politecnico sede Bello", "Bello")]
# Rutas del indice con operacion observada en nuestra calibracion (id_indice -> ID_GFLOTA, por nombre)
CALIBRADAS = {"aranjuez_90209": "121265", "aranjuez_90206": "111245"}
# id_ruta con recorrido nuevo en la Res. 202650052363 de 2026, posterior a la capa MR
RECORRIDO_CAMBIADO = {"90202", "90206", "90209"}
KY = 111_320
KX = KY * math.cos(math.radians(6.28))


def leer(z: zipfile.ZipFile, nombre: str):
    return csv.DictReader(io.TextIOWrapper(z.open(nombre), "utf-8-sig"))


def acto(desc: str) -> str:
    """Resolucion y gaceta citadas en route_desc."""
    res = re.search(r"Res\.\s*([\w-]+/\d{4})", desc)
    gac = re.search(r"Gaceta\s*(\d+)", desc)
    return " ".join(x for x in (f"Res. {res[1]}" if res else "", f"(Gaceta {gac[1]})" if gac else "") if x)


def main() -> None:
    ref = defaultdict(list)
    for s in leer(zipfile.ZipFile(DATOS / "gtfs/alimentadoras-2026.12.1/gtfs.zip"), "shapes.txt"):
        la, lo = float(s["shape_pt_lat"]), float(s["shape_pt_lon"])
        if la >= LAT_BARRIOS:
            y, x = la * KY, lo * KX
            ref[(int(y // FRANJA_M), int(x // FRANJA_M))].append((y, x))

    def cerca(la: float, lo: float) -> bool:
        y, x = la * KY, lo * KX
        i, j = int(y // FRANJA_M), int(x // FRANJA_M)
        return any((y - p) ** 2 + (x - q) ** 2 <= FRANJA_M ** 2
                   for u in (-1, 0, 1) for v in (-1, 0, 1) for p, q in ref.get((i + u, j + v), ()))

    ct = zipfile.ZipFile(DATOS / "gtfs/colectivos-ct-2026.12.0/gtfs.zip")
    zona = {s["stop_id"] for s in leer(ct, "stops.txt") if cerca(float(s["stop_lat"]), float(s["stop_lon"]))}
    ruta_de = {t["trip_id"]: t["route_id"] for t in leer(ct, "trips.txt")}
    paradas = defaultdict(set)
    for s in leer(ct, "stop_times.txt"):
        if s["stop_id"] in zona:
            paradas[ruta_de[s["trip_id"]]].add(s["stop_id"])
    agencias = {a["agency_id"]: a["agency_name"] for a in leer(ct, "agency.txt")}

    metro = {}
    for capa in ("rutas", "paradas"):
        fs = json.loads((DATOS / f"raw/metro/alimentadoras-{capa}-2026-12-22.geojson").read_text(encoding="utf-8"))["features"]
        metro[capa] = Counter(f["properties"]["ruta"] for f in fs)

    # Horario oficial de 2024: el GTFS escribe C6011 donde la capa del Metro escribe C6-011
    metro_2024 = {r["route_short_name"].replace("-", "") for r in
                  leer(zipfile.ZipFile(DATOS / "gtfs/integrados-2024-ext-2026.12.0/gtfs.zip"), "routes.txt")}

    # Actos ya extraidos por tools/gtfs_buses_oficiales
    actos = {n: f"maximo legal, {r['acto']}" for n, r in
             json.loads((DATOS / "operacion/resoluciones-2025.json").read_text(encoding="utf-8"))["rutas"].items()}
    provisional = set()
    for a in json.loads((DATOS / "operacion/fichas-transcritas.json").read_text(encoding="utf-8"))["actos"]:
        actos |= {n: f"horario legal, {a['acto']}" for n in a["rutas"]}
        provisional |= {n for n, r in a["rutas"].items() if r["equivalencia"] == "provisional"}

    alcaldia = {}
    for capa in ("rutas", "paraderos"):
        fs = json.loads((DATOS / f"raw/red/alcaldia-{capa}-mr-2026-12-22.geojson").read_text(encoding="utf-8"))["features"]
        alcaldia[capa] = Counter(str(f["properties"]["id_ruta"]) for f in fs)

    filas = []
    for r in leer(ct, "routes.txt"):
        en_zona = len(paradas[r["route_id"]]) >= PARADAS_MIN
        if not en_zona and r["route_short_name"] not in CONEXION:
            continue
        desc, rid = r["route_desc"], r["route_id"]
        n = rid.rsplit("_", 1)[-1]  # id_ruta de la Alcaldia
        f = {"ruta": r["route_short_name"], "nombre": r["route_long_name"], "empresa": agencias.get(r["agency_id"], r["agency_id"]),
             "motivo": "zona piloto" if en_zona else "conexion con destinos", "id_indice": rid}
        if metro["rutas"][rid]:
            f |= {"recorrido": f"TENEMOS: capa del Metro ({metro['rutas'][rid]} itinerarios)", "paradas": f"TENEMOS: capa del Metro ({metro['paradas'][rid]})",
                  "horario_frecuencia": "TENEMOS: GTFS 2024 del Metro (por actualizar)" if rid.replace("-", "") in metro_2024 else "FALTA",
                  "quien": "Solicitud al Metro"}
        elif "_web_" in rid or "sitio web del operador" in desc:
            f |= {"recorrido": "PARCIAL: web de Autopobla", "paradas": "PARCIAL: web de Autopobla",
                  "horario_frecuencia": f"BUSCAR: {acto(desc) or 'sin acto citado'}", "quien": "Permiso de Autopobla; acto en la Gaceta"}
        else:
            esta = alcaldia["rutas"][n] and alcaldia["paraderos"][n]
            f |= {"recorrido": f"TENEMOS: capa MR de la Alcaldia ({alcaldia['rutas'][n]} sentidos)" if esta else "FALTA",
                  "paradas": f"TENEMOS: capa MR de la Alcaldia ({alcaldia['paraderos'][n]})" if esta else "FALTA",
                  "horario_frecuencia": (f"TENEMOS: {actos[n]}" if n in actos else f"BUSCAR: {acto(desc)}" if acto(desc) else "FALTA: sin acto que coincida"),
                  "quien": "" if n in actos else "Gaceta Oficial o ASTREA" if acto(desc) else "Solicitud a la Secretaria"}
        if rid in CALIBRADAS:
            f["horario_frecuencia"] = f"TENEMOS: telemetria de marzo de 2026 (ID_GFLOTA {CALIBRADAS[rid]})"
            f["quien"] = ""
        f["observacion"] = "; ".join(t for t, c in (("correspondencia con el acto provisional", n in provisional or "PROVISIONAL" in desc.upper()),
                                                      ("recorrido anterior al cambio de julio de 2026", n in RECORRIDO_CAMBIADO),
                                                      ("horario supuesto en el indice", "ASUMID" in desc.upper() and n not in actos),
                                                      ("acto de 2015", "/2015" in desc or "de 2015" in actos.get(n, ""))) if c)
        filas.append(f)
    for ruta, motivo, quien in SIN_INDICE:
        filas.append({"ruta": ruta, "nombre": "", "empresa": "", "motivo": motivo, "id_indice": "", "recorrido": "FALTA", "paradas": "FALTA",
                      "horario_frecuencia": "FALTA", "quien": f"Solicitud a {quien}", "observacion": "falta para el destino del viaje; codigo por confirmar con la entidad"})
    filas.sort(key=lambda f: (f["motivo"] != "zona piloto", f["recorrido"], f["ruta"]))
    with SALIDA.open("w", encoding="utf-8", newline="") as h:
        w = csv.DictWriter(h, fieldnames=list(filas[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(filas)
    print(f"{len(filas)} rutas -> {SALIDA.relative_to(REPO)}")
    for k in ("motivo", "recorrido"):
        print(k, dict(Counter(re.sub(r" \(.*", "", f[k]) for f in filas)))
    print("actos por buscar:", dict(Counter(f["horario_frecuencia"][8:] for f in filas if f["horario_frecuencia"].startswith("BUSCAR"))))


if __name__ == "__main__":
    main()
