"""
Diagnostico AVL 3 (opcional, no alimenta el GTFS): reconstruccion del circuito de cada sentido (041 I y 041 D).

Para cada sentido:
  1. Toma los despachos aptos con mas pings como candidatos.
  2. Ajusta los pings de cada candidato a la red vial de OSM con un map-matching
     HMM (Newson y Krumm, 2009): cada ping tiene como estados las aristas cercanas;
     la emision castiga la distancia del ping a la calle y la transicion castiga
     la diferencia entre la distancia por la red y la distancia en linea recta.
     El grafo es dirigido, asi que se respetan las vias de un solo sentido.
  3. Cierra el circuito (ultimo ping -> primero) y lo rota para que empiece en
     el punto donde suelen empezar los despachos (la terminal).
  4. Evalua cada circuito candidato contra TODOS los pings aptos del sentido y se
     queda con el que mejor los explica.

Salidas:
  data/diagnosticos/gtfs_041/shapes_041.geojson     circuito elegido por sentido + tramos que coinciden con el KML
  data/diagnosticos/gtfs_041/shapes_041_puntos.csv  puntos del circuito (formato cercano a shapes.txt de GTFS)
  data/diagnosticos/gtfs_041/shapes_041_candidatos.csv  puntaje de cada candidato evaluado
"""

from __future__ import annotations

import json
import math

import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
import shapely
from shapely.ops import linemerge, substring

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # common.py del constructor

from common import (CACHE_DIR, OUT_DIR, SENTIDOS, leer_kml_041, linea_metrica,
                    puntos_metricos, to_latlon, to_metric)

N_CANDIDATOS = 25        # despachos evaluados por sentido
RADIO_M = 40             # radio de busqueda de calles para cada ping
SIGMA_M = 12             # error GPS supuesto (emision)
BETA_M = 120             # tolerancia de rodeo entre pings (transicion)
UMBRAL_AJUSTE_M = 30     # un ping "cae" sobre el circuito si esta a menos de esto
UMBRAL_KML_M = 20        # tramo del circuito que coincide con el KML
PASO_PUNTOS_M = 10       # densidad de los puntos exportados
TOLERANCIA = 0.005       # margen de puntaje para preferir el circuito mas corto
RONDAS_CONSENSO = 2      # rondas de refinamiento con pings de todos los despachos
PASO_CONSENSO_M = 25     # separacion de las anclas de consenso
MIN_DESPACHOS_ANCLA = 3  # despachos distintos minimos para crear un ancla


# ---------------------------------------------------------------- red vial

class Red:
    def __init__(self, g: nx.MultiDiGraph):
        self.g = g
        self.xy = {n: (d["x"], d["y"]) for n, d in g.nodes(data=True)}
        self.aristas, geoms = [], []
        for u, v, k, d in g.edges(keys=True, data=True):
            geom = d.get("geometry")
            if geom is None:
                geom = shapely.LineString([self.xy[u], self.xy[v]])
            self.aristas.append((u, v, k, float(d["length"]), geom))
            geoms.append(geom)
        self.arbol = shapely.STRtree(geoms)
        self.geoms = geoms

    def candidatos(self, pt):
        idx = self.arbol.query(pt, predicate="dwithin", distance=RADIO_M)
        out = []
        for i in idx:
            geom = self.geoms[i]
            out.append((int(i), float(geom.distance(pt)), float(geom.project(pt))))
        return out

    def geom_arista(self, u, v):
        datos = min(self.g[u][v].values(), key=lambda d: d["length"])
        geom = datos.get("geometry")
        return geom if geom is not None else shapely.LineString([self.xy[u], self.xy[v]])


# ---------------------------------------------------------------- map-matching

