"""
Constructor del GTFS estatico de las rutas alimentadoras a partir de sus fuentes oficiales (KML).

Un solo feed con todas las rutas de config/feed.json; cada ruta tiene su configuracion en
config/rutas/<ruta>.json con el mismo formato. Trazados y paraderos salen solo del KML. La
operacion (horario, frecuencias y duracion de la vuelta) sale de la calibracion con telemetria
(calibrar_con_telemetria.py, data_class OBSERVED) para las rutas que aparecen en ella; lo demas
(calendario, rotulos, y la operacion de las rutas sin telemetria) sale de los 'supuestos'
(comunes en feed.json, propios en cada ruta) y queda registrado como ASSUMED en la proveniencia.

Reglas por ruta:
  - Paraderos propios: los puntos del KML con ID_GFLOTA igual al de la ruta. De ellos sale el
    route_id (ID_RUTA, debe ser unico) y el orden oficial (NRO_PARADA).
  - Paraderos compartidos: puntos del KML asignados a otra ruta en el shapefile. Son parte del
    recorrido: se conservan con su ID_PARADER y su posicion sobre el trazado.
  - Puntos sin ID_PARADER: se conservan con un id 'KML-' + nombre normalizado.
  - En un circuito el trazado se rota para empezar en el paradero propio de menor NRO_PARADA.

Entre rutas, un mismo stop_id es una sola parada en stops.txt (se avisa si las posiciones no
coinciden). Un id generado que choca con otra posicion recibe el sufijo de la ruta.

Uso:
    python construir_gtfs.py config/feed.json

Salida (data/gtfs/<version>/):
    *.txt            archivos GTFS (agency, routes, stops, shapes, trips, stop_times,
                     calendar, frequencies, feed_info); los lee el modulo network del backend
    gtfs.zip         el feed empaquetado (determinista: mismo SHA-256 con las mismas entradas)
    provenance.json  registros data_provenance y a que entidades aplican
    reporte.json     metricas de construccion por ruta (paraderos, distancias, advertencias)
"""

from __future__ import annotations

import csv
import hashlib
import io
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
UMBRAL_MISMA_PARADA_M = 5  # un stop_id repetido entre rutas debe estar en el mismo lugar
PROV_NS = uuid.UUID("6f1c2a52-6a0e-4c35-9a52-0b6d1f3c0a41")  # ids de proveniencia estables
FECHA_ZIP = (1980, 1, 1, 0, 0, 0)
DIAS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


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


def csv_texto(filas: list[dict]) -> str:
    salida = io.StringIO()
    w = csv.DictWriter(salida, fieldnames=list(filas[0].keys()), lineterminator="\n")
    w.writeheader()
    w.writerows(filas)
    return salida.getvalue()


def prov_id(*partes) -> str:
    return str(uuid.uuid5(PROV_NS, "|".join(map(str, partes))))


def distancia_m(a: dict, b: dict) -> float:
    (x1, x2), (y1, y2) = to_metric([a["lat"], b["lat"]], [a["lon"], b["lon"]])
    return float(np.hypot(x2 - x1, y2 - y1))


# ---------------------------------------------------------------- una ruta

