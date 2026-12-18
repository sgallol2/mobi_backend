"""
Analiza la calidad de los datos del mapa (grupo 1 de la PoC: T7, T9 y la parte de datos de T10)
con el OSM y el DEM fijados en infra/otp/versions.json y el diseno de fixtures/datos-mapa.

  T7   pendientes del DEM frente a las vias de OSM con incline numerico
  T9   cobertura de tactile_paving, traffic_signals:sound y kerb en la zona piloto
  T10  aceras y cruces de OSM en la zona piloto

Salidas:
  resultados/datos-mapa.md                    resumen con el veredicto de cada prueba (versionado)
  resultados/crudo/datos-mapa-t7.json         vias de referencia de T7 (no versionado)

Necesita pyosmium, rasterio, pyproj y shapely. Si no estan, se vuelve a lanzar en Docker con la
imagen de scripts/datos_mapa (Windows bloquea las DLL de pyproj fuera de Docker).

Uso (desde mobi_backend; Docker iniciado):
  py poc\\routing\\scripts\\analizar_datos_mapa.py
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import statistics
import subprocess
import sys
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[3]  # scripts -> routing -> poc -> mobi_backend
ROUTING = REPO_DIR / "poc" / "routing"
DISENO = ROUTING / "fixtures" / "datos-mapa" / "diseno.json"
RESULTADOS = ROUTING / "resultados"
VERSIONS_JSON = REPO_DIR / "infra" / "otp" / "versions.json"
IMAGEN = "mobi-datos-mapa"
INCLINE = re.compile(r"^\s*(-?\d+(?:[.,]\d+)?)\s*(%|°)?\s*$")


# ---------------------------------------------------------------- entorno

def relanzar_en_docker() -> None:
    contexto = ROUTING / "scripts" / "datos_mapa"
    print(f"Sin pyosmium/rasterio/pyproj locales: se usa Docker ({IMAGEN})")
    subprocess.run(["docker", "build", "-q", "-t", IMAGEN, str(contexto)], check=True, stdout=subprocess.DEVNULL)
    r = subprocess.run(["docker", "run", "--rm", "-v", f"{REPO_DIR}:/repo", "-w", "/repo", IMAGEN,
                        "python", "poc/routing/scripts/analizar_datos_mapa.py"],
                       env={**os.environ, "MSYS_NO_PATHCONV": "1"})
    sys.exit(r.returncode)


try:
    import numpy as np
    import osmium
    import rasterio
    from pyproj import Transformer
    from shapely import STRtree
    from shapely.geometry import LineString, Point
    from shapely.ops import unary_union
except ImportError:
    if __name__ == "__main__":
        relanzar_en_docker()
    raise


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def entradas(versiones: dict, diseno: dict) -> tuple[Path, Path, Path]:
    osm = REPO_DIR / versiones["osm"]["path"]
    dem = REPO_DIR / versiones["dem"]["path"]
    gtfs = next(g for g in versiones["gtfs"] if g["id"] == diseno["zona_piloto"]["gtfs"])
    zona = REPO_DIR / gtfs["path"]
    for ruta, esperado in ((osm, versiones["osm"]["sha256"]), (dem, versiones["dem"]["sha256"]), (zona, gtfs["sha256"])):
        if sha256(ruta) != esperado:
            raise SystemExit(f"{ruta.relative_to(REPO_DIR)} no coincide con versions.json")
    return osm, dem, zona


# ---------------------------------------------------------------- lectura de OSM

class Lector(osmium.SimpleHandler):
    """Guarda solo lo que usan T7, T9 y T10, con coordenadas en metros."""

    def __init__(self, a_metros, calles: set[str]):
        super().__init__()
        self.a_metros = a_metros
        self.calles_validas = calles
        self.cruces_nodo = {}       # id -> (x, y, tags)
        self.semaforos = []         # (x, y, tags)
        self.bordillos = set()      # ids de nodos con barrier=kerb o kerb=*
        self.calles = []            # (id, highway, coords, ids, tags)
        self.aceras = []            # (coords, tags)
        self.cruces_via = []        # (coords, ids, tags)
        self.inclinadas = []        # (id, incline, coords, highway)

    def node(self, n):
        t = n.tags
        if not t:
            return
        if t.get("barrier") == "kerb" or "kerb" in t:
            self.bordillos.add(n.id)
        es_cruce = t.get("highway") == "crossing"
        es_semaforo = t.get("highway") == "traffic_signals" or t.get("crossing") == "traffic_signals"
        if es_cruce or es_semaforo:
            x, y = self.a_metros(n.location.lon, n.location.lat)
            tags = {k: t[k] for k in ("tactile_paving", "traffic_signals:sound", "kerb", "crossing", "highway") if k in t}
            if es_cruce:
                self.cruces_nodo[n.id] = (x, y, tags)
            if es_semaforo:
                self.semaforos.append((x, y, tags))

    def way(self, w):
        t = w.tags
        hw = t.get("highway")
        if hw is None:
            return
        try:
            lon = [n.lon for n in w.nodes]
            lat = [n.lat for n in w.nodes]
        except osmium.InvalidLocationError:
            return
        if len(lon) < 2:
            return
        xs, ys = self.a_metros(lon, lat)
        coords = list(zip(xs, ys))
        ids = [n.ref for n in w.nodes]
        if hw in self.calles_validas:
            self.calles.append((w.id, hw, coords, ids, {"sidewalk": any(k.k.startswith("sidewalk") for k in t),
                                                        "puente": "bridge" in t or "tunnel" in t}))
        if t.get("footway") == "sidewalk":
            self.aceras.append((coords, {k: t[k] for k in ("width", "surface", "smoothness") if k in t}))
        if t.get("footway") == "crossing":
            self.cruces_via.append((coords, ids, {k: t[k] for k in ("tactile_paving", "traffic_signals:sound", "crossing") if k in t}))
        if "incline" in t and "bridge" not in t and "tunnel" not in t:
            self.inclinadas.append((w.id, t["incline"], coords, (lon, lat), hw))


# ---------------------------------------------------------------- T7

def pendiente_tag(valor: str) -> float | None:
    m = INCLINE.match(valor)
    if not m:
        return None
    v = float(m.group(1).replace(",", "."))
    if m.group(2) == "°":
        v = math.tan(math.radians(v)) * 100
    return v if abs(v) <= 100 else None


class Dem:
    def __init__(self, ruta: Path):
        with rasterio.open(ruta) as ds:
            self.z = ds.read(1).astype("float64")
            self.inv = ~ds.transform
            self.nodata = ds.nodata

    def elevacion(self, lon: float, lat: float) -> float | None:
        c, f = self.inv * (lon, lat)
        c, f = c - 0.5, f - 0.5  # centros de celda
        c0, f0 = math.floor(c), math.floor(f)
        if not (0 <= c0 < self.z.shape[1] - 1 and 0 <= f0 < self.z.shape[0] - 1):
            return None
        q = self.z[f0:f0 + 2, c0:c0 + 2]
        if self.nodata is not None and (q == self.nodata).any():
            return None
        dc, df = c - c0, f - f0
        return float(q[0, 0] * (1 - dc) * (1 - df) + q[0, 1] * dc * (1 - df) + q[1, 0] * (1 - dc) * df + q[1, 1] * dc * df)


def t7(lector: Lector, dem: Dem, zona, d: dict) -> dict:
    cfg = d["t7"]
    muestra = []
    for wid, valor, coords, (lon, lat), hw in lector.inclinadas:
        tag = pendiente_tag(valor)
        if tag is None:
            continue
        largo = LineString(coords).length
        if largo < cfg["longitud_min_m"]:
            continue
        z0, z1 = dem.elevacion(lon[0], lat[0]), dem.elevacion(lon[-1], lat[-1])
        if z0 is None or z1 is None:
            continue
        muestra.append({"way": wid, "highway": hw, "incline": valor, "tag_pct": round(tag, 1),
                        "dem_pct": round((z1 - z0) / largo * 100, 1), "largo_m": round(largo)})
    crit = cfg["criterio"]
    u = crit["umbral_clasificacion_pct"]
    res = {"muestra": muestra, "n": len(muestra)}
    if muestra:
        errores = [abs(abs(m["dem_pct"]) - abs(m["tag_pct"])) for m in muestra]
        con_signo = [m for m in muestra if m["tag_pct"] != 0 and m["dem_pct"] != 0]
        res.update({
            "error_mediano_pp": round(statistics.median(errores), 1),
            "error_p90_pp": round(sorted(errores)[int(0.9 * (len(errores) - 1))], 1),
            "acuerdo_clasificacion": round(sum((abs(m["dem_pct"]) > u) == (abs(m["tag_pct"]) > u) for m in muestra) / len(muestra), 2),
            "acuerdo_signo": round(sum((m["dem_pct"] > 0) == (m["tag_pct"] > 0) for m in con_signo) / len(con_signo), 2) if con_signo else None,
            "n_tag_sobre_umbral": sum(abs(m["tag_pct"]) > u for m in muestra),
            # Para leer la calidad de la referencia (no entran en el veredicto)
            "n_planas": sum(m["tag_pct"] == 0 for m in muestra),
            "dem_mediano_planas": round(statistics.median([abs(m["dem_pct"]) for m in muestra if m["tag_pct"] == 0] or [0]), 1),
            "error_mediano_no_planas_pp": round(statistics.median([abs(abs(m["dem_pct"]) - abs(m["tag_pct"])) for m in muestra if m["tag_pct"] != 0] or [0]), 1),
            "n_con_signo_negativo": sum(m["tag_pct"] < 0 for m in muestra),
        })
    if len(muestra) < cfg["muestra_min"]:
        res["veredicto"] = "no concluyente"
    elif res["error_mediano_pp"] <= crit["error_absoluto_mediano_max_pp"] and res["acuerdo_clasificacion"] >= crit["acuerdo_clasificacion_min"]:
        res["veredicto"] = "aceptable"
    else:
        res["veredicto"] = "pobre"

    # Observado: pendiente de las calles de la zona piloto en tramos de al menos longitud_min_m
    a_grados = Transformer.from_crs(d["crs_metrico"], "EPSG:4326", always_xy=True)
    por_umbral = defaultdict(float)
    total = 0.0
    for _, _, coords, _, tags in lector.calles:
        if tags["puente"]:
            continue
        tramo = [coords[0]]
        for p in coords[1:]:
            tramo.append(p)
            largo = LineString(tramo).length
            if largo < cfg["longitud_min_m"]:
                continue
            medio = LineString(tramo).interpolate(0.5, normalized=True)
            if zona.contains(medio):
                (lo0, la0), (lo1, la1) = a_grados.transform(*tramo[0]), a_grados.transform(*tramo[-1])
                z0, z1 = dem.elevacion(lo0, la0), dem.elevacion(lo1, la1)
                if z0 is not None and z1 is not None:
                    pend = abs(z1 - z0) / largo * 100
                    total += largo
                    for lim in (5, 8.3, 25):
                        if pend > lim:
                            por_umbral[lim] += largo
            tramo = [p]
    res["calles_km"] = round(total / 1000, 1)
    res["fraccion_sobre"] = {lim: round(por_umbral[lim] / total, 3) if total else None for lim in (5, 8.3, 25)}
    return res


# ---------------------------------------------------------------- T9 y T10

def fraccion(si: float, total: float) -> float | None:
    return round(si / total, 3) if total else None


def t9(lector: Lector, dentro) -> dict:
    nodos_en_vias = {i for _, ids, _ in lector.cruces_via for i in ids}
    tactil = bordillo = n = 0
    for coords, ids, tags in lector.cruces_via:
        if not dentro(LineString(coords).interpolate(0.5, normalized=True)):
            continue
        n += 1
        nodos = [lector.cruces_nodo[i][2] for i in ids if i in lector.cruces_nodo]
        tactil += "tactile_paving" in tags or any("tactile_paving" in t for t in nodos)
        bordillo += ids[0] in lector.bordillos or ids[-1] in lector.bordillos or any("kerb" in t for t in nodos)
    for i, (x, y, tags) in lector.cruces_nodo.items():
        if i in nodos_en_vias or not dentro(Point(x, y)):
            continue
        n += 1
        tactil += "tactile_paving" in tags
        bordillo += "kerb" in tags
    semaforos = [t for x, y, t in lector.semaforos if dentro(Point(x, y))]
    semaforos += [t for c, _, t in lector.cruces_via if t.get("crossing") == "traffic_signals" and dentro(LineString(c).interpolate(0.5, normalized=True))]
    sonido = sum("traffic_signals:sound" in t for t in semaforos)
    return {"cruces": n, "semaforos": len(semaforos),
            "tactile_paving": fraccion(tactil, n), "traffic_signals:sound": fraccion(sonido, len(semaforos)),
            "kerb": fraccion(bordillo, n)}


def t10(lector: Lector, dentro, zona, d: dict) -> dict:
    cfg = d["t10"]
    aceras = [LineString(c) for c, _ in lector.aceras]
    arbol_aceras = STRtree(aceras)
    con_info = total = 0.0
    for _, _, coords, _, tags in lector.calles:
        linea = LineString(coords)
        if zona is not None:
            if not zona.intersects(linea):
                continue
            linea = zona.intersection(linea)
        largo = linea.length
        if largo == 0:
            continue
        total += largo
        if tags["sidewalk"]:
            con_info += largo
            continue
        franja = linea.buffer(cfg["distancia_acera_m"])
        cerca = arbol_aceras.query(franja, predicate="intersects")
        if len(cerca) and unary_union([aceras[i] for i in cerca]).intersection(franja).length >= 0.5 * largo:
            con_info += largo
    atributos = [t for c, t in lector.aceras if dentro(LineString(c).interpolate(0.5, normalized=True))]

    principales = set(d["calles_principales"])
    vias_por_nodo = defaultdict(set)
    principal = set()
    punto = {}
    for wid, hw, coords, ids, _ in lector.calles:
        for i, c in zip(ids, coords):
            vias_por_nodo[i].add(wid)
            punto[i] = c
            if hw in principales:
                principal.add(i)
    cruces = [Point(x, y) for x, y, _ in lector.cruces_nodo.values()] + [LineString(c) for c, _, _ in lector.cruces_via]
    arbol_cruces = STRtree(cruces)
    inter = con_cruce = 0
    for i, vias in vias_por_nodo.items():
        if len(vias) < 2 or i not in principal or not dentro(Point(punto[i])):
            continue
        inter += 1
        con_cruce += len(arbol_cruces.query(Point(punto[i]), predicate="dwithin", distance=cfg["distancia_cruce_m"])) > 0
    return {"calles_km": round(total / 1000, 1), "aceras": fraccion(con_info, total),
            "aceras_aparte": len(atributos),
            "atributos_acera": {k: fraccion(sum(k in t for t in atributos), len(atributos)) for k in ("width", "surface", "smoothness")},
            "intersecciones_principales": inter, "cruces": fraccion(con_cruce, inter)}


# ---------------------------------------------------------------- informe

def pct(v) -> str:
    return "sin datos" if v is None else f"{v * 100:.0f} %"


def veredicto_cobertura(v, minimo) -> str:
    return "sin datos" if v is None else ("**aceptable**" if v >= minimo else "**baja**")


def escribir_informe(d, versiones, r7, r9z, r9v, r10z, r10v, km_zona) -> Path:
    c7 = d["t7"]["criterio"]
    l = [
        "# Resultado del grupo 1: calidad de datos del mapa (T7, T9, T10 datos)",
        "",
        "Generado por `scripts/analizar_datos_mapa.py`; no editar a mano. Diseno, metricas y umbrales en",
        "[fixtures/datos-mapa](../fixtures/datos-mapa/README.md).",
        "",
        f"- Corrida: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC",
        f"- OSM: {versiones['osm']['date']} (`{versiones['osm']['sha256'][:12]}`); DEM: `{versiones['dem']['tile']}`",
        f"- Zona piloto: franja de {d['zona_piloto']['franja_m']} m alrededor de los recorridos de `{d['zona_piloto']['gtfs']}` ({km_zona} km2)",
        "",
        "## T7: pendientes con el DEM",
        "",
        f"Referencia: {r7['n']} vias de OSM con `incline` numerico de al menos {d['t7']['longitud_min_m']} m (todo el extracto, sin puentes ni tuneles).",
        "",
    ]
    if r7["n"]:
        l += ["| Metrica | Valor | Criterio |", "|---|---|---|",
              f"| Mediana del error absoluto | {r7['error_mediano_pp']} pp | <= {c7['error_absoluto_mediano_max_pp']} pp |",
              f"| Percentil 90 del error | {r7['error_p90_pp']} pp | |",
              f"| Mismo lado de {c7['umbral_clasificacion_pct']} % | {pct(r7['acuerdo_clasificacion'])} | >= {pct(c7['acuerdo_clasificacion_min'])} |",
              f"| Mismo sentido (subida o bajada) | {pct(r7['acuerdo_signo'])} | No interpretable: solo {r7['n_con_signo_negativo']} etiquetas traen signo negativo |",
              f"| Vias de referencia por encima de {c7['umbral_clasificacion_pct']} % en OSM | {r7['n_tag_sobre_umbral']} | |",
              "", "Calidad de la referencia (no entra en el veredicto):", "",
              f"- {r7['n_planas']} vias tienen `incline=0`; en ellas el DEM da una pendiente mediana de {r7['dem_mediano_planas']} %.",
              f"- En las demas el error mediano es {r7['error_mediano_no_planas_pp']} pp, pero sus valores son estimaciones redondas (20 %, 30 %).", ""]
    l += [f"**Veredicto: {r7['veredicto']}.**", "",
          f"Observado: en la zona piloto ({r7['calles_km']} km de calles en tramos de al menos {d['t7']['longitud_min_m']} m), el DEM da "
          + ", ".join(f"{pct(v)} de la longitud por encima de {k} %" for k, v in r7["fraccion_sobre"].items()) + ".", ""]

    m9 = d["t9"]["criterio"]["cobertura_min"]
    l += ["## T9: etiquetas de accesibilidad visual", "",
          f"| Etiqueta | Zona piloto | Valle de Aburra | Veredicto (zona, minimo {pct(m9)}) |", "|---|---|---|---|"]
    for k, base in (("tactile_paving", "cruces"), ("traffic_signals:sound", "semaforos"), ("kerb", "cruces")):
        l.append(f"| `{k}` | {pct(r9z[k])} de {r9z[base]} {base} | {pct(r9v[k])} de {r9v[base]} {base} | {veredicto_cobertura(r9z[k], m9)} |")
    l += ["", "La cobertura mide si la etiqueta existe, no si es correcta (eso necesita la muestra de campo).", ""]

    m10 = d["t10"]["criterio"]["cobertura_min"]
    l += ["## T10 (datos): aceras y cruces", "",
          f"| Metrica | Zona piloto | Valle de Aburra | Veredicto (zona, minimo {pct(m10)}) |", "|---|---|---|---|",
          f"| Longitud de calles con informacion de acera | {pct(r10z['aceras'])} de {r10z['calles_km']} km | {pct(r10v['aceras'])} de {r10v['calles_km']} km | {veredicto_cobertura(r10z['aceras'], m10)} |",
          f"| Intersecciones con calle principal y cruce a <= {d['t10']['distancia_cruce_m']} m | {pct(r10z['cruces'])} de {r10z['intersecciones_principales']} | {pct(r10v['cruces'])} de {r10v['intersecciones_principales']} | {veredicto_cobertura(r10z['cruces'], m10)} |",
          "", f"Aceras mapeadas aparte en la zona: {r10z['aceras_aparte']}; con "
          + ", ".join(f"`{k}` {pct(v)}" for k, v in r10z["atributos_acera"].items()) + ".", ""]
    salida = RESULTADOS / "datos-mapa.md"
    salida.write_text("\n".join(l), encoding="utf-8", newline="\n")
    return salida


# ---------------------------------------------------------------- main

def main() -> None:
    sys.stdout.reconfigure(line_buffering=True)
    d = json.loads(DISENO.read_text(encoding="utf-8"))
    versiones = json.loads(VERSIONS_JSON.read_text(encoding="utf-8"))
    osm, dem_ruta, gtfs = entradas(versiones, d)
    a_metros = Transformer.from_crs("EPSG:4326", d["crs_metrico"], always_xy=True).transform

    with zipfile.ZipFile(gtfs) as z:
        filas = list(csv.DictReader(io.TextIOWrapper(z.open("shapes.txt"), encoding="utf-8-sig")))
    recorridos = defaultdict(list)
    for f in sorted(filas, key=lambda f: (f["shape_id"], int(f["shape_pt_sequence"]))):
        recorridos[f["shape_id"]].append(a_metros(float(f["shape_pt_lon"]), float(f["shape_pt_lat"])))
    zona = unary_union([LineString(c) for c in recorridos.values()]).buffer(d["zona_piloto"]["franja_m"])
    km_zona = round(zona.area / 1e6, 1)
    print(f"Zona piloto: {len(recorridos)} recorridos, {km_zona} km2")

    print("Leyendo OSM...")
    lector = Lector(a_metros, set(d["calles"]))
    lector.apply_file(str(osm), locations=True)
    print(f"  {len(lector.calles)} calles, {len(lector.aceras)} aceras, {len(lector.cruces_nodo)} nodos de cruce, "
          f"{len(lector.cruces_via)} vias de cruce, {len(lector.inclinadas)} vias con incline")

    print("T7...")
    r7 = t7(lector, Dem(dem_ruta), zona, d)
    print("T9 y T10...")
    en_zona = zona.contains
    todo = lambda _g: True
    r9z, r9v = t9(lector, en_zona), t9(lector, todo)
    r10z, r10v = t10(lector, en_zona, zona, d), t10(lector, todo, None, d)

    (RESULTADOS / "crudo").mkdir(parents=True, exist_ok=True)
    (RESULTADOS / "crudo" / "datos-mapa-t7.json").write_text(
        json.dumps(r7["muestra"], indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    informe = escribir_informe(d, versiones, r7, r9z, r9v, r10z, r10v, km_zona)
    print(f"\nInforme: {informe.relative_to(REPO_DIR)}")
    print(f"  T7: {r7['veredicto']} (n={r7['n']}, error mediano {r7.get('error_mediano_pp')} pp, "
          f"acuerdo {r7.get('acuerdo_clasificacion')})")
    print(f"  T9 zona: " + ", ".join(f"{k} {pct(r9z[k])}" for k in ("tactile_paving", "traffic_signals:sound", "kerb")))
    print(f"  T10 zona: aceras {pct(r10z['aceras'])}, cruces {pct(r10z['cruces'])}")


if __name__ == "__main__":
    main()
