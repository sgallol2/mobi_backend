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


def entradas(versiones: dict, diseno: dict) -> tuple[Path, list[tuple[str, Path]], Path]:
    """OSM, los DEM a comparar (el fijado primero, luego dem_candidatos) y el GTFS de la zona."""
    osm = REPO_DIR / versiones["osm"]["path"]
    dems = [("copernicus (fijado)", versiones["dem"])] + [(c["id"], c) for c in versiones.get("dem_candidatos", [])]
    gtfs = next(g for g in versiones["gtfs"] if g["id"] == diseno["zona_piloto"]["gtfs"])
    zona = REPO_DIR / gtfs["path"]
    for ruta, esperado in [(osm, versiones["osm"]["sha256"]), (zona, gtfs["sha256"])] + [(REPO_DIR / v["path"], v["sha256"]) for _, v in dems]:
        if sha256(ruta) != esperado:
            raise SystemExit(f"{ruta.relative_to(REPO_DIR)} no coincide con versions.json")
    return osm, [(n, REPO_DIR / v["path"]) for n, v in dems], zona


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
                                                        "puente": "bridge" in t or "tunnel" in t,
                                                        "nombre": t.get("name", "")}))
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
    tramos = []  # (largo, pendiente o None), en el mismo orden para todos los DEM
    for wid, hw, coords, _, tags in lector.calles:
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
                tramos.append((largo, None if z0 is None or z1 is None else abs(z1 - z0) / largo * 100,
                               {"way": wid, "highway": hw, "nombre": tags["nombre"],
                                "inicio": (round(lo0, 6), round(la0, 6)), "fin": (round(lo1, 6), round(la1, 6))}))
                if z0 is not None and z1 is not None:
                    pend = abs(z1 - z0) / largo * 100
                    total += largo
                    for lim in (5, 8.3, 25):
                        if pend > lim:
                            por_umbral[lim] += largo
            tramo = [p]
    res["calles_km"] = round(total / 1000, 1)
    res["fraccion_sobre"] = {lim: round(por_umbral[lim] / total, 3) if total else None for lim in (5, 8.3, 25)}
    res["tramos"] = tramos
    return res


def comparar_dem(r7: dict, d: dict) -> dict:
    """Compara cada candidato con el DEM fijado (el primero) segun t7.comparacion_dem."""
    cfg = d["t7"]["comparacion_dem"]["criterio"]
    u = d["t7"]["criterio"]["umbral_clasificacion_pct"]
    base_nombre, base = next(iter(r7.items()))
    salida = {}
    for nombre, r in list(r7.items())[1:]:
        cambio = total = 0.0
        difs = []
        for (largo, a, _), (_, b, _) in zip(base["tramos"], r["tramos"]):
            if a is None or b is None:
                continue
            total += largo
            cambio += largo * ((a > u) != (b > u))
            difs.append(abs(a - b))
        mejora_error = base["error_mediano_pp"] - r["error_mediano_pp"]
        mejora_planas = base["dem_mediano_planas"] - r["dem_mediano_planas"]
        baja_clasif = base["acuerdo_clasificacion"] - r["acuerdo_clasificacion"]
        cambio_clase = round(cambio / total, 3) if total else None
        mejora = (mejora_error >= cfg["mejora_min_pp"] or mejora_planas >= cfg["mejora_min_pp"]) and baja_clasif <= cfg["empeora_clasificacion_max"]
        if cambio_clase is not None and cambio_clase < cfg["cambio_clase_min"]:
            veredicto = f"se queda {base_nombre}: la eleccion del DEM casi no cambia las rutas"
        elif mejora:
            veredicto = f"{nombre} reemplaza a {base_nombre}"
        else:
            veredicto = f"se queda {base_nombre}: {nombre} no mejora lo suficiente"
        salida[nombre] = {"mejora_error_pp": round(mejora_error, 1), "mejora_planas_pp": round(mejora_planas, 1),
                          "baja_clasificacion": round(baja_clasif, 2), "cambio_clase": cambio_clase,
                          "diferencia_mediana_pp": round(statistics.median(difs), 1) if difs else None,
                          "veredicto": veredicto}
    return salida