def construir_ruta(cfg: dict, cfg_ruta: dict, nombre_cfg: str, calibracion: dict | None) -> dict:
    """Tablas y metricas de una ruta. Los stop_id aun no estan resueltos entre rutas."""
    feed, rt = cfg["feed"], cfg_ruta["route"]
    sup = {**cfg["supuestos"], **cfg_ruta.get("supuestos", {})}
    fuente = cfg_ruta["fuente_oficial"]
    meta, lineas, puntos = leer_kml(DATA_DIR / fuente["kml"], cfg["campos_paradero"])
    advertencias = []

    # --- trazado: la (unica) linea del KML
    if len(lineas) != 1:
        raise SystemExit(f"{fuente['kml']}: se esperaba una linea y hay {len(lineas)}")
    linea_kml = lineas[0]
    if linea_kml["nombre"] != rt["id_gflota"]:
        advertencias.append(f"La linea del KML se llama {linea_kml['nombre']!r}, no {rt['id_gflota']!r}")
    x, y = to_metric(*np.array(linea_kml["coords"]).T)
    trazado = shapely.LineString(np.c_[x, y])
    cierre_m = float(shapely.Point(x[0], y[0]).distance(shapely.Point(x[-1], y[-1])))
    circular = rt.get("es_circular", False)
    if circular and cierre_m > 50:
        advertencias.append(f"Ruta marcada circular pero el trazado no cierra ({cierre_m:.0f} m)")

    # --- paraderos propios, compartidos y sin datos
    for p in puntos:
        if p.get("id_flota") == rt["id_gflota"]:
            p["tipo"] = "propio"
        elif p.get("stop_id"):
            p["tipo"] = "compartido"
        else:
            p["tipo"] = "sin_datos"
    propios = [p for p in puntos if p["tipo"] == "propio"]
    ids_ruta = {p["route_id"] for p in propios if p.get("route_id")}
    if len(ids_ruta) != 1:
        raise SystemExit(f"{fuente['kml']}: los paraderos propios (ID_GFLOTA {rt['id_gflota']}) "
                         f"no comparten un unico ID_RUTA: {ids_ruta}")
    route_id = ids_ruta.pop()

    # --- ids, posicion sobre el trazado y orden
    pts = shapely.points(*to_metric([p["lat"] for p in puntos], [p["lon"] for p in puntos]))
    for p, pt in zip(puntos, pts):
        p["m"] = float(trazado.project(pt))
        p["dist_trazado_m"] = float(trazado.distance(pt))
        p["id_generado"] = not p.get("stop_id")
        if p["id_generado"]:
            p["stop_id"] = "KML-" + slug(p["nombre"])
        if p["dist_trazado_m"] > UMBRAL_PARADERO_M:
            advertencias.append(f"Paradero {p['stop_id']} ({p['tipo']}) a {p['dist_trazado_m']:.0f} m del trazado")
    ids = [p["stop_id"] for p in puntos]
    if len(ids) != len(set(ids)):
        raise SystemExit(f"{fuente['kml']}: stop_id repetidos")

    # En un circuito el trazado empieza en cualquier punto: se rota para que empiece en el
    # paradero propio numero 1 (o el de menor numero), y asi el orden sigue NRO_PARADA.
    numerados = [p for p in propios if p.get("orden")]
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

    # Coherencia entre el orden sobre el trazado y NRO_PARADA (solo paraderos propios: el numero
    # de un paradero compartido es el de su otra ruta).
    orden_oficial = [int(p["orden"]) for p in puntos if p["tipo"] == "propio" and p.get("orden")]
    inversiones = sum(1 for a, b in zip(orden_oficial, orden_oficial[1:]) if b < a)
    if inversiones:
        advertencias.append(f"{inversiones} paraderos fuera del orden NRO_PARADA sobre el trazado")

    # --- shape a puntos con distancia acumulada
    shape_id = f"{route_id}_KML"
    cx, cy = np.array(trazado.coords).T
    lat, lon = to_latlon(cx, cy)
    dist = np.r_[0, np.cumsum(np.hypot(np.diff(cx), np.diff(cy)))]
    shapes = [{"shape_id": shape_id, "shape_pt_lat": round(a, 6), "shape_pt_lon": round(b, 6),
               "shape_pt_sequence": i + 1, "shape_dist_traveled": round(d, 1)}
              for i, (a, b, d) in enumerate(zip(lat, lon, dist))]

    # --- operacion observada con telemetria (si la ruta esta en la calibracion)
    obs = (calibracion or {}).get("rutas", {}).get(rt["id_gflota"])
    if obs is not None:
        for k in ("frecuencias", "velocidad_comercial_kmh", "tiempo_detenido_s"):
            sup.pop(k, None)

    return {
        "obs": obs,
        "nombre_cfg": nombre_cfg, "cfg": cfg_ruta, "sup": sup, "meta": meta, "route_id": route_id,
        "shape_id": shape_id, "trip_id": f"{route_id}_{'CIRCULAR' if circular else 'IDA'}",
        "circular": circular, "linea": linea_kml, "trazado": trazado, "puntos": puntos,
        "shapes": shapes, "cierre_m": cierre_m, "advertencias": advertencias,
    }


