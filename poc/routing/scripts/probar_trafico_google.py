"""
T11, parte de trafico: comprueba si Google Routes tiene datos de trafico en las vias de la zona piloto.

Toma un tramo de cada alimentadora (del 10 al 40 % de su recorrido, con puntos intermedios para que Google
siga las mismas calles) y la autopista como control. Por via hace 3 consultas en carro: ahora (con el estado
del trafico por tramo), un miercoles 17:30 y el mismo dia 10:30. Son 18 consultas; 12 de la tarifa Pro y 6 de
la Enterprise (5.000 y 1.000 gratis al mes).

Los terminos de Google no permiten guardar sus tiempos: el informe solo dice si hay datos y si cambian con la
hora. Requiere GOOGLE_ROUTES_API_KEY en .env.

  py poc\\routing\\scripts\\probar_trafico_google.py [--ver]     # --ver muestra los datos en pantalla, sin guardarlos
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from evaluar_viajes import FECHA, GOOGLE_URL, REPO_DIR, RESULTADOS, ZONA, leer_clave

GTFS = REPO_DIR / "ingestion" / "data" / "gtfs" / "alimentadoras-2026.12.1" / "gtfs.zip"
AUTOPISTA = ("Autopista (control)", [(6.27770, -75.56970), (6.19360, -75.58170)], None)
MOMENTOS = {"ahora": None, "pico": f"{FECHA}T17:30:00{ZONA}", "valle": f"{FECHA}T10:30:00{ZONA}"}
CAMBIO = 1.10  # diferencias menores no le sirven a un usuario
CAMPOS = "routes.duration,routes.staticDuration,routes.distanceMeters,fallbackInfo"


def metros(a, b) -> float:
    return math.hypot((a[0] - b[0]) * 110_600, (a[1] - b[1]) * 110_700)


def tramos() -> list[tuple]:
    z = zipfile.ZipFile(GTFS)
    leer = lambda n: csv.DictReader(io.TextIOWrapper(z.open(n), "utf-8-sig"))
    nombres = {r["route_id"]: r["route_short_name"] for r in leer("routes.txt")}
    formas: dict[str, list] = {}
    for f in leer("shapes.txt"):
        formas.setdefault(f["shape_id"], []).append((int(f["shape_pt_sequence"]), float(f["shape_pt_lat"]), float(f["shape_pt_lon"])))
    sale = []
    for forma, puntos in sorted(formas.items()):
        pts = [p[1:] for p in sorted(puntos)]
        acum = [0.0]
        for a, b in zip(pts, pts[1:]):
            acum.append(acum[-1] + metros(a, b))
        en = lambda f: next(p for p, d in zip(pts, acum) if d >= f * acum[-1])
        sale.append((f"Alimentadora {nombres[forma.split('_')[0]]}", [en(.10 + .05 * i) for i in range(7)], .30 * acum[-1]))
    return sale + [AUTOPISTA]


def consultar(clave: str, puntos: list, momento: str) -> dict:
    lugar = lambda p: {"location": {"latLng": {"latitude": p[0], "longitude": p[1]}}}
    salida = MOMENTOS[momento] or (datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cuerpo = {"origin": lugar(puntos[0]), "destination": lugar(puntos[-1]), "travelMode": "DRIVE",
              "intermediates": [{**lugar(p), "via": True} for p in puntos[1:-1]],
              "routingPreference": "TRAFFIC_AWARE_OPTIMAL", "departureTime": salida}
    campos = CAMPOS
    if momento == "ahora":
        cuerpo["extraComputations"] = ["TRAFFIC_ON_POLYLINE"]
        campos += ",routes.travelAdvisory.speedReadingIntervals"
    req = urllib.request.Request(GOOGLE_URL, json.dumps(cuerpo).encode(), {
        "Content-Type": "application/json", "X-Goog-Api-Key": clave, "X-Goog-FieldMask": campos})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        err = json.load(e).get("error", {})
        raise SystemExit(f"Google respondio HTTP {e.code} {err.get('status')}: {err.get('message', '')[:200]}")
    if not d.get("routes"):
        return {"ruta": False}
    r = d["routes"][0]
    seg = lambda k: int(r[k].rstrip("s"))
    return {"ruta": True, "con": seg("duration"), "sin": seg("staticDuration"), "m": r["distanceMeters"], "sustituto": bool(d.get("fallbackInfo")),
            "intervalos": [x.get("speed") for x in r.get("travelAdvisory", {}).get("speedReadingIntervals", [])]}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ver", action="store_true")
    a = p.parse_args()
    clave = leer_clave() or sys.exit("Falta GOOGLE_ROUTES_API_KEY en .env")
    vias = tramos()
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda t: consultar(clave, t[0][1], t[1]), [(v, m) for v in vias for m in MOMENTOS]))
    si = lambda b: "si" if b else "no"
    ahora = datetime.now(timezone(timedelta(hours=-5)))
    L = ["# T11: trafico de Google en la zona piloto", "",
         f"Generado por `scripts/probar_trafico_google.py` el {ahora:%Y-%m-%d} a las {ahora:%H:%M}. Por los terminos de Google solo se guarda si hay",
         "datos, no los tiempos.", "",
         "| Via | Sigue el mismo recorrido | Estado del trafico por tramo, ahora | Ahora, mas de 10 % sobre lo normal | Prevision: pico mas de 10 % sobre valle | Respuesta sustituta |",
         "|---|---|---|---|---|---|"]
    for i, (nombre, puntos, largo) in enumerate(vias):
        r = dict(zip(MOMENTOS, res[i * 3:i * 3 + 3]))
        if a.ver:
            print(nombre, f"{largo or 0:.0f} m", r)
        if not all(x["ruta"] for x in r.values()):
            L.append(f"| {nombre} | sin ruta | | | | |")
            continue
        sigue = "no aplica" if largo is None else si(abs(r["ahora"]["m"] / largo - 1) <= .15)
        L.append(f"| {nombre} | {sigue} | {si(r['ahora']['intervalos'])} | {si(r['ahora']['con'] > CAMBIO * r['ahora']['sin'])} | "
                 f"{si(r['pico']['con'] > CAMBIO * r['valle']['con'])} | {si(any(x['sustituto'] for x in r.values()))} |")
    (RESULTADOS / "trafico-google.md").write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(L))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
