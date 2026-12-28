"""
Dibuja en una imagen las rutas de los GTFS de un perfil: un mapa con todas y uno por GTFS.

Los trazados salen de shapes.txt de cada feed; se omiten los puntos sueltos mal ubicados (hay uno en la linea 1
de Metroplus, en el GTFS original del Metro). El fondo (comunas, municipios, rio y vias principales) es de
OpenStreetMap: la primera vez se descarga y queda en data/cache/osm/osmnx.

Salida: ingestion/data/mapa-rutas.png

Uso (con el entorno de gtfs_alimentadoras, que trae osmnx y matplotlib):
  ingestion\\tools\\gtfs_alimentadoras\\.venv\\Scripts\\python ingestion\\tools\\routing_data\\mapa_rutas.py [perfil]
"""

from __future__ import annotations

import csv
import io
import json
import math
import sys
import zipfile

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import osmnx as ox
from matplotlib.collections import LineCollection
from matplotlib.lines import Line2D
from matplotlib.patheffects import withStroke
from shapely.geometry import MultiLineString, box

from comun import DATA_DIR, REPO_DIR, ejecutar

SALIDA = DATA_DIR / "mapa-rutas.png"
OESTE, SUR, ESTE, NORTE = -75.662, 6.143, -75.494, 6.347
TINTA, GRIS, BORDE, OTRAS = "#191919", "#666666", "#c2c2c2", "#d4d4d4"
# feed_id -> nombre, explicacion, color, grosor. En este orden se dibujan: las de mas grosor quedan encima.
FEEDS = {
    "integrados": ("Integrados", "Buses que llevan a las estaciones", "#257de0", 1.1),
    "buses": ("Buses", "Empresas independientes, zona piloto", "#f47230", 1.1),
    "alimentadoras": ("Alimentadoras", "022, 023, 024, 041 y 042", "#00b894", 1.9),
    "metro": ("Metro", "Metro, cables, tranvía y Metroplús", TINTA, 2.4),
}
ORDEN = ["metro", "integrados", "alimentadoras", "buses"]