def stop_times_de(r: dict) -> tuple[list[dict], float]:
    """stop_times por distancia sobre el trazado: con la vuelta observada (que ya incluye las
    detenciones) si la ruta esta calibrada; si no, con la velocidad y el tiempo detenido supuestos."""
    sup, puntos = r["sup"], r["puntos"]
    if r["obs"] is not None:
        v_ms = r["trazado"].length / (r["obs"]["vuelta_observada_min_mediana"] * 60)
        parada_s = 0
    else:
        v_ms = sup["velocidad_comercial_kmh"]["valor"] / 3.6
        parada_s = sup["tiempo_detenido_s"]["valor"]
    secuencia = list(puntos) + ([dict(puntos[0], m=r["trazado"].length)] if r["circular"] else [])
    filas, t = [], 0.0
    for i, p in enumerate(secuencia):
        if i:
            t += (p["m"] - secuencia[i - 1]["m"]) / v_ms + parada_s
        salida = t if i == len(secuencia) - 1 else t + parada_s
        filas.append({
            "trip_id": r["trip_id"], "arrival_time": hhmmss(t), "departure_time": hhmmss(salida),
            "stop_id": p["stop_id"], "stop_sequence": i + 1, "timepoint": 0,
            "shape_dist_traveled": round(p["m"], 1),
        })
    return filas, t


def fila_parada(p: dict, r: dict) -> dict:
    if p["tipo"] == "propio" and p.get("orden"):
        desc = f"Parada {p['orden']}"
    elif p["tipo"] == "compartido":
        desc = f"Paradero de la ruta {p.get('route_id') or 'sin ID_RUTA'}"
    else:
        desc = p["nombre"]
    if p.get("orientacion"):
        desc += f", orientacion {p['orientacion']}"
    return {"stop_id": p["stop_id"], "stop_code": "" if p["id_generado"] else p["stop_id"],
            "stop_name": p["direccion"] or p["nombre"], "stop_desc": desc,
            "stop_lat": round(p["lat"], 6), "stop_lon": round(p["lon"], 6),
            "location_type": 0, "wheelchair_boarding": 0}


# ---------------------------------------------------------------- feed

def resolver_paradas(rutas: list[dict]) -> tuple[dict[str, dict], list[str]]:
    """Une las paradas de todas las rutas: un stop_id es una parada. Devuelve stops por id."""
    paradas: dict[str, tuple[dict, dict]] = {}  # stop_id -> (punto, ruta)
    avisos = []
    for r in rutas:
        corto = r["cfg"]["route"]["route_short_name"]
        for p in r["puntos"]:
            previo = paradas.get(p["stop_id"])
            if previo is None:
                paradas[p["stop_id"]] = (p, r)
                continue
            d = distancia_m(previo[0], p)
            if d <= UMBRAL_MISMA_PARADA_M:
                # Misma parada: la descripcion la da la ruta duena del paradero.
                if p["tipo"] == "propio" and previo[0]["tipo"] != "propio":
                    paradas[p["stop_id"]] = (p, r)
                continue
            if p["id_generado"]:
                nuevo = f"{p['stop_id']}-{corto}"
                avisos.append(f"{p['stop_id']} de la ruta {corto} esta a {d:.0f} m del mismo id en otra "
                              f"ruta: se renombra {nuevo}")
                p["stop_id"] = nuevo
                paradas[nuevo] = (p, r)
            else:
                avisos.append(f"ID_PARADER {p['stop_id']} aparece en dos posiciones a {d:.0f} m "
                              f"(ruta {corto}); se usa la primera")
    return {sid: fila_parada(p, r) for sid, (p, r) in paradas.items()}, avisos


