"""
Diagnostico AVL 2 (opcional, no alimenta el GTFS): red vial de OSM alrededor de la ruta 041.

Descarga (una vez) el grafo dirigido de calles transitables por vehiculos en la
caja que cubre los pings de la 041, con un margen. Respeta los sentidos de las
vias (oneway), necesario para reconstruir el recorrido real del bus.

Salida: data/cache/osm/osm_041.graphml (grafo proyectado a metros).
"""

import osmnx as ox
import pandas as pd

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # common.py del constructor

from common import CACHE_DIR, CRS_METRIC, OUT_DIR

MARGEN_GRADOS = 0.006  # ~650 m
GRAFO = CACHE_DIR / "osm_041.graphml"


def main():
    pings = pd.read_csv(OUT_DIR / "pings_041.csv", usecols=["lat", "lon", "valido"])
    pings = pings[pings.valido]
    # Percentiles para que un ping atipico no agrande la descarga.
    lat = pings.lat.quantile([0.001, 0.999]).values
    lon = pings.lon.quantile([0.001, 0.999]).values
    bbox = (lon[0] - MARGEN_GRADOS, lat[0] - MARGEN_GRADOS,
            lon[1] + MARGEN_GRADOS, lat[1] + MARGEN_GRADOS)  # (oeste, sur, este, norte)
    print("bbox (oeste, sur, este, norte):", [round(v, 4) for v in bbox])

    ox.settings.use_cache = True
    ox.settings.cache_folder = str(CACHE_DIR / "osmnx")
    # drive_service incluye vias de servicio (terminales, accesos) ademas de las de transito.
    g = ox.graph_from_bbox(bbox, network_type="drive_service", simplify=True, retain_all=False)
    g = ox.project_graph(g, to_crs=CRS_METRIC)
    ox.save_graphml(g, GRAFO)
    print(f"Grafo: {g.number_of_nodes()} nodos, {g.number_of_edges()} aristas -> {GRAFO.name}")


if __name__ == "__main__":
    main()
