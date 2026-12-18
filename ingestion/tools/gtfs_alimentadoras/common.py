"""
Rutas, lectura de fuentes y utilidades geograficas compartidas por los pasos del
constructor GTFS de la ruta 041.

Todo se lee y escribe en ingestion/data/ (ver data/README.md):
  data/raw/         fuentes (KML oficial, CSV de la Secretaria)
  data/gtfs/        feeds GTFS generados
  data/diagnosticos y data/cache: salidas de los diagnosticos AVL (no versionadas)
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer

HERE = Path(__file__).resolve().parent
INGESTION_DIR = HERE.parents[1]  # gtfs_alimentadoras -> tools -> ingestion
DATA_DIR = INGESTION_DIR / "data"
SECRETARIA_DIR = DATA_DIR / "raw" / "secretaria"
PASAJEROS_CSV = SECRETARIA_DIR / "PASAJEROS_TRANSPORTES_ARANJUEZ_SANTA_CRUZ.csv"
RECORRIDOS_CSV = SECRETARIA_DIR / "RECORRIDOS_TRANSPORTES_ARANJUEZ_SANTA_CRUZ.csv"
KML_041 = DATA_DIR / "raw" / "red" / "RUTA_041.kml"

GTFS_DIR = DATA_DIR / "gtfs"
OUT_DIR = DATA_DIR / "diagnosticos" / "gtfs_041"  # salidas de los diagnosticos AVL
CACHE_DIR = DATA_DIR / "cache" / "osm"
for _d in (GTFS_DIR, OUT_DIR, CACHE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

TZ = "America/Bogota"
SENTIDOS = ["041 I", "041 D"]

# Coordenadas planas en metros (UTM 18N cubre Medellin).
CRS_METRIC = "EPSG:32618"
_to_m = Transformer.from_crs("EPSG:4326", CRS_METRIC, always_xy=True)
_to_ll = Transformer.from_crs(CRS_METRIC, "EPSG:4326", always_xy=True)


def to_metric(lat, lon):
    x, y = _to_m.transform(np.asarray(lon, float), np.asarray(lat, float))
    return np.asarray(x), np.asarray(y)


def to_latlon(x, y):
    lon, lat = _to_ll.transform(np.asarray(x, float), np.asarray(y, float))
    return np.asarray(lat), np.asarray(lon)


def _num(s: pd.Series) -> pd.Series:
    """Numeros con coma decimal ("6,286640") a float."""
    return pd.to_numeric(s.astype(str).str.replace(",", ".", regex=False), errors="coerce")


def leer_pasajeros() -> pd.DataFrame:
    df = pd.read_csv(PASAJEROS_CSV, sep=";", encoding="latin-1", dtype=str)
    df.columns = df.columns.str.lower()
    df["rutaot"] = df["rutaot"].str.strip()
    df["lat"] = _num(df["latitud"])
    df["lon"] = _num(df["longitud"])
    df["velocidad"] = _num(df["velocidad"])
    df["passuben"] = _num(df["passuben"]).astype("Int64")
    df["pasbajan"] = _num(df["pasbajan"]).astype("Int64")
    df["consecutivo"] = _num(df["consecutivo"]).astype("Int64")
    df["t"] = pd.to_datetime(df["fecha"] + " " + df["horaregistro"],
                             format="%d/%m/%Y %H:%M:%S", errors="coerce")
    return df


def leer_recorridos() -> pd.DataFrame:
    df = pd.read_csv(RECORRIDOS_CSV, sep=";", encoding="latin-1", dtype=str)
    df.columns = df.columns.str.lower()
    df["codigo_ruta"] = df["codigo_ruta"].str.strip()
    fmt = "%m/%d/%Y %I:%M %p"
    df["inicio"] = pd.to_datetime(df["fechainiciodespacho"], format=fmt, errors="coerce")
    df["fin"] = pd.to_datetime(df["fechafindespacho"], format=fmt, errors="coerce")
    return df


def leer_kml_041():
    """Devuelve (trazado [(lat, lon)], DataFrame de paraderos) del KML de la ruta 041."""
    ns = {"k": "http://www.opengis.net/kml/2.2"}
    root = ET.parse(KML_041).getroot()
    trazado, paraderos = [], []
    for pm in root.iter("{http://www.opengis.net/kml/2.2}Placemark"):
        ls = pm.find(".//k:LineString/k:coordinates", ns)
        if ls is not None:
            for c in ls.text.split():
                lon, lat = map(float, c.split(",")[:2])
                trazado.append((lat, lon))
            continue
        pt = pm.find(".//k:Point/k:coordinates", ns)
        if pt is None:
            continue
        lon, lat = map(float, pt.text.strip().split(",")[:2])
        datos = {d.get("name"): (d.findtext("k:value", namespaces=ns) or "").strip()
                 for d in pm.findall(".//k:Data", ns)}
        paraderos.append({
            "nombre_kml": (pm.findtext("k:name", namespaces=ns) or "").strip(),
            "id_paradero": datos.get("ID_PARADER") or None,
            "nro_parada": int(datos["NRO_PARADA"]) if datos.get("NRO_PARADA") else None,
            "direccion": datos.get("DIRECCION") or None,
            "orientacion": datos.get("ORIENTACIO") or None,
            "lat": lat,
            "lon": lon,
        })
    return trazado, pd.DataFrame(paraderos)


def linea_metrica(latlon) -> shapely.LineString:
    arr = np.asarray(latlon, float)
    x, y = to_metric(arr[:, 0], arr[:, 1])
    return shapely.LineString(np.c_[x, y])


def puntos_metricos(df: pd.DataFrame):
    x, y = to_metric(df["lat"].values, df["lon"].values)
    return shapely.points(x, y)