def emparejar(red: Red, pts: list) -> list | None:
    """Viterbi sobre los pings. Devuelve [(indice_ping, arista, offset)] o None."""
    capas = []  # por ping: lista de (arista, dist, offset)
    for i, pt in enumerate(pts):
        c = red.candidatos(pt)
        if c:
            capas.append((i, c))
    if len(capas) < 2:
        return None

    def emision(d):
        return -0.5 * (d / SIGMA_M) ** 2

    # Estado inicial.
    i0, c0 = capas[0]
    puntaje = [emision(d) for (_, d, _) in c0]
    historia = [(i0, c0, [None] * len(c0))]

    for (i, cand) in capas[1:]:
        i_prev, cand_prev, _ = historia[-1]
        recta = shapely.distance(pts[i_prev], pts[i])
        corte = 4 * recta + 1500
        nuevo = [-math.inf] * len(cand)
        back = [None] * len(cand)
        for a, (ea, _, oa) in enumerate(cand_prev):
            if puntaje[a] == -math.inf:
                continue
            ua, va, _, la, _ = red.aristas[ea]
            dist_red = nx.single_source_dijkstra_path_length(red.g, va, cutoff=corte,
                                                             weight="length")
            for b, (eb, db, ob) in enumerate(cand):
                if ea == eb and ob >= oa - 10:
                    d = max(ob - oa, 0.0)
                else:
                    ub = red.aristas[eb][0]
                    if ub not in dist_red:
                        continue
                    d = (la - oa) + dist_red[ub] + ob
                s = puntaje[a] - abs(d - recta) / BETA_M + emision(db)
                if s > nuevo[b]:
                    nuevo[b], back[b] = s, a
        if max(nuevo) == -math.inf:
            continue  # ping inconsistente con el anterior: se omite
        puntaje = nuevo
        historia.append((i, cand, back))

    # Retroceso.
    b = int(np.argmax(puntaje))
    camino = []
    for (i, cand, back) in reversed(historia):
        camino.append((i, cand[b][0], cand[b][2]))
        b = back[b] if back[b] is not None else b
    return list(reversed(camino))


def trazar(red: Red, camino: list, cerrar: bool) -> shapely.LineString | None:
    """Une los tramos de calle entre estados consecutivos en una sola linea."""
    pasos = camino + ([camino[0]] if cerrar else [])
    piezas = []
    for (_, ea, oa), (_, eb, ob) in zip(pasos, pasos[1:]):
        ua, va, _, la, ga = red.aristas[ea]
        ub, vb, _, lb, gb = red.aristas[eb]
        if ea == eb and ob >= oa - 10:
            if ob > oa:
                piezas.append(substring(ga, oa, ob))
            continue
        piezas.append(substring(ga, oa, la))
        try:
            nodos = nx.shortest_path(red.g, va, ub, weight="length")
        except nx.NetworkXNoPath:
            return None
        for n1, n2 in zip(nodos, nodos[1:]):
            piezas.append(red.geom_arista(n1, n2))
        if ob > 0:
            piezas.append(substring(gb, 0, ob))
    coords = []
    for p in piezas:
        if p.is_empty or p.length == 0:
            continue
        c = list(p.coords)
        if coords and math.dist(coords[-1], c[0]) < 0.5:
            c = c[1:]
        coords.extend(c)
    return shapely.LineString(coords) if len(coords) > 1 else None


def rotar(linea: shapely.LineString, inicio) -> shapely.LineString:
    """Reordena un circuito cerrado para que empiece en el punto mas cercano a `inicio`."""
    m = linea.project(inicio)
    if m <= 0 or m >= linea.length:
        return linea
    a = substring(linea, m, linea.length)
    b = substring(linea, 0, m)
    return shapely.LineString(list(a.coords) + list(b.coords)[1:])


