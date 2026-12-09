"""
Diagnostico AVL 4b (opcional, no alimenta el GTFS): imagen estatica de revision (no necesita conexion ni teselas).

Dibuja la red vial de OSM del cache, el trazado del KML, los dos circuitos
reconstruidos, los paraderos del KML y los pings fuera de cada circuito.
Salida: data/diagnosticos/gtfs_041/revision_shapes_041.png
"""

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import osmnx as ox
import pandas as pd
import shapely

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # common.py del constructor

from common import CACHE_DIR, OUT_DIR, SENTIDOS, leer_kml_041, puntos_metricos, to_metric

COLORES = {"041 I": "#1f6feb", "041 D": "#d1242f"}


def xy_de(coords_lonlat):
    a = np.asarray(coords_lonlat)
    return to_metric(a[:, 1], a[:, 0])


def main():
    g = ox.load_graphml(CACHE_DIR / "osm_041.graphml")
    gj = json.load(open(OUT_DIR / "shapes_041.geojson", encoding="utf-8"))
    pings = pd.read_csv(OUT_DIR / "pings_041.csv")
    desp = pd.read_csv(OUT_DIR / "despachos_041.csv")
    pings = pings[pings.usable_calibracion
                  & pings.nombrearchivo.isin(desp.loc[desp.apto_calibracion, "nombrearchivo"])]
    trazado, paraderos = leer_kml_041()

    fig, axes = plt.subplots(1, 2, figsize=(18, 11), sharex=True, sharey=True)
    for ax, sentido in zip(axes, SENTIDOS):
        for u, v, d in g.edges(data=True):
            geom = d.get("geometry")
            if geom is not None:
                x, y = geom.xy
            else:
                x = [g.nodes[u]["x"], g.nodes[v]["x"]]
                y = [g.nodes[u]["y"], g.nodes[v]["y"]]
            ax.plot(x, y, color="#d0d7de", lw=0.6, zorder=1)
        kx, ky = to_metric(*np.array(trazado).T)
        ax.plot(kx, ky, color="#6e7781", lw=6, alpha=0.35, zorder=2, label="Trazado KML")

        circ = [f for f in gj["features"]
                if f["properties"].get("sentido") == sentido and f["properties"]["tipo"] == "circuito"][0]
        cx, cy = xy_de(circ["geometry"]["coordinates"])
        ax.plot(cx, cy, color=COLORES[sentido], lw=2, zorder=3,
                label=f"Circuito {sentido} ({circ['properties']['longitud_m'] / 1000:.1f} km)")
        # Flechas de sentido cada ~1 km.
        linea = shapely.LineString(np.c_[cx, cy])
        for m in np.arange(500, linea.length, 1000):
            p0 = linea.interpolate(m)
            p1 = linea.interpolate(m + 30)
            ax.annotate("", xy=(p1.x, p1.y), xytext=(p0.x, p0.y), zorder=4,
                        arrowprops=dict(arrowstyle="-|>", color=COLORES[sentido], lw=1.5,
                                        mutation_scale=18))
        ax.plot(cx[0], cy[0], "o", ms=12, mfc="white", mec=COLORES[sentido], mew=3, zorder=5,
                label="Inicio del circuito")

        ps = pings[pings.sentido == sentido]
        d = shapely.distance(puntos_metricos(ps), linea)
        fuera = ps[d > 30]
        fx, fy = to_metric(fuera.lat.values, fuera.lon.values)
        ax.scatter(fx, fy, s=6, color="#bf8700", alpha=0.6, zorder=4,
                   label=f"Pings a >30 m ({len(fuera) / len(ps):.1%})")

        px, py = to_metric(paraderos.lat.values, paraderos.lon.values)
        ax.scatter(px, py, s=28, color="#ffd33d", edgecolor="#111", lw=0.7, zorder=6,
                   label="Paraderos KML")
        ax.set_title(f"{sentido}: {circ['properties']['pings_ajustados']:.1%} de pings a <30 m, "
                     f"{circ['properties']['fraccion_sobre_kml']:.0%} sobre el KML")
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.legend(loc="upper left", fontsize=9)

    x_all, y_all = xy_de([c for f in gj["features"] if f["properties"]["tipo"] == "circuito"
                          for c in f["geometry"]["coordinates"]])
    axes[0].set_xlim(x_all.min() - 400, x_all.max() + 400)
    axes[0].set_ylim(y_all.min() - 400, y_all.max() + 400)
    fig.tight_layout()
    salida = OUT_DIR / "revision_shapes_041.png"
    fig.savefig(salida, dpi=110)
    print("Imagen:", salida)


if __name__ == "__main__":
    main()