def sin_saltos(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Quita puntos sueltos a mas de 1,5 km de sus dos vecinos, si estos estan juntos (error de la fuente)."""
    km = lambda a, b: math.hypot((a[0] - b[0]) * 110.7, (a[1] - b[1]) * 110.6)
    return [p for i, p in enumerate(pts)
            if not (0 < i < len(pts) - 1 and km(pts[i - 1], pts[i + 1]) < 0.8 and min(km(pts[i - 1], p), km(p, pts[i + 1])) > 1.5)]


def leer(version: str) -> tuple[int, list[list[tuple[float, float]]]]:
    with zipfile.ZipFile(DATA_DIR / "gtfs" / version / "gtfs.zip") as z:
        filas = {n: list(csv.DictReader(io.TextIOWrapper(z.open(f"{n}.txt"), "utf-8-sig"))) for n in ("routes", "shapes")}
    trazos: dict[str, list] = {}
    for p in filas["shapes"]:
        trazos.setdefault(p["shape_id"], []).append((int(p["shape_pt_sequence"]), float(p["shape_pt_lon"]), float(p["shape_pt_lat"])))
    return len(filas["routes"]), [sin_saltos([(lon, lat) for _, lon, lat in sorted(t)]) for t in trazos.values()]


def cargar_fondo() -> dict:
    ox.settings.cache_folder = str(DATA_DIR / "cache" / "osm" / "osmnx")
    marco = (OESTE - 0.02, SUR - 0.02, ESTE + 0.02, NORTE + 0.02)
    limites = ox.features_from_bbox(marco, {"boundary": "administrative", "admin_level": ["6", "8"]})
    limites = limites[limites.geom_type.isin(["Polygon", "MultiPolygon"])]
    rio = ox.features_from_bbox(marco, {"waterway": "river"})
    vias = ox.features_from_bbox(marco, {"highway": ["motorway", "trunk", "primary"]})
    lineas = lambda g: g[g.geom_type.isin(["LineString", "MultiLineString"])]
    return {"municipios": limites[limites["admin_level"] == "6"], "comunas": limites[limites["name"].astype(str).str.startswith("Comuna ")],
            "rio": lineas(rio[rio["name"] == "Río Medellín"]), "vias": lineas(vias)}


def dibujar_fondo(ax, fondo: dict, grande: bool) -> None:
    fondo["comunas"].plot(ax=ax, facecolor="#f4f4f2", edgecolor=BORDE, linewidth=0.7 if grande else 0.4, zorder=1)
    fondo["municipios"].boundary.plot(ax=ax, color="#a8a8a8", linewidth=0.8 if grande else 0.5, linestyle=(0, (5, 3)), zorder=1.5)
    if grande:
        fondo["vias"].plot(ax=ax, color="#e3e3e0", linewidth=0.8, zorder=2)
    fondo["rio"].plot(ax=ax, color="#b9d7e8", linewidth=3 if grande else 1.4, zorder=2.5)
    ax.set(xlim=(OESTE, ESTE), ylim=(SUR, NORTE), xticks=[], yticks=[], xlabel="", ylabel="", aspect=1 / math.cos(math.radians((SUR + NORTE) / 2)))
    ax.set_anchor("W")
    for lado in ax.spines.values():
        lado.set(color=BORDE, linewidth=0.8)


def rotular(ax, fondo: dict) -> None:
    halo = [withStroke(linewidth=3, foreground="white")]
    marco = box(OESTE, SUR, ESTE, NORTE)
    for _, c in fondo["comunas"].iterrows():
        p = c.geometry.representative_point()
        ax.text(p.x, p.y, c["name"].split(" - ")[1].replace("-", "-\n"), fontsize=8.5, color=TINTA, ha="center", va="center", path_effects=halo, zorder=9)
    comunas = fondo["comunas"].union_all()
    for _, m in fondo["municipios"].iterrows():
        visible = m.geometry.intersection(marco).difference(comunas)
        if m["name"] != "Medellín" and visible.area > 0.0004:
            p = max(getattr(visible, "geoms", [visible]), key=lambda g: g.area).representative_point()
            ax.text(p.x, p.y, m["name"].upper(), fontsize=9.5, color=GRIS, ha="center", va="center", path_effects=halo, zorder=9)


def main() -> None:
    nombre = sys.argv[1] if len(sys.argv) > 1 else "piloto"
    perfil = json.loads((REPO_DIR / "infra" / "otp" / "perfiles" / f"{nombre}.json").read_text(encoding="utf-8"))
    datos = {g["feed_id"]: leer(g["version"]) for g in perfil["gtfs"]}
    fondo = cargar_fondo()
    plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans"]

    fig = plt.figure(figsize=(17, 11.6), facecolor="white")
    rejilla = fig.add_gridspec(2, 4, width_ratios=[1.2, 1.2, 1, 1], left=0.015, right=0.985, top=0.9, bottom=0.035, wspace=0.05, hspace=0.13)
    general = fig.add_subplot(rejilla[:, :2])
    dibujar_fondo(general, fondo, True)
    for f, (_, _, color, grosor) in FEEDS.items():
        general.add_collection(LineCollection(datos[f][1], colors=color, linewidths=grosor, alpha=1 if f == "metro" else 0.85, capstyle="round", zorder=4 + list(FEEDS).index(f)))
    rotular(general, fondo)
    general.legend(handles=[Line2D([], [], color=FEEDS[f][2], linewidth=FEEDS[f][3] + 1.4, label=f"{FEEDS[f][0]} ({datos[f][0]})") for f in ORDEN],
                   loc="lower right", fontsize=11, title="GTFS (rutas)", title_fontsize=11, framealpha=1, edgecolor=BORDE)
    grados = 5 / (111.32 * math.cos(math.radians(SUR)))  # barra de 5 km
    general.plot([OESTE + 0.006, OESTE + 0.006 + grados], [SUR + 0.005] * 2, color=TINTA, linewidth=2, zorder=9)
    general.text(OESTE + 0.006 + grados / 2, SUR + 0.0065, "5 km", ha="center", va="bottom", fontsize=9, color=TINTA, zorder=9)

    for i, f in enumerate(ORDEN):
        ax = fig.add_subplot(rejilla[i // 2, 2 + i % 2])
        dibujar_fondo(ax, fondo, False)
        ax.add_collection(LineCollection([t for g, (_, ts) in datos.items() if g != f for t in ts], colors=OTRAS, linewidths=0.5, zorder=3))
        ax.add_collection(LineCollection(datos[f][1], colors=FEEDS[f][2], linewidths=max(FEEDS[f][3] - 0.3, 0.9), capstyle="round", zorder=5))
        ax.set_title(f"{FEEDS[f][0]}: {datos[f][0]} rutas", loc="left", fontsize=13, fontweight="bold", color=TINTA, pad=20)
        ax.text(0, 1.012, FEEDS[f][1], transform=ax.transAxes, fontsize=10, color=GRIS, va="bottom")

    fig.text(0.015, 0.955, f"Rutas de la aplicación: {sum(n for n, _ in datos.values())} rutas en {len(datos)} GTFS", fontsize=20, fontweight="bold", color=TINTA)
    fig.text(0.015, 0.925, "Comunas de Medellín en gris claro; a la derecha, cada GTFS por separado y los demás en gris", fontsize=12, color=GRIS)
    fig.text(0.015, 0.012, "Trazados: " + ", ".join(g["version"] for g in perfil["gtfs"]) + ". Fondo: © colaboradores de OpenStreetMap (ODbL).", fontsize=8.5, color=GRIS)
    fig.savefig(SALIDA, dpi=130, metadata={"Software": None})
    print(f"{SALIDA} ({SALIDA.stat().st_size / 1e6:.1f} MB)")

    # Que comunas y municipios toca cada GTFS (al menos 300 m de recorrido).
    zonas = {**{c["name"]: c.geometry for _, c in fondo["comunas"].iterrows()}, **{m["name"]: m.geometry for _, m in fondo["municipios"].iterrows() if m["name"] != "Medellín"}}
    for f in ORDEN:
        red = MultiLineString([t for t in datos[f][1] if len(t) > 1])
        print(f"{f}: " + ", ".join(sorted(n for n, g in zonas.items() if red.intersection(g).length * 111_000 > 300)))


if __name__ == "__main__":
    ejecutar(main)