def anclas_consenso(linea, ps: pd.DataFrame, pts) -> list:
    """Un ping representativo cada PASO_CONSENSO_M a lo largo del circuito, tomado de los
    pings de todos los despachos que caen sobre el; solo donde hay MIN_DESPACHOS_ANCLA."""
    d = shapely.distance(pts, linea)
    sobre = d <= UMBRAL_AJUSTE_M
    m = shapely.line_locate_point(linea, pts[sobre])
    df = pd.DataFrame({"m": m, "desp": ps.nombrearchivo.values[sobre],
                       "x": shapely.get_x(pts[sobre]), "y": shapely.get_y(pts[sobre])})
    df["bin"] = (df.m // PASO_CONSENSO_M).astype(int)
    anclas = []
    for _, g in df.groupby("bin", sort=True):
        if g.desp.nunique() < MIN_DESPACHOS_ANCLA:
            continue
        cx, cy = g.x.median(), g.y.median()
        k = int(np.argmin((g.x - cx) ** 2 + (g.y - cy) ** 2))
        anclas.append(shapely.Point(g.x.iloc[k], g.y.iloc[k]))
    return anclas


def medoide(df: pd.DataFrame) -> shapely.Point:
    """El ping real mas cercano a la mediana de un conjunto (no cae fuera de la calle)."""
    pts = puntos_metricos(df)
    x, y = to_metric(df.lat.median(), df.lon.median())
    d = shapely.distance(pts, shapely.Point(float(x), float(y)))
    return pts[int(np.argmin(d))]


# ---------------------------------------------------------------- evaluacion

def evaluar(linea, pts_todos, pts_por_despacho) -> dict:
    d = shapely.distance(pts_todos, linea)
    cobertura = []
    for pts in pts_por_despacho:
        dd = shapely.distance(pts, linea)
        cobertura.append(float((dd <= UMBRAL_AJUSTE_M).mean()))
    return {
        "pings_ajustados": float((d <= UMBRAL_AJUSTE_M).mean()),
        "dist_mediana_m": float(np.median(d)),
        "dist_p90_m": float(np.quantile(d, 0.9)),
        "despachos_90pct": float((np.array(cobertura) >= 0.9).mean()),
        "longitud_m": float(linea.length),
    }


def tramos_kml(linea, kml) -> list:
    """Intervalos [desde_m, hasta_m] del circuito que coinciden con el trazado del KML."""
    marcas = np.arange(0, linea.length, PASO_PUNTOS_M)
    sobre = shapely.distance(shapely.line_interpolate_point(linea, marcas), kml) <= UMBRAL_KML_M
    tramos, ini = [], None
    for m, s in zip(marcas, sobre):
        if s and ini is None:
            ini = m
        if not s and ini is not None:
            tramos.append((ini, m))
            ini = None
    if ini is not None:
        tramos.append((ini, linea.length))
    return [(a, b) for a, b in tramos if b - a >= 100]


def main():
    print("Cargando red vial...")
    red = Red(ox.load_graphml(CACHE_DIR / "osm_041.graphml"))
    pings = pd.read_csv(OUT_DIR / "pings_041.csv", parse_dates=["t"])
    desp = pd.read_csv(OUT_DIR / "despachos_041.csv")
    trazado_kml, _ = leer_kml_041()
    kml = linea_metrica(trazado_kml)

    aptos = desp[desp.apto_calibracion]
    pings = pings[pings.usable_calibracion & pings.nombrearchivo.isin(aptos.nombrearchivo)]
    pings = pings.sort_values(["nombrearchivo", "t"])

    features, filas_puntos, filas_cand = [], [], []
    for sentido in SENTIDOS:
        ps = pings[pings.sentido == sentido]
        pts_todos = puntos_metricos(ps)
        grupos = {k: puntos_metricos(g) for k, g in ps.groupby("nombrearchivo")}
        # Punto de inicio tipico (primer ping tipico de los despachos): ahi empieza el
        # circuito. No se fuerza como ancla: anclar el primer y ultimo ping empeoro el
        # ajuste, porque solo una minoria de despachos termina fuera del circuito.
        inicio = medoide(ps.groupby("nombrearchivo").first())

        candidatos = (aptos[aptos.sentido == sentido]
                      .sort_values("n_pings", ascending=False).head(N_CANDIDATOS))
        evaluados = []
        for k, nombre in enumerate(candidatos.nombrearchivo, 1):
            pts = list(grupos[nombre])
            camino = emparejar(red, pts)
            if not camino:
                continue
            cierre = shapely.distance(pts[camino[-1][0]], pts[camino[0][0]]) < 800
            linea = trazar(red, camino, cerrar=cierre)
            if linea is None:
                continue
            if cierre:
                linea = rotar(linea, inicio)
            ev = evaluar(linea, pts_todos, list(grupos.values()))
            ev.update(sentido=sentido, nombrearchivo=nombre, n_pings=len(pts),
                      pings_emparejados=len(camino), cerrado=bool(cierre))
            filas_cand.append(ev)
            print(f"  {sentido} [{k:2d}/{len(candidatos)}] {nombre}: "
                  f"{ev['pings_ajustados']:.1%} pings a <{UMBRAL_AJUSTE_M} m, "
                  f"long {ev['longitud_m'] / 1000:.2f} km, cerrado={cierre}")
            if cierre:
                evaluados.append((linea, ev))

        if not evaluados:
            print(f"!! {sentido}: no se pudo reconstruir un circuito cerrado")
            continue
        # Un circuito mas largo puede cubrir mas pings por incluir el desvio de un solo
        # bus: entre los que estan a menos de TOLERANCIA del mejor, gana el mas corto.
        tope = max(ev["pings_ajustados"] for _, ev in evaluados)
        linea, ev = min((x for x in evaluados if x[1]["pings_ajustados"] >= tope - TOLERANCIA),
                        key=lambda x: x[1]["longitud_m"])
        print(f"  {sentido} semilla {ev['nombrearchivo']}: {ev['pings_ajustados']:.1%}, "
              f"{linea.length / 1000:.2f} km")

        # Refinamiento por consenso: la semilla sale de un solo despacho con pings cada
        # ~300 m; entre pings el trazado es la ruta mas corta, que puede no ser la real.
        # Se rehace el map-matching con puntos densos tomados de todos los despachos.
        for ronda in range(1, RONDAS_CONSENSO + 1):
            anclas = anclas_consenso(linea, ps, pts_todos)
            camino = emparejar(red, anclas)
            nueva = trazar(red, camino, cerrar=True) if camino else None
            if nueva is None:
                print(f"  {sentido} ronda {ronda}: sin resultado, se conserva el anterior")
                break
            nueva = rotar(nueva, inicio)
            ev_n = evaluar(nueva, pts_todos, list(grupos.values()))
            print(f"  {sentido} ronda {ronda}: {len(anclas)} anclas -> "
                  f"{ev_n['pings_ajustados']:.1%}, {nueva.length / 1000:.2f} km")
            if ev_n["pings_ajustados"] < ev["pings_ajustados"] - 0.002:
                print(f"  {sentido} ronda {ronda}: empeora el ajuste, se conserva el anterior")
                break
            ev_n.update(sentido=sentido, nombrearchivo=f"consenso_{ronda}",
                        n_pings=len(anclas), pings_emparejados=len(camino), cerrado=True)
            filas_cand.append(ev_n)
            linea, ev = nueva, ev_n
        coincide = tramos_kml(linea, kml)
        largo_kml = sum(b - a for a, b in coincide)
        ev["fraccion_sobre_kml"] = largo_kml / linea.length
        print(f"==> {sentido}: elegido {ev['nombrearchivo']} | "
              f"{ev['pings_ajustados']:.1%} de {len(ps)} pings a <{UMBRAL_AJUSTE_M} m | "
              f"{ev['despachos_90pct']:.0%} de despachos con >=90% de pings ajustados | "
              f"{linea.length / 1000:.2f} km, {ev['fraccion_sobre_kml']:.0%} sobre el KML")

        shape_id = "041_" + sentido.split()[1]
        lat, lon = to_latlon(*np.array(linea.coords).T)
        features.append({
            "type": "Feature",
            "properties": {"shape_id": shape_id, "sentido": sentido, "tipo": "circuito",
                           **{k: v for k, v in ev.items() if k != "sentido"}},
            "geometry": {"type": "LineString",
                         "coordinates": [[round(a, 6), round(b, 6)] for a, b in zip(lon, lat)]},
        })
        for a, b in coincide:
            tramo = substring(linea, a, b)
            tl, tn = to_latlon(*np.array(tramo.coords).T)
            features.append({
                "type": "Feature",
                "properties": {"shape_id": shape_id, "tipo": "tramo_kml",
                               "desde_m": round(a), "hasta_m": round(b)},
                "geometry": {"type": "LineString",
                             "coordinates": [[round(x, 6), round(y, 6)] for x, y in zip(tn, tl)]},
            })

        marcas = np.append(np.arange(0, linea.length, PASO_PUNTOS_M), linea.length)
        p = shapely.line_interpolate_point(linea, marcas)
        plat, plon = to_latlon(shapely.get_x(p), shapely.get_y(p))
        en_kml = np.zeros(len(marcas), bool)
        for a, b in coincide:
            en_kml |= (marcas >= a) & (marcas <= b)
        for seq, (la, lo, m, k) in enumerate(zip(plat, plon, marcas, en_kml), 1):
            filas_puntos.append({"shape_id": shape_id, "shape_pt_sequence": seq,
                                 "shape_pt_lat": round(la, 6), "shape_pt_lon": round(lo, 6),
                                 "shape_dist_traveled": round(m, 1),
                                 "fuente": "KML" if k else "AVL_OSM"})

    with open(OUT_DIR / "shapes_041.geojson", "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f)
    pd.DataFrame(filas_puntos).to_csv(OUT_DIR / "shapes_041_puntos.csv", index=False)
    pd.DataFrame(filas_cand).to_csv(OUT_DIR / "shapes_041_candidatos.csv", index=False)
    print("Escrito: shapes_041.geojson, shapes_041_puntos.csv, shapes_041_candidatos.csv")


if __name__ == "__main__":
    main()
