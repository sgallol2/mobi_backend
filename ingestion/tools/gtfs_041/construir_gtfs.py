"""
Constructor del GTFS estatico de una ruta a partir de su fuente oficial (KML).

No usa telemetria: todo lo que el KML no trae (tiempos, calendario, rotulos) sale de la
seccion 'supuestos' de la configuracion y queda registrado como ASSUMED en la
proveniencia. La telemetria se usa despues, en tiempo real, para detectar desviaciones.

Uso:
    python construir_gtfs.py config/ruta_041.json

Salida (data/gtfs/<version>/):
    *.txt            archivos GTFS (agency, routes, stops, shapes, trips, stop_times,
                     calendar, frequencies, feed_info)
    gtfs.zip         el feed empaquetado
    provenance.json  registros data_provenance y a que entidades aplican
    reporte.json     metricas de construccion (paraderos, distancias, advertencias)
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
import unicodedata
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import shapely
from shapely.ops import substring

from common import DATA_DIR, GTFS_DIR, to_latlon, to_metric

NS = {"k": "http://www.opengis.net/kml/2.2"}
K = "{http://www.opengis.net/kml/2.2}"
UMBRAL_PARADERO_M = 30   # advertencia si un paradero queda mas lejos del trazado
PROV_NS = uuid.UUID("6f1c2a52-6a0e-4c35-9a52-0b6d1f3c0a41")  # ids de proveniencia estables


# ---------------------------------------------------------------- lectura del KML

def color_de_linea(root, placemark) -> str | None:
    """Color hexadecimal RRGGBB del estilo de la linea (KML guarda aabbggrr)."""
    url = (placemark.findtext("k:styleUrl", namespaces=NS) or "").lstrip("#")
    estilos = {s.get("id"): s for s in root.iter(K + "Style")}
    mapas = {m.get("id"): m for m in root.iter(K + "StyleMap")}
    if url in mapas:
        for par in mapas[url].findall("k:Pair", NS):
            if par.findtext("k:key", namespaces=NS) == "normal":
                url = par.findtext("k:styleUrl", namespaces=NS).lstrip("#")
    estilo = estilos.get(url)
    color = estilo.findtext(".//k:LineStyle/k:color", namespaces=NS) if estilo is not None else None
    if not color or len(color) != 8:
        return None
    _, b, g, r = color[0:2], color[2:4], color[4:6], color[6:8]
    return (r + g + b).upper()


def leer_kml(ruta: Path, campos: dict):
    root = ET.parse(ruta).getroot()
    lineas, puntos = [], []
    for pm in root.iter(K + "Placemark"):
        nombre = (pm.findtext("k:name", namespaces=NS) or "").strip()
        ls = pm.find(".//k:LineString/k:coordinates", NS)
        if ls is not None:
            coords = [tuple(map(float, c.split(",")[:2]))[::-1] for c in ls.text.split()]
            lineas.append({"nombre": nombre, "coords": coords, "color": color_de_linea(root, pm)})
            continue
        pt = pm.find(".//k:Point/k:coordinates", NS)
        if pt is None:
            continue
        lon, lat = map(float, pt.text.strip().split(",")[:2])
        datos = {d.get("name"): (d.findtext("k:value", namespaces=NS) or "").strip()
                 for d in pm.findall(".//k:Data", NS)}
        puntos.append({"nombre": nombre, "lat": lat, "lon": lon,
                       **{k: (datos.get(v) or None) for k, v in campos.items()}})
    doc = root.find("k:Document", NS)
    meta = {"nombre": (doc.findtext("k:name", namespaces=NS) or "").strip(),
            "descripcion": (doc.findtext("k:description", namespaces=NS) or "").strip()}
    return meta, lineas, puntos


# ---------------------------------------------------------------- utilidades

def slug(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").upper()


def hhmmss(segundos: float) -> str:
    s = int(round(segundos))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def escribir(carpeta: Path, nombre: str, filas: list[dict]):
    with open(carpeta / nombre, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(filas)


def prov_id(*partes) -> str:
    return str(uuid.uuid5(PROV_NS, "|".join(map(str, partes))))


# ---------------------------------------------------------------- construccion

def construir(cfg: dict, ruta_cfg: Path):
    feed, ag, rt, sup = cfg["feed"], cfg["agency"], cfg["route"], cfg["supuestos"]
    fuente = cfg["fuente_oficial"]
    kml_path = DATA_DIR / fuente["kml"]
    meta, lineas, puntos = leer_kml(kml_path, fuente["campos_paradero"])
    advertencias = []

    # --- trazado: la (unica) linea del KML
    if len(lineas) != 1:
        raise SystemExit(f"Se esperaba una linea en el KML y hay {len(lineas)}")
    linea_kml = lineas[0]
    x, y = to_metric(*np.array(linea_kml["coords"]).T)
    trazado = shapely.LineString(np.c_[x, y])
    cierre_m = float(shapely.Point(x[0], y[0]).distance(shapely.Point(x[-1], y[-1])))
    circular = rt.get("es_circular", False)
    if circular and cierre_m > 50:
        advertencias.append(f"Ruta marcada circular pero el trazado no cierra ({cierre_m:.0f} m)")

    # --- route_id oficial: el ID_RUTA que comparten los paraderos
    ids_ruta = {p["route_id"] for p in puntos if p.get("route_id")}
    if len(ids_ruta) != 1:
        raise SystemExit(f"Los paraderos no comparten un unico ID_RUTA: {ids_ruta}")
    route_id = ids_ruta.pop()

    # --- paraderos: ids, posicion sobre el trazado y orden
    pts = shapely.points(*to_metric([p["lat"] for p in puntos], [p["lon"] for p in puntos]))
    for p, pt in zip(puntos, pts):
        p["m"] = float(trazado.project(pt))
        p["dist_trazado_m"] = float(trazado.distance(pt))
        p["id_generado"] = not p.get("stop_id")
        if p["id_generado"]:
            p["stop_id"] = "KML-" + slug(p["nombre"])
        if p["dist_trazado_m"] > UMBRAL_PARADERO_M:
            advertencias.append(f"Paradero {p['stop_id']} a {p['dist_trazado_m']:.0f} m del trazado")
    ids = [p["stop_id"] for p in puntos]
    if len(ids) != len(set(ids)):
        raise SystemExit("stop_id repetidos en el KML")

    # En un circuito el trazado empieza en cualquier punto: se rota para que empiece en el
    # paradero numero 1 (o el de menor numero), y asi el orden sigue NRO_PARADA.
    numerados = [p for p in puntos if p.get("orden")]
    primero = min(numerados, key=lambda p: int(p["orden"])) if numerados else None
    if circular and primero is not None and 0 < primero["m"] < trazado.length:
        corte = primero["m"]
        a = substring(trazado, corte, trazado.length)
        b = substring(trazado, 0, corte)
        trazado = shapely.LineString(list(a.coords) + list(b.coords)[1:])
        for p, pt in zip(puntos, pts):
            p["m"] = float(trazado.project(pt))
        primero["m"] = 0.0
    puntos.sort(key=lambda p: p["m"])

    # Coherencia entre el orden sobre el trazado y NRO_PARADA.
    orden_oficial = [int(p["orden"]) for p in puntos if p.get("orden")]
    inversiones = sum(1 for a, b in zip(orden_oficial, orden_oficial[1:]) if b < a)
    if inversiones:
        advertencias.append(f"{inversiones} paraderos fuera del orden NRO_PARADA sobre el trazado")

    # --- ids estables y proveniencia
    shape_id = f"{route_id}_KML"
    trip_id = f"{route_id}_{'CIRCULAR' if circular else 'IDA'}"
    service_id = sup["calendario"]["valor"]["service_id"]
    p_kml = prov_id(fuente["source_id"], feed["version"])
    p_sup = prov_id("supuestos", ruta_cfg.name, feed["version"])

    # --- stop_times con tiempos supuestos
    v_ms = sup["velocidad_comercial_kmh"]["valor"] / 3.6
    parada_s = sup["tiempo_detenido_s"]["valor"]
    secuencia = list(puntos) + ([dict(puntos[0], m=trazado.length)] if circular else [])
    stop_times, t = [], 0.0
    for i, p in enumerate(secuencia):
        if i:
            t += (p["m"] - secuencia[i - 1]["m"]) / v_ms + parada_s
        llegada = t
        salida = t if i == len(secuencia) - 1 else t + parada_s
        stop_times.append({
            "trip_id": trip_id, "arrival_time": hhmmss(llegada), "departure_time": hhmmss(salida),
            "stop_id": p["stop_id"], "stop_sequence": i + 1, "timepoint": 0,
            "shape_dist_traveled": round(p["m"], 1),
        })
    duracion_s = t

    # --- shape a puntos con distancia acumulada
    cx, cy = np.array(trazado.coords).T
    lat, lon = to_latlon(cx, cy)
    dist = np.r_[0, np.cumsum(np.hypot(np.diff(cx), np.diff(cy)))]
    shapes = [{"shape_id": shape_id, "shape_pt_lat": round(a, 6), "shape_pt_lon": round(b, 6),
               "shape_pt_sequence": i + 1, "shape_dist_traveled": round(d, 1)}
              for i, (a, b, d) in enumerate(zip(lat, lon, dist))]

    # --- tablas GTFS
    tablas = {
        "agency.txt": [{"agency_id": ag["agency_id"], "agency_name": ag["agency_name"],
                        "agency_url": sup["agency_url"]["valor"],
                        "agency_timezone": ag["agency_timezone"], "agency_lang": ag["agency_lang"]}],
        "routes.txt": [{"route_id": route_id, "agency_id": ag["agency_id"],
                        "route_short_name": rt["route_short_name"],
                        "route_long_name": sup["route_long_name"]["valor"],
                        "route_type": rt["route_type"],
                        "route_color": linea_kml["color"] or "",
                        "route_text_color": "FFFFFF" if linea_kml["color"] else ""}],
        "stops.txt": [{"stop_id": p["stop_id"],
                       "stop_code": p["stop_id"] if not p["id_generado"] else "",
                       "stop_name": p["direccion"] or p["nombre"],
                       "stop_desc": (f"Parada {p['orden']}" if p.get("orden") else p["nombre"])
                                    + (f", orientacion {p['orientacion']}" if p.get("orientacion") else ""),
                       "stop_lat": round(p["lat"], 6), "stop_lon": round(p["lon"], 6),
                       "location_type": 0, "wheelchair_boarding": 0} for p in puntos],
        "shapes.txt": shapes,
        "trips.txt": [{"route_id": route_id, "service_id": service_id, "trip_id": trip_id,
                       "trip_headsign": sup["trip_headsign"]["valor"], "direction_id": 0,
                       "shape_id": shape_id, "wheelchair_accessible": 0}],
        "stop_times.txt": stop_times,
        "calendar.txt": [{"service_id": service_id,
                          **{d: int(d in sup["calendario"]["valor"]["dias"])
                             for d in ["monday", "tuesday", "wednesday", "thursday", "friday",
                                       "saturday", "sunday"]},
                          "start_date": feed["start_date"], "end_date": feed["end_date"]}],
        "frequencies.txt": [{"trip_id": trip_id, **f, "exact_times": 0}
                            for f in sup["frecuencias"]["valor"]],
        "feed_info.txt": [{"feed_publisher_name": feed["publisher_name"],
                           "feed_publisher_url": feed["publisher_url"], "feed_lang": feed["lang"],
                           "feed_start_date": feed["start_date"], "feed_end_date": feed["end_date"],
                           "feed_version": feed["version"]}],
    }

    salida = GTFS_DIR / feed["version"]
    salida.mkdir(parents=True, exist_ok=True)
    for nombre, filas in tablas.items():
        escribir(salida, nombre, filas)
    zip_path = salida / "gtfs.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre in tablas:
            z.write(salida / nombre, nombre)
    checksum = hashlib.sha256(zip_path.read_bytes()).hexdigest()

    # --- proveniencia (tabla data_provenance del esquema transport_network)
    ahora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    proveniencia = {
        "feed_version": {"feed_id": feed["feed_id"], "version": feed["version"],
                         "checksum_sha256": checksum, "generado_en": ahora},
        "data_provenance": [
            {"provenance_id": p_kml, "source_id": fuente["source_id"],
             "source_ref": fuente["kml"], "data_class": "OFFICIAL", "method": "GEOJSON_DERIVED",
             "confidence": "HIGH", "notes": fuente["descripcion"]},
            {"provenance_id": p_sup, "source_id": "supuestos_configuracion",
             "source_ref": f"config/{ruta_cfg.name}", "data_class": "ASSUMED",
             "method": "EXPERT_ESTIMATE", "confidence": "LOW",
             "notes": "; ".join(f"{k}: {v['motivo']}" for k, v in sup.items())},
        ],
        "aplica_a": {
            p_kml: [f"stop:{p['stop_id']}" for p in puntos] + [f"shape:{shape_id}"],
            p_sup: [f"trip:{trip_id}"] + [f"frequency:{trip_id}@{f['start_time']}"
                                          for f in sup["frecuencias"]["valor"]],
        },
        "supuestos": {k: v for k, v in sup.items()},
    }
    with open(salida / "provenance.json", "w", encoding="utf-8") as f:
        json.dump(proveniencia, f, ensure_ascii=False, indent=2)

    reporte = {
        "kml": meta, "route_id": route_id, "shape_id": shape_id, "trip_id": trip_id,
        "longitud_trazado_m": round(trazado.length, 1), "cierre_trazado_m": round(cierre_m, 1),
        "paraderos": len(puntos), "paraderos_id_generado": [p["stop_id"] for p in puntos
                                                            if p["id_generado"]],
        "dist_paradero_trazado_m": {"max": round(max(p["dist_trazado_m"] for p in puntos), 1),
                                    "mediana": round(float(np.median([p["dist_trazado_m"]
                                                                      for p in puntos])), 1)},
        "duracion_vuelta_supuesta_min": round(duracion_s / 60, 1),
        "advertencias": advertencias,
    }
    with open(salida / "reporte.json", "w", encoding="utf-8") as f:
        json.dump(reporte, f, ensure_ascii=False, indent=2)
    return salida, reporte


def main():
    ruta_cfg = Path(sys.argv[1] if len(sys.argv) > 1 else "config/ruta_041.json")
    cfg = json.loads(ruta_cfg.read_text(encoding="utf-8"))
    salida, rep = construir(cfg, ruta_cfg)
    print(f"GTFS {cfg['feed']['version']} -> {salida}")
    print(json.dumps(rep, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