def construir(cfg: dict, base_cfg: Path):
    feed, ag, sup_comun = cfg["feed"], cfg["agency"], cfg["supuestos"]
    calibracion, cal_sha = None, None
    if cfg.get("calibracion"):
        ruta_cal = DATA_DIR / cfg["calibracion"]
        cal_sha = hashlib.sha256(ruta_cal.read_bytes()).hexdigest()
        calibracion = json.loads(ruta_cal.read_text(encoding="utf-8"))
    rutas = []
    for nombre in cfg["rutas"]:
        cfg_ruta = json.loads((base_cfg / nombre).read_text(encoding="utf-8"))
        rutas.append(construir_ruta(cfg, cfg_ruta, nombre, calibracion))
    cortos = [r["cfg"]["route"]["route_short_name"] for r in rutas]
    if len(cortos) != len(set(cortos)) or len({r["route_id"] for r in rutas}) != len(rutas):
        raise SystemExit("route_short_name o route_id repetidos entre rutas")

    stops, avisos_paradas = resolver_paradas(rutas)
    service_id = sup_comun["calendario"]["valor"]["service_id"]
    routes, trips, stop_times, shapes, frecuencias = [], [], [], [], []
    for r in rutas:
        rt, sup = r["cfg"]["route"], r["sup"]
        routes.append({"route_id": r["route_id"], "agency_id": ag["agency_id"],
                       "route_short_name": rt["route_short_name"],
                       "route_long_name": sup["route_long_name"]["valor"],
                       "route_type": rt["route_type"],
                       "route_color": r["linea"]["color"] or "",
                       "route_text_color": "FFFFFF" if r["linea"]["color"] else ""})
        trips.append({"route_id": r["route_id"], "service_id": service_id, "trip_id": r["trip_id"],
                      "trip_headsign": sup["trip_headsign"]["valor"], "direction_id": 0,
                      "shape_id": r["shape_id"], "wheelchair_accessible": 0})
        filas, r["duracion_s"] = stop_times_de(r)
        stop_times += filas
        shapes += r["shapes"]
        r["frecuencias"] = r["obs"]["frecuencias"] if r["obs"] is not None else sup["frecuencias"]["valor"]
        frecuencias += [{"trip_id": r["trip_id"], **f, "exact_times": 0} for f in r["frecuencias"]]

    tablas = {
        "agency.txt": [{"agency_id": ag["agency_id"], "agency_name": ag["agency_name"],
                        "agency_url": sup_comun["agency_url"]["valor"],
                        "agency_timezone": ag["agency_timezone"], "agency_lang": ag["agency_lang"]}],
        "routes.txt": routes,
        "stops.txt": list(stops.values()),
        "shapes.txt": shapes,
        "trips.txt": trips,
        "stop_times.txt": stop_times,
        "calendar.txt": [{"service_id": service_id,
                          **{d: int(d in sup_comun["calendario"]["valor"]["dias"]) for d in DIAS},
                          "start_date": feed["start_date"], "end_date": feed["end_date"]}],
        "frequencies.txt": frecuencias,
        "feed_info.txt": [{"feed_publisher_name": feed["publisher_name"],
                           "feed_publisher_url": feed["publisher_url"], "feed_lang": feed["lang"],
                           "feed_start_date": feed["start_date"], "feed_end_date": feed["end_date"],
                           "feed_version": feed["version"]}],
    }

    salida = GTFS_DIR / feed["version"]
    salida.mkdir(parents=True, exist_ok=True)
    textos = {nombre: csv_texto(filas) for nombre, filas in tablas.items()}
    for nombre, texto in textos.items():
        (salida / nombre).write_text(texto, encoding="utf-8", newline="")
    zip_path = salida / "gtfs.zip"
    with zipfile.ZipFile(zip_path, "w") as z:
        for nombre in sorted(textos):
            info = zipfile.ZipInfo(nombre, date_time=FECHA_ZIP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, textos[nombre].encode("utf-8"), compresslevel=9)
    checksum = hashlib.sha256(zip_path.read_bytes()).hexdigest()

    # --- proveniencia (tabla data_provenance del esquema transport_network)
    registros, aplica_a, supuestos = [], {}, {}
    for r in rutas:
        fuente, corto = r["cfg"]["fuente_oficial"], r["cfg"]["route"]["route_short_name"]
        p_kml = prov_id(fuente["source_id"], feed["version"])
        p_sup = prov_id("supuestos", r["nombre_cfg"], feed["version"])
        registros += [
            {"provenance_id": p_kml, "source_id": fuente["source_id"], "source_ref": fuente["kml"],
             "data_class": "OFFICIAL", "method": "GEOJSON_DERIVED", "confidence": "HIGH",
             "notes": fuente["descripcion"]},
            {"provenance_id": p_sup, "source_id": "supuestos_configuracion",
             "source_ref": f"config/feed.json + config/{r['nombre_cfg']}", "data_class": "ASSUMED",
             "method": "EXPERT_ESTIMATE", "confidence": "LOW",
             "notes": "; ".join(f"{k}: {v['motivo']}" for k, v in r["sup"].items())},
        ]
        aplica_a[p_kml] = [f"stop:{p['stop_id']}" for p in r["puntos"]] + [f"shape:{r['shape_id']}"]
        frec_ids = [f"frequency:{r['trip_id']}@{f['start_time']}" for f in r["frecuencias"]]
        aplica_a[p_sup] = [f"route:{r['route_id']}", f"trip:{r['trip_id']}"]
        if r["obs"] is not None:
            p_obs = prov_id("calibracion", calibracion["id"], r["nombre_cfg"], feed["version"])
            o = r["obs"]
            registros.append(
                {"provenance_id": p_obs, "source_id": calibracion["fuente"]["source_id"],
                 "source_ref": f"{cfg['calibracion']} (sha256 {cal_sha})", "data_class": "OBSERVED",
                 "method": "CALIBRATED_FROM_AVL", "confidence": "MEDIUM",
                 "notes": (f"Horario, frecuencias y vuelta de {o['despachos']} despachos en {len(o['dias'])} dias "
                           f"{calibracion['tipo_dia']}es ({o['dias'][0]} a {o['dias'][-1]}); "
                           f"{calibracion['fuente']['descripcion']}")})
            aplica_a[p_obs] = [f"trip:{r['trip_id']}"] + frec_ids
        else:
            aplica_a[p_sup] += frec_ids
        supuestos[corto] = r["sup"]
    proveniencia = {
        "feed_version": {"feed_id": feed["feed_id"], "version": feed["version"],
                         "checksum_sha256": checksum,
                         "calibracion": {"archivo": cfg["calibracion"], "sha256": cal_sha} if calibracion else None,
                         "generado_en": datetime.now(timezone.utc).isoformat(timespec="seconds")},
        "data_provenance": registros,
        "aplica_a": aplica_a,
        "supuestos": supuestos,
    }
    (salida / "provenance.json").write_text(json.dumps(proveniencia, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8", newline="\n")

    reporte = {"version": feed["version"], "checksum_sha256": checksum, "paradas": len(stops),
               "advertencias_paradas": avisos_paradas, "rutas": {}}
    for r in rutas:
        pts = r["puntos"]
        reporte["rutas"][r["cfg"]["route"]["route_short_name"]] = {
            "kml": r["meta"], "route_id": r["route_id"], "id_gflota": r["cfg"]["route"]["id_gflota"],
            "shape_id": r["shape_id"], "trip_id": r["trip_id"],
            "longitud_trazado_m": round(r["trazado"].length, 1), "cierre_trazado_m": round(r["cierre_m"], 1),
            "paraderos": len(pts),
            "paraderos_por_tipo": {t: sum(1 for p in pts if p["tipo"] == t) for t in ("propio", "compartido", "sin_datos")},
            "paraderos_compartidos": [{"stop_id": p["stop_id"], "id_ruta": p.get("route_id")}
                                      for p in pts if p["tipo"] == "compartido"],
            "paraderos_id_generado": [p["stop_id"] for p in pts if p["id_generado"]],
            "dist_paradero_trazado_m": {"max": round(max(p["dist_trazado_m"] for p in pts), 1),
                                        "mediana": round(float(np.median([p["dist_trazado_m"] for p in pts])), 1)},
            "operacion": "OBSERVED" if r["obs"] is not None else "ASSUMED",
            "duracion_vuelta_min": round(r["duracion_s"] / 60, 1),
            "frecuencias": [f"{f['start_time'][:5]}-{f['end_time'][:5]} cada {f['headway_secs'] // 60} min" for f in r["frecuencias"]],
            "advertencias": r["advertencias"],
        }
    (salida / "reporte.json").write_text(json.dumps(reporte, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8", newline="\n")
    return salida, reporte


def main():
    ruta_cfg = Path(sys.argv[1] if len(sys.argv) > 1 else "config/feed.json")
    cfg = json.loads(ruta_cfg.read_text(encoding="utf-8"))
    salida, rep = construir(cfg, ruta_cfg.parent)
    print(f"GTFS {cfg['feed']['version']} -> {salida} (sha256 {rep['checksum_sha256']})")
    print(f"{rep['paradas']} paradas en {len(rep['rutas'])} rutas")
    for corto, r in rep["rutas"].items():
        print(f"  {corto}: route_id {r['route_id']}, {r['paraderos']} paraderos {r['paraderos_por_tipo']}, "
              f"{r['longitud_trazado_m'] / 1000:.1f} km, vuelta {r['duracion_vuelta_min']} min ({r['operacion']}), "
              f"{len(r['advertencias'])} advertencias")
        for a in r["advertencias"]:
            print(f"      - {a}")
    for a in rep["advertencias_paradas"]:
        print(f"  * {a}")


if __name__ == "__main__":
    main()
