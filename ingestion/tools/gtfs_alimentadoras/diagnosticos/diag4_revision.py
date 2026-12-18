"""
Diagnostico AVL 4 (opcional, no alimenta el GTFS): validacion y mapa de revision de los circuitos reconstruidos.

  - Agrupa los pings que NO caen sobre el circuito de su sentido en celdas de
    ~100 m. Si una celda junta pings de muchos despachos distintos, el circuito
    probablemente omite una variante real; si son pocos despachos, es un desvio
    puntual o ruido GPS.
  - Genera data/diagnosticos/gtfs_041/revision_shapes_041.html con: circuito por sentido, tramos que
    coinciden con el KML, trazado y paraderos del KML, y los pings fuera del
    circuito.
"""

import json

import folium
import numpy as np
import pandas as pd
import shapely

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # common.py del constructor

from common import OUT_DIR, SENTIDOS, leer_kml_041, puntos_metricos, to_metric

UMBRAL_M = 30
CELDA_M = 100
COLORES = {"041 I": "#1f6feb", "041 D": "#d1242f"}


def main():
    gj = json.load(open(OUT_DIR / "shapes_041.geojson", encoding="utf-8"))
    circuitos = {f["properties"]["sentido"]: f for f in gj["features"]
                 if f["properties"]["tipo"] == "circuito"}
    pings = pd.read_csv(OUT_DIR / "pings_041.csv")
    desp = pd.read_csv(OUT_DIR / "despachos_041.csv")
    aptos = set(desp.loc[desp.apto_calibracion, "nombrearchivo"])
    pings = pings[pings.usable_calibracion & pings.nombrearchivo.isin(aptos)]
    trazado_kml, paraderos = leer_kml_041()

    m = folium.Map(location=[6.272, -75.556], zoom_start=14, tiles="OpenStreetMap")
    folium.PolyLine(trazado_kml, color="#555", weight=7, opacity=0.35,
                    tooltip="Trazado del KML (RUTA 041)").add_to(m)

    resumen = []
    for sentido in SENTIDOS:
        f = circuitos[sentido]
        coords = f["geometry"]["coordinates"]
        lon, lat = np.array(coords).T
        x, y = to_metric(lat, lon)
        linea = shapely.LineString(np.c_[x, y])

        capa = folium.FeatureGroup(name=f"Circuito {sentido}")
        props = f["properties"]
        folium.PolyLine([(b, a) for a, b in coords], color=COLORES[sentido], weight=3,
                        tooltip=(f"{sentido}: {props['longitud_m'] / 1000:.2f} km, "
                                 f"{props['pings_ajustados']:.1%} de pings a <{UMBRAL_M} m")
                        ).add_to(capa)
        folium.Marker((lat[0], lon[0]), tooltip=f"Inicio {sentido}",
                      icon=folium.Icon(color="blue" if sentido.endswith("I") else "red",
                                       icon="play")).add_to(capa)
        capa.add_to(m)

        ps = pings[pings.sentido == sentido].copy()
        ps["dist"] = shapely.distance(puntos_metricos(ps), linea)
        fuera = ps[ps.dist > UMBRAL_M].copy()
        fx, fy = to_metric(fuera.lat.values, fuera.lon.values)
        fuera["celda"] = list(zip((fx // CELDA_M).astype(int), (fy // CELDA_M).astype(int)))
        celdas = (fuera.groupby("celda")
                  .agg(pings=("t", "size"), despachos=("nombrearchivo", "nunique"),
                       lat=("lat", "mean"), lon=("lon", "mean"), dist=("dist", "median"))
                  .sort_values("despachos", ascending=False))
        n_desp = ps.nombrearchivo.nunique()
        celdas["pct_despachos"] = celdas.despachos / n_desp
        sistematicas = celdas[celdas.pct_despachos >= 0.05]
        resumen.append((sentido, len(ps), len(fuera), n_desp, sistematicas))

        capa_f = folium.FeatureGroup(name=f"Pings fuera del circuito {sentido}", show=False)
        for _, c in celdas.iterrows():
            folium.CircleMarker(
                (c.lat, c.lon), radius=3 + 12 * c.pct_despachos, color=COLORES[sentido],
                fill=True, fill_opacity=0.6, weight=1,
                tooltip=(f"{sentido}: {c.pings} pings de {c.despachos} despachos "
                         f"({c.pct_despachos:.0%}), a {c.dist:.0f} m del circuito")).add_to(capa_f)
        capa_f.add_to(m)

    capa_p = folium.FeatureGroup(name="Paraderos del KML")
    for _, p in paraderos.iterrows():
        etiqueta = f"{p.nombre_kml} | parada {p.nro_parada or '-'} | {p.direccion or ''}"
        folium.CircleMarker((p.lat, p.lon), radius=4, color="#111", fill=True,
                            fill_color="#ffd33d", fill_opacity=1, weight=1,
                            tooltip=etiqueta).add_to(capa_p)
    capa_p.add_to(m)
    folium.LayerControl(collapsed=False).add_to(m)
    salida = OUT_DIR / "revision_shapes_041.html"
    m.save(salida)

    for sentido, n, n_fuera, n_desp, sis in resumen:
        print(f"{sentido}: {n_fuera} de {n} pings fuera del circuito ({n_fuera / n:.1%}); "
              f"celdas con pings de >=5% de los {n_desp} despachos: {len(sis)}")
        if len(sis):
            print(sis[["pings", "despachos", "pct_despachos", "lat", "lon", "dist"]]
                  .round(4).head(10).to_string())
    print("Mapa:", salida)


if __name__ == "__main__":
    main()