def muestra_campo(r7s: dict, d: dict) -> list[dict]:
    """Elige los tramos a medir en campo (t7.muestra_campo) y escribe muestra-campo.csv y .geojson.

    Prioriza los tramos donde los dos DEM quedan a lados distintos de 8,3 %, con la mayor
    diferencia, separados entre si; agrega controles donde los dos coinciden (planos y empinados)."""
    cfg = d["t7"]["muestra_campo"]
    u = d["t7"]["criterio"]["umbral_clasificacion_pct"]
    (n_a, ra), (n_b, rb) = list(r7s.items())[:2]
    a_metros = Transformer.from_crs("EPSG:4326", d["crs_metrico"], always_xy=True).transform
    candidatos = []
    for (largo, a, meta), (_, b, _) in zip(ra["tramos"], rb["tramos"]):
        if a is None or b is None or largo < cfg["largo_min_m"] or meta["highway"] not in cfg["highway"]:
            continue
        medio = a_metros((meta["inicio"][0] + meta["fin"][0]) / 2, (meta["inicio"][1] + meta["fin"][1]) / 2)
        candidatos.append({"a": a, "b": b, "largo": largo, "meta": meta, "xy": medio})

    elegidos: list[dict] = []

    def tomar(grupo: str, filtro, orden, n: int) -> None:
        for c in sorted(filter(filtro, candidatos), key=orden):
            if sum(e["grupo"] == grupo for e in elegidos) >= n:
                return
            if all(math.dist(c["xy"], e["xy"]) >= cfg["separacion_min_m"] for e in elegidos):
                elegidos.append({**c, "grupo": grupo})

    tomar("discrepa", lambda c: (c["a"] > u) != (c["b"] > u), lambda c: -abs(c["a"] - c["b"]), cfg["n_discrepantes"])
    tomar("control plano", lambda c: c["a"] < cfg["plano_max_pct"] and c["b"] < cfg["plano_max_pct"], lambda c: -c["largo"], cfg["n_control_plano"])
    tomar("control empinado", lambda c: c["a"] > cfg["empinado_min_pct"] and c["b"] > cfg["empinado_min_pct"] and abs(c["a"] - c["b"]) < 2,
          lambda c: -c["largo"], cfg["n_control_empinado"])

    filas = []
    for i, e in enumerate(elegidos, 1):
        m = e["meta"]
        filas.append({"id": f"P{i:02d}", "grupo": e["grupo"], "calle": m["nombre"] or "(sin nombre)", "highway": m["highway"],
                      "way_osm": m["way"], "largo_m": round(e["largo"]),
                      "lat_inicio": m["inicio"][1], "lon_inicio": m["inicio"][0], "lat_fin": m["fin"][1], "lon_fin": m["fin"][0],
                      f"pendiente_{n_a.split()[0]}_pct": round(e["a"], 1), f"pendiente_{n_b.split()[0]}_pct": round(e["b"], 1),
                      "pendiente_medida_pct": "", "desnivel_medido_m": "", "notas": ""})
    carpeta = DISENO.parent
    with (carpeta / "muestra-campo.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(filas)
    colores = {"discrepa": "#d62728", "control plano": "#2ca02c", "control empinado": "#1f77b4"}
    geo = {"type": "FeatureCollection", "features": [
        {"type": "Feature",
         "properties": {**{k: v for k, v in f.items() if not k.startswith(("lat_", "lon_")) and v != ""},
                        "stroke": colores[f["grupo"]], "stroke-width": 6},
         "geometry": {"type": "LineString", "coordinates": [[f["lon_inicio"], f["lat_inicio"]], [f["lon_fin"], f["lat_fin"]]]}}
        for f in filas]}
    (carpeta / "muestra-campo.geojson").write_text(json.dumps(geo, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    (carpeta / "muestra-campo.html").write_text(MAPA_HTML.replace("__GEOJSON__", json.dumps(geo, ensure_ascii=False)),
                                               encoding="utf-8", newline="\n")
    return filas


MAPA_HTML = """<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><title>Muestra de campo T7</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>html,body,#m{height:100%;margin:0;font-family:sans-serif}
.l{position:absolute;z-index:1000;top:10px;right:10px;background:#fff;padding:8px 10px;border-radius:6px;box-shadow:0 1px 4px #0004;font-size:13px}
.l i{display:inline-block;width:14px;height:4px;margin-right:6px;vertical-align:middle}</style></head>
<body><div id="m"></div><div class="l"><b>Muestra de campo T7</b><br>
<i style="background:#d62728"></i>Los DEM discrepan en 8,3 %<br>
<i style="background:#2ca02c"></i>Control plano<br><i style="background:#1f77b4"></i>Control empinado</div>
<script>
const g = __GEOJSON__;
const m = L.map("m");
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom: 19, attribution: "&copy; OpenStreetMap"}).addTo(m);
const capa = L.geoJSON(g, {
  style: f => ({color: f.properties.stroke, weight: 7}),
  onEachFeature: (f, l) => {
    const p = f.properties, cop = p["pendiente_copernicus_pct"], fab = p["pendiente_fabdem-v1-2_pct"];
    l.bindTooltip(p.id, {permanent: true, direction: "center", className: ""});
    l.bindPopup(`<b>${p.id}</b> (${p.grupo})<br>${p.calle}, ${p.largo_m} m<br>Copernicus: ${cop} %<br>FABDEM: ${fab} %<br>` +
      `<a href="https://www.openstreetmap.org/way/${p.way_osm}" target="_blank">way ${p.way_osm}</a>`);
  }}).addTo(m);
m.fitBounds(capa.getBounds(), {padding: [30, 30]});
</script></body></html>
"""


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


def escribir_informe(d, versiones, r7s, comp, r9z, r9v, r10z, r10v, km_zona) -> Path:
    c7 = d["t7"]["criterio"]
    r7 = next(iter(r7s.values()))
    l = [
        "# Resultado del grupo 1: calidad de datos del mapa (T7, T9, T10 datos)",
        "",
        "Generado por `scripts/analizar_datos_mapa.py`; no editar a mano. Diseno, metricas y umbrales en",
        "[fixtures/datos-mapa](../fixtures/datos-mapa/README.md).",
        "",
        f"- Corrida: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC",
        f"- OSM: {versiones['osm']['date']} (`{versiones['osm']['sha256'][:12]}`); DEM fijado: `{versiones['dem']['tile']}`"
        + "".join(f"; candidato: `{c['id']}` (`{c['sha256'][:12]}`)" for c in versiones.get("dem_candidatos", [])),
        f"- Zona piloto: franja de {d['zona_piloto']['franja_m']} m alrededor de los recorridos de `{d['zona_piloto']['gtfs']}` ({km_zona} km2)",
        "",
        "## T7: pendientes con el DEM",
        "",
        f"Referencia: {r7['n']} vias de OSM con `incline` numerico de al menos {d['t7']['longitud_min_m']} m (todo el extracto, sin puentes ni tuneles).",
        "",
    ]
    if r7["n"]:
        fila = lambda nombre, f: f"| {nombre} | " + " | ".join(f(r) for r in r7s.values())
        l += ["| Metrica | " + " | ".join(f"`{n}`" for n in r7s) + " | Criterio |", "|---" * (len(r7s) + 2) + "|",
              fila("Mediana del error absoluto", lambda r: f"{r['error_mediano_pp']} pp") + f" | <= {c7['error_absoluto_mediano_max_pp']} pp |",
              fila("Percentil 90 del error", lambda r: f"{r['error_p90_pp']} pp") + " | |",
              fila(f"Mismo lado de {c7['umbral_clasificacion_pct']} %", lambda r: pct(r["acuerdo_clasificacion"])) + f" | >= {pct(c7['acuerdo_clasificacion_min'])} |",
              fila("Pendiente mediana en las vias con `incline=0`", lambda r: f"{r['dem_mediano_planas']} %") + " | (comparacion) |",
              fila("Error mediano en las demas vias", lambda r: f"{r['error_mediano_no_planas_pp']} pp") + " | |",
              fila("Mismo sentido (subida o bajada)", lambda r: pct(r["acuerdo_signo"])) + f" | No interpretable: solo {r7['n_con_signo_negativo']} etiquetas traen signo negativo |",
              fila("**Veredicto T7**", lambda r: f"**{r['veredicto']}**") + " | |",
              "", f"{r7['n_planas']} de las {r7['n']} vias de referencia tienen `incline=0`; las demas son estimaciones redondas (20 %, 30 %).", ""]
    for nombre, r in r7s.items():
        l.append(f"Observado con `{nombre}`: en la zona piloto ({r['calles_km']} km de calles en tramos de al menos {d['t7']['longitud_min_m']} m), "
                 + ", ".join(f"{pct(v)} de la longitud por encima de {k} %" for k, v in r["fraccion_sobre"].items()) + ".")
    l.append("")
    if comp:
        cc = d["t7"]["comparacion_dem"]["criterio"]
        l += ["### Comparacion entre DEM", "",
              "| Candidato | Mejora del error | Mejora en vias planas | Baja del acuerdo en 8,3 % | Calles que cambian de lado de 8,3 % | Diferencia mediana entre DEM | Decision |",
              "|---|---|---|---|---|---|---|"]
        for nombre, c in comp.items():
            l.append(f"| `{nombre}` | {c['mejora_error_pp']} pp | {c['mejora_planas_pp']} pp | {c['baja_clasificacion'] * 100:.0f} puntos | "
                     f"{pct(c['cambio_clase'])} | {c['diferencia_mediana_pp']} pp | **{c['veredicto']}** |")
        l += ["", f"Criterio: reemplaza si mejora al menos {cc['mejora_min_pp']} pp el error o las vias planas sin bajar mas de "
              f"{cc['empeora_clasificacion_max'] * 100:.0f} puntos el acuerdo; si menos de {pct(cc['cambio_clase_min'])} de las calles cambia de lado de 8,3 %, se queda el fijado.", ""]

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
    osm, dems, gtfs = entradas(versiones, d)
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
    r7s = {nombre: t7(lector, Dem(ruta), zona, d) for nombre, ruta in dems}
    comp = comparar_dem(r7s, d)
    muestra = muestra_campo(r7s, d)
    print(f"Muestra de campo: {len(muestra)} tramos en fixtures/datos-mapa/muestra-campo.*")
    r7 = next(iter(r7s.values()))
    print("T9 y T10...")
    en_zona = zona.contains
    todo = lambda _g: True
    r9z, r9v = t9(lector, en_zona), t9(lector, todo)
    r10z, r10v = t10(lector, en_zona, zona, d), t10(lector, todo, None, d)

    (RESULTADOS / "crudo").mkdir(parents=True, exist_ok=True)
    (RESULTADOS / "crudo" / "datos-mapa-t7.json").write_text(
        json.dumps({n: r["muestra"] for n, r in r7s.items()}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    informe = escribir_informe(d, versiones, r7s, comp, r9z, r9v, r10z, r10v, km_zona)
    print(f"\nInforme: {informe.relative_to(REPO_DIR)}")
    for nombre, r in r7s.items():
        print(f"  T7 {nombre}: {r['veredicto']} (n={r['n']}, error mediano {r.get('error_mediano_pp')} pp, "
              f"acuerdo {r.get('acuerdo_clasificacion')}, planas {r.get('dem_mediano_planas')} %)")
    for nombre, c in comp.items():
        print(f"  Comparacion {nombre}: {c}")
    print(f"  T9 zona: " + ", ".join(f"{k} {pct(r9z[k])}" for k in ("tactile_paving", "traffic_signals:sound", "kerb")))
    print(f"  T10 zona: aceras {pct(r10z['aceras'])}, cruces {pct(r10z['cruces'])}")


if __name__ == "__main__":
    main()
