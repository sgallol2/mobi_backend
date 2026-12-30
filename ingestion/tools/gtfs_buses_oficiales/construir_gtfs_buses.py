"""
Construye un GTFS de buses con recorridos y paraderos oficiales (capas de la Alcaldia de Medellin y
del Metro) para las rutas que no estan en otro feed. La operacion es la observada con telemetria en
las rutas de 'calibracion', la de los actos en las de 'resoluciones' y 'fichas', y supuesta en las demas.

Cada sentido de una ruta es un viaje por frecuencias. Los paraderos se ubican sobre el recorrido
respetando su orden oficial (NRO_PARADA); la capa del Metro no trae orden y se usa la posicion mas
cercana. Las horas salen de la distancia y de la velocidad (la observada: largo de los dos sentidos
entre la mediana de la vuelta; la medida en las mismas calles; o la supuesta).

Salidas en ingestion/data/gtfs/<version>/:
  gtfs.zip         zip determinista
  provenance.json  registros data_provenance (OFFICIAL la geometria; la operacion, OBSERVED, OFFICIAL o ASSUMED)
  reporte.json     por sentido: paraderos, largo, duracion y advertencias

Y registra el feed en infra/otp/versions.json. Requiere el entorno de gtfs_alimentadoras.

Uso:
  ..\\gtfs_alimentadoras\\.venv\\Scripts\\python construir_gtfs_buses.py config\\buses_zona_piloto.json
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
import uuid
from datetime import date, datetime, timezone
from itertools import permutations
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from shapely.ops import linemerge

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / d) for d in ("routing_data", "gtfs_metro")]
from festivos_colombia import festivos  # noqa: E402
from comun import DATA_DIR, ErrorDatos, cargar_versiones, ejecutar, guardar_versiones, ruta_repo, sha256  # noqa: E402
from derivar_gtfs_metro import csv_bytes, zip_determinista  # noqa: E402

PROV_NS = uuid.UUID("6f1c2a52-6a0e-4c35-9a52-0b6d1f3c0a41")  # el mismo de tools/gtfs_alimentadoras
DIAS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
PASO_M = 5             # resolucion para ubicar paraderos sobre el recorrido
HUECO_MAX_M = 100      # hueco entre partes de un recorrido que se une sin advertir
PARADERO_MAX_M = 50    # distancia de un paradero al recorrido que se advierte
SERVICIOS = {"laboral": ("LABORAL", DIAS[:5]), "sabado": ("SABADO", DIAS[5:6]), "domingo_festivo": ("DOMINGO", DIAS[6:])}
SENTIDOS = {"Origen-Destino": 0, "Destino-Origen": 1}

# Se trabaja en metros: la capa de la Alcaldia ya viene en EPSG:9377 (origen nacional).
A_METROS = Transformer.from_crs("EPSG:4326", "EPSG:9377", always_xy=True)
A_LONLAT = Transformer.from_crs("EPSG:9377", "EPSG:4326", always_xy=True)


def leer(ruta: str) -> list[dict]:
    return json.loads((DATA_DIR / ruta).read_text(encoding="utf-8"))["features"]


def slug(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").upper()


def hhmmss(segundos: float) -> str:
    s = int(round(segundos))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def json_compacto(contenido: dict) -> str:
    """JSON con sangria, salvo las listas de textos, que van en una sola linea."""
    texto = json.dumps(contenido, ensure_ascii=False, indent=2)
    cadena = r'"(?:[^"\\]|\\.)*"'
    return re.sub(rf"\[\s+{cadena}(?:,\s+{cadena})*\s+\]",
                  lambda m: json.dumps(json.loads(m[0]), ensure_ascii=False), texto) + "\n"


def unir(partes: list, avisos: list[str]) -> shapely.LineString:
    """Una sola linea a partir de las partes, en el orden que deja menos huecos (la capa a veces
    las trae desordenadas). No cambia el sentido de ninguna."""
    if len(partes) > 1:
        unida = linemerge(shapely.MultiLineString([[c[:2] for c in p] for p in partes]), directed=True)
        partes = [list(g.coords) for g in getattr(unida, "geoms", [unida])]
        if len(partes) > 6:
            raise ErrorDatos(f"recorrido en {len(partes)} partes: revisar la capa")
        partes = min(permutations(partes), key=lambda ps: sum(np.hypot(b[0][0] - a[-1][0], b[0][1] - a[-1][1])
                                                              for a, b in zip(ps, ps[1:])))
    coords = [tuple(c[:2]) for c in partes[0]]
    for p in partes[1:]:
        hueco = float(np.hypot(p[0][0] - coords[-1][0], p[0][1] - coords[-1][1]))
        if hueco > HUECO_MAX_M:
            avisos.append(f"recorrido en partes con un hueco de {hueco:.0f} m, unido en linea recta")
        coords += [tuple(c[:2]) for c in p]
    return shapely.LineString(coords)


def ubicar(linea: shapely.LineString, xy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Metro sobre la linea de cada paradero, sin retroceder: minimiza la suma de distancias al
    cuadrado (programacion dinamica), para que un recorrido que pasa dos veces por una calle no
    invierta el orden."""
    m = np.linspace(0, linea.length, max(2, int(linea.length / PASO_M) + 1))
    muestras = shapely.get_coordinates(shapely.line_interpolate_point(linea, m))
    costo = ((xy[:, None, :] - muestras[None]) ** 2).sum(axis=2)
    acum, previos = costo[0], []
    for fila in costo[1:]:
        minimo = np.minimum.accumulate(acum)
        previos.append(np.maximum.accumulate(np.where(acum == minimo, np.arange(len(m)), 0)))
        acum = fila + minimo
    k = [int(np.argmin(acum))]
    for previo in reversed(previos):
        k.append(int(previo[k[-1]]))
    k = np.array(k[::-1])
    return m[k], np.sqrt(costo[np.arange(len(xy)), k])


def sentidos_alcaldia(cfg: dict) -> list[dict]:
    pedidas = set(cfg["id_ruta"])
    paraderos: dict = {}
    for f in leer(cfg["paraderos"]):
        p = f["properties"]
        if str(p["id_ruta"]) in pedidas:
            paraderos.setdefault((str(p["id_ruta"]), p["recorrido"]), []).append({
                "stop_id": f"AM-{p['id_paradero']}", "orden": p["nro_parada"],
                "nombre": p["nombre"] or p["direccion"], "xy": f["geometry"]["coordinates"][:2]})
    salida = []
    for f in leer(cfg["rutas"]):
        p, g = f["properties"], f["geometry"]
        if p["id_ruta"] not in pedidas:
            continue
        salida.append({
            "fuente": cfg["source_id"], "route_id": p["id_ruta"], "corto": p["codigo"], "largo": p["nombre"],
            "empresa": p["empresa"], "sentido": SENTIDOS[p["recorrido"]], "destino": None,
            "partes": [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"],
            "paradas": sorted(paraderos.get((p["id_ruta"], p["recorrido"]), []), key=lambda s: s["orden"])})
    return salida


def sentidos_metro(cfg: dict) -> list[dict]:
    a_m = lambda c: list(A_METROS.transform(c[0], c[1]))  # noqa: E731
    paradas: dict = {}
    for f in leer(cfg["paraderos"]):
        p = f["properties"]
        if p["ruta"] in cfg["ruta"]:
            lon, lat = f["geometry"]["coordinates"][:2]
            paradas.setdefault(p["itinerario"], []).append({
                "stop_id": f"MM-{slug(p['parada'])}-{round(lat * 1e4) % 10000:04d}{round(-lon * 1e4) % 10000:04d}",
                "orden": None, "nombre": p["parada"], "xy": a_m((lon, lat))})
    salida = []
    for f in leer(cfg["rutas"]):
        p, g = f["properties"], f["geometry"]
        if p["ruta"] not in cfg["ruta"]:
            continue
        partes = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
        salida.append({
            "fuente": cfg["source_id"], "route_id": p["ruta"], "corto": p["ruta"],
            "largo": p["linea"].removeprefix(p["ruta"]).strip(), "empresa": cfg["empresa"],
            "sentido": int(p["sentido"]) - 1, "destino": p["itinerario"].removeprefix(p["ruta"]).strip(),
            "partes": [[a_m(c) for c in parte] for parte in partes],
            "paradas": paradas.get(p["itinerario"], [])})
    return salida


def armar(s: dict) -> dict:
    avisos: list[str] = []
    if len(s["paradas"]) < 2:
        raise ErrorDatos(f"{s['corto']} sentido {s['sentido']}: {len(s['paradas'])} paraderos")
    linea = unir(s["partes"], avisos)
    xy = np.array([p["xy"] for p in s["paradas"]], float)
    if any(p["orden"] is None for p in s["paradas"]):
        m = shapely.line_locate_point(linea, shapely.points(xy))
        i = np.argsort(m, kind="stable")
        s["paradas"], xy = [s["paradas"][k] for k in i], xy[i]
        m, dist = m[i], shapely.distance(linea, shapely.points(xy))
    else:
        m, dist = ubicar(linea, xy)
    # Un sentido digitalizado al reves dejaria los paraderos amontonados: se compara con el inverso.
    _, dist_inv = ubicar(linea.reverse(), xy)
    if np.sum(dist_inv ** 2) < np.sum(dist ** 2) * 0.5 and dist.max() > PARADERO_MAX_M:
        linea = linea.reverse()
        m, dist = ubicar(linea, xy)
        avisos.append("recorrido digitalizado al reves: se invirtio")
    for p, d in zip(s["paradas"], dist):
        if d > PARADERO_MAX_M:
            avisos.append(f"paradero {p['stop_id']} a {d:.0f} m del recorrido")
    return {**s, "linea": linea, "m": m, "dist": dist, "avisos": avisos}


def frecuencias_de_acto(dia: dict, franja: list[str]) -> list[dict]:
    """Franjas del acto: valle extremo antes y despues de la franja meridiana, valle meridiano dentro."""
    ini, fin, imax = dia["inicio"], dia["fin"], dia["intervalo_max_min"]
    tramos = ((ini, min(fin, franja[0]), "valle_extremo"), (max(ini, franja[0]), min(fin, franja[1]), "valle_meridiano"),
              (max(ini, franja[1]), fin, "valle_extremo"))
    return [{"start_time": a, "end_time": b, "headway_secs": imax[k] * 60} for a, b, k in tramos if a < b]


def segundos(hora: str) -> int:
    h, m, s = map(int, hora.split(":"))
    return h * 3600 + m * 60 + s


def dias_de_ficha(r: dict) -> dict:
    """Horario e intervalo por tipo de dia de una ficha transcrita. Deduce lo que el acto no trae."""
    if "dias" in r:
        return r["dias"]
    dias, ini = {}, segundos(r["inicio"])
    for d, n in r["despachos"].items():
        intervalo = r["intervalo_min"][d] if "intervalo_min" in r else math.ceil((segundos(r["fin"]) - ini) / 60 / n)
        fin = r.get("fin") or hhmmss(ini + n * intervalo * 60)
        dias[d] = {"inicio": r["inicio"], "fin": fin, "intervalo_max_min": {"valle_extremo": intervalo, "valle_meridiano": intervalo}}
    return dias


def cargar_actos(cfg: dict) -> dict:
    """Actos extraidos y transcritos, con la misma forma: actos (acto, url) y rutas (id_ruta -> dias)."""
    actos = json.loads((DATA_DIR / cfg["resoluciones"]).read_text(encoding="utf-8"))
    for a in json.loads((DATA_DIR / cfg["fichas"]).read_text(encoding="utf-8"))["actos"]:
        actos["actos"].append({"acto": a["acto"], "url": a["url"], "ficha": True})
        for i, r in a["rutas"].items():
            if i in actos["rutas"]:
                raise ErrorDatos(f"{i} esta en {cfg['resoluciones']} y en {cfg['fichas']}")
            actos["rutas"][i] = {**r, "acto": a["acto"], "dias": dias_de_ficha(r)}
    return actos


def tiempo_por_calle(calle: dict, m: np.ndarray, base: float) -> np.ndarray:
    """Segundos desde el inicio del recorrido hasta cada metro m; base (s/m) donde no hay medicion."""
    ritmo = np.array([base if r is None else r for r in calle["segundos_por_metro"]])
    limites = np.linspace(0, calle["largo_m"], len(ritmo) + 1)
    return np.interp(m, limites, np.r_[0, np.cumsum(ritmo * np.diff(limites))])


def operar(sentidos: list[dict], cfg: dict) -> None:
    """Agrega a cada sentido sus frecuencias y el segundo de paso por cada paradero."""
    sup, cal = cfg["supuestos"], cfg["calibracion"]
    observadas = json.loads((DATA_DIR / cal["archivo"]).read_text(encoding="utf-8"))["rutas"]
    actos, vpc = cargar_actos(cfg), cfg["velocidad_por_calle"]
    calles = json.loads((DATA_DIR / vpc["archivo"]).read_text(encoding="utf-8"))["rutas"]
    calle_de = lambda s: calles[f"{s['route_id']}_{s['sentido']}"]  # noqa: E731
    poco_medidas = {s["route_id"] for s in sentidos if calle_de(s)["cubierto"] < vpc["cubierto_min"]}
    for s in sentidos:
        s["acto"] = actos["rutas"].get(s["route_id"])
        s["obs"] = observadas[cal["rutas"][s["route_id"]]] if s["route_id"] in cal["rutas"] else None
        if s["obs"]:
            largo = sum(o["linea"].length for o in sentidos if o["route_id"] == s["route_id"])
            velocidad_ms = largo / (s["obs"]["vuelta_observada_min_mediana"] * 60)
            s["clase"], s["servicios"] = "OBSERVED", {"DIARIO": s["obs"]["frecuencias"]}
        else:
            velocidad_ms = sup["velocidad_kmh"]["valor"] / 3.6
            if s["acto"]:
                s["clase"] = "OFFICIAL"
                s["servicios"] = {SERVICIOS[d][0]: frecuencias_de_acto(v, actos["franja_meridiana"]) for d, v in s["acto"]["dias"].items()}
            else:
                s["clase"], s["servicios"] = "ASSUMED", {"DIARIO": sup["frecuencias"]["valor"]}
        s["calle"] = None if s["obs"] or s["route_id"] in poco_medidas else calle_de(s)
        t = (s["m"] - s["m"][0]) / velocidad_ms
        if s["calle"]:
            if abs(s["calle"]["largo_m"] - s["linea"].length) > 5:
                raise ErrorDatos(f"{s['corto']}: el recorrido cambio; repetir velocidad_por_calle.py")
            t = tiempo_por_calle(s["calle"], s["m"], 1 / velocidad_ms)
            t = t - t[0]
        t = np.round(t)
        for i in range(1, len(t)):   # dos paraderos en el mismo punto: al menos 1 s
            t[i] = max(t[i], t[i - 1] + 1)
        s["t"], s["kmh"] = t, round(float((s["m"][-1] - s["m"][0]) / t[-1] * 3.6), 1)


def viajes_de(s: dict) -> dict[str, str]:
    """trip_id -> service_id de un sentido (uno por tipo de dia si la operacion sale de un acto)."""
    base = f"{s['route_id']}_{s['sentido']}"
    return {base if sid == "DIARIO" else f"{base}_{sid}": sid for sid in s["servicios"]}


def tablas(cfg: dict, sentidos: list[dict]) -> dict[str, tuple[list[str], list[dict]]]:
    feed, sup = cfg["feed"], {k: v["valor"] for k, v in cfg["supuestos"].items()}
    t = {n: [] for n in ("agency", "routes", "trips", "stop_times", "shapes", "frequencies", "calendar_dates")}
    stops, agencias, rutas = {}, {}, {}
    for s in sentidos:
        ag = slug(s["empresa"])
        agencias[ag] = s["empresa"]
        rutas.setdefault(s["route_id"], {"route_id": s["route_id"], "agency_id": ag, "route_short_name": s["corto"],
                                         "route_long_name": s["largo"], "route_type": 3})
        trazado = f"{s['route_id']}_{s['sentido']}"
        viajes = viajes_de(s)
        for viaje, servicio in viajes.items():
            t["trips"].append({"route_id": s["route_id"], "service_id": servicio, "trip_id": viaje,
                               "trip_headsign": s["destino"] or s["paradas"][-1]["nombre"], "direction_id": s["sentido"],
                               "shape_id": trazado, "wheelchair_accessible": sup["accesibilidad"]})
            t["frequencies"] += [{"trip_id": viaje, **f, "exact_times": 0} for f in s["servicios"][servicio]]
        for i, (p, m, seg) in enumerate(zip(s["paradas"], s["m"], s["t"]), 1):
            t["stop_times"] += [{"trip_id": viaje, "arrival_time": hhmmss(seg), "departure_time": hhmmss(seg),
                                 "stop_id": p["stop_id"], "stop_sequence": i, "timepoint": 0,
                                 "shape_dist_traveled": f"{m:.1f}"} for viaje in viajes]
            lon, lat = A_LONLAT.transform(*p["xy"])
            stops[p["stop_id"]] = {"stop_id": p["stop_id"], "stop_name": p["nombre"], "stop_lat": f"{lat:.6f}",
                                   "stop_lon": f"{lon:.6f}", "wheelchair_boarding": sup["accesibilidad"]}
        c = shapely.get_coordinates(s["linea"])
        acum = np.r_[0, np.cumsum(np.hypot(*np.diff(c, axis=0).T))]
        for i, (lon, lat, d) in enumerate(zip(*A_LONLAT.transform(c[:, 0], c[:, 1]), acum), 1):
            t["shapes"].append({"shape_id": trazado, "shape_pt_lat": f"{lat:.6f}", "shape_pt_lon": f"{lon:.6f}",
                                "shape_pt_sequence": i, "shape_dist_traveled": f"{d:.1f}"})
    t["stop_times"].sort(key=lambda f: (f["trip_id"], f["stop_sequence"]))
    t["routes"], t["stops"] = list(rutas.values()), [stops[k] for k in sorted(stops)]
    t["agency"] = [{"agency_id": k, "agency_name": v, "agency_url": feed["publisher_url"],
                    "agency_timezone": "America/Bogota", "agency_lang": "es"} for k, v in sorted(agencias.items())]
    t["calendar"] = [{"service_id": sid, **{d: int(d in dias) for d in DIAS}, "start_date": feed["start_date"], "end_date": feed["end_date"]}
                     for sid, dias in [("DIARIO", DIAS), *SERVICIOS.values()]]
    # Festivos: opera el horario de domingo.
    ini, fin = (date(int(f[:4]), int(f[4:6]), int(f[6:])) for f in (feed["start_date"], feed["end_date"]))
    for dia in sorted(d for a in range(ini.year, fin.year + 1) for d in festivos(a) if ini <= d <= fin and d.weekday() != 6):
        normal = "SABADO" if dia.weekday() == 5 else "LABORAL"
        t["calendar_dates"] += [{"service_id": normal, "date": f"{dia:%Y%m%d}", "exception_type": 2},
                                {"service_id": "DOMINGO", "date": f"{dia:%Y%m%d}", "exception_type": 1}]
    t["feed_info"] = [{"feed_publisher_name": feed["publisher_name"], "feed_publisher_url": feed["publisher_url"],
                       "feed_lang": feed["lang"], "feed_start_date": feed["start_date"], "feed_end_date": feed["end_date"],
                       "feed_version": feed["version"]}]
    # La licencia CC BY-SA de la Alcaldia exige atribucion.
    t["attributions"] = [{"attribution_id": k, "organization_name": n, "is_producer": 0, "is_operator": 0, "is_authority": 1}
                         for k, n in (("alcaldia", "Alcaldia de Medellin, Secretaria de Movilidad (CC BY-SA)"),
                                      ("metro", "Metro de Medellin"))]
    return {f"{n}.txt": (list(filas[0]), filas) for n, filas in t.items()}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("config", type=Path)
    p.add_argument("--no-registrar", action="store_true", help="no modificar versions.json")
    p.add_argument("--reemplazar", action="store_true", help="reemplazar el registro si el SHA-256 cambio")
    a = p.parse_args()
    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    feed, sup = cfg["feed"], cfg["supuestos"]

    crudos = sentidos_alcaldia(cfg["alcaldia"]) + sentidos_metro(cfg["metro"])
    esperadas = set(cfg["alcaldia"]["id_ruta"]) | set(cfg["metro"]["ruta"])
    claves = [(s["route_id"], s["sentido"]) for s in crudos]
    if {r for r, _ in claves} != esperadas or len(claves) != len(set(claves)):
        raise ErrorDatos(f"Rutas ausentes o sentidos repetidos: faltan {sorted(esperadas - {r for r, _ in claves})}")
    sentidos = sorted((armar(s) for s in crudos), key=lambda s: (s["route_id"], s["sentido"]))
    operar(sentidos, cfg)
    datos = tablas(cfg, sentidos)

    salida = DATA_DIR / "gtfs" / feed["version"]
    zip_path = salida / "gtfs.zip"
    zip_determinista(zip_path, {n: csv_bytes(c, f) for n, (c, f) in datos.items()})
    checksum = sha256(zip_path)

    registros, aplica = [], {}
    for capa in ("alcaldia", "metro"):
        c = cfg[capa]
        pid = str(uuid.uuid5(PROV_NS, f"{c['source_id']}|{feed['version']}"))
        refs = "; ".join(f"{c[k]} (sha256 {sha256(DATA_DIR / c[k])})" for k in ("rutas", "paraderos"))
        registros.append({"provenance_id": pid, "source_id": c["source_id"], "source_ref": refs, "data_class": "OFFICIAL",
                          "method": "GEOJSON_DERIVED", "confidence": "HIGH", "notes": c["descripcion"]})
        propios = [s for s in sentidos if s["fuente"] == c["source_id"]]
        aplica[pid] = sorted({f"route:{s['route_id']}" for s in propios} | {f"shape:{s['route_id']}_{s['sentido']}" for s in propios}
                             | {f"stop:{q['stop_id']}" for s in propios for q in s["paradas"]})
    pid = str(uuid.uuid5(PROV_NS, f"supuestos|{feed['version']}"))
    registros.append({"provenance_id": pid, "source_id": "supuestos_configuracion", "source_ref": f"config/{a.config.name}",
                      "data_class": "ASSUMED", "method": "EXPERT_ESTIMATE", "confidence": "LOW",
                      "notes": "; ".join(f"{k}: {v['motivo']}" for k, v in sup.items())})
    aplica[pid] = [f"trip:{v}" for s in sentidos if s["clase"] != "OBSERVED" for v in viajes_de(s)]
    for acto in cargar_actos(cfg)["actos"]:
        propios = [s for s in sentidos if s["clase"] == "OFFICIAL" and s["acto"]["acto"] == acto["acto"]]
        pid = str(uuid.uuid5(PROV_NS, f"{acto['acto']}|{feed['version']}"))
        dudosas = sorted({s["corto"] for s in propios if s["acto"]["equivalencia"] == "provisional"})
        registros.append({"provenance_id": pid, "source_id": "secretaria_movilidad_medellin_actos", "source_ref": f"{acto['acto']}: {acto['url']}",
                          "data_class": "OFFICIAL", "method": "OFFICIAL_SCHEDULE", "confidence": "MEDIUM",
                          "notes": "Horario e intervalo legal de despacho, no operacion observada; el tiempo de recorrido no sale del acto"
                                   + (". Transcrito a mano; el fin de servicio o el intervalo pueden estar deducidos de los despachos por dia "
                                      "(operacion/fichas-transcritas.json)" if acto.get("ficha") else "")
                                   + (f". Equivalencia provisional de codigos: {', '.join(dudosas)}" if dudosas else "")})
        aplica[pid] = [f"trip:{v}" for s in propios for v in viajes_de(s)]
    cal = cfg["calibracion"]
    pid = str(uuid.uuid5(PROV_NS, f"calibracion|{feed['version']}"))
    registros.append({"provenance_id": pid, "source_id": "telemetria_secretaria_aranjuez",
                      "source_ref": f"{cal['archivo']} (sha256 {sha256(DATA_DIR / cal['archivo'])})", "data_class": "OBSERVED",
                      "method": "CALIBRATED_FROM_AVL", "confidence": "MEDIUM",
                      "notes": "Horario, frecuencias y vuelta mediana de dias laborales de marzo de 2026; se usan todos los dias"})
    aplica[pid] = [f"trip:{v}" for s in sentidos if s["clase"] == "OBSERVED" for v in viajes_de(s)]
    vpc = cfg["velocidad_por_calle"]
    pid = str(uuid.uuid5(PROV_NS, f"velocidad_por_calle|{feed['version']}"))
    registros.append({"provenance_id": pid, "source_id": "telemetria_secretaria_aranjuez",
                      "source_ref": f"{vpc['archivo']} (sha256 {sha256(DATA_DIR / vpc['archivo'])})", "data_class": "ESTIMATED",
                      "method": "CALIBRATED_FROM_AVL", "confidence": "MEDIUM",
                      "notes": "Solo el tiempo de recorrido: ritmo de otras rutas en las mismas calles; donde no hay medicion, la velocidad supuesta"})
    aplica[pid] = [f"trip:{v}" for s in sentidos if s["calle"] for v in viajes_de(s)]
    proveniencia = {"feed_version": {"feed_id": feed["feed_id"], "version": feed["version"], "checksum_sha256": checksum,
                                     "generado_en": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                    "data_provenance": registros, "aplica_a": aplica, "supuestos": sup}
    reporte = {"version": feed["version"], "checksum_sha256": checksum, "rutas": len(datos["routes.txt"][1]),
               "sentidos": len(sentidos), "paradas": len(datos["stops.txt"][1]),
               "por_sentido": {f"{s['route_id']}_{s['sentido']}": {
                   "ruta": f"{s['corto']} {s['largo']}", "paraderos": len(s["paradas"]), "largo_km": round(s["linea"].length / 1000, 1),
                   "operacion": s["clase"],
                   **({"acto": f"{s['acto']['acto']}, {s['acto']['codigo']} ({s['acto']['equivalencia']})"} if s["acto"] else {}), "velocidad_kmh": s["kmh"],
                   "velocidad": "observada" if s["obs"] else f"misma calle en {s['calle']['cubierto']:.0%}, resto supuesta" if s["calle"] else "supuesta",
                   "duracion_min": round(float(s["t"][-1]) / 60, 1), "paradero_a_recorrido_max_m": round(float(s["dist"].max()), 1),
                   "advertencias": s["avisos"]} for s in sentidos}}
    for nombre, contenido in (("provenance.json", proveniencia), ("reporte.json", reporte)):
        (salida / nombre).write_text(json_compacto(contenido), encoding="utf-8", newline="\n")
    print(f"{zip_path}: sha256 {checksum}\n{reporte['rutas']} rutas, {len(sentidos)} sentidos, {reporte['paradas']} paradas")
    for k, v in reporte["por_sentido"].items():
        print(f"  {k} {v['ruta']}: {v['paraderos']} par, {v['largo_km']} km, {v['duracion_min']} min, max {v['paradero_a_recorrido_max_m']} m", *v["advertencias"], sep="\n      - " if v["advertencias"] else "")

    if a.no_registrar:
        return
    versiones = cargar_versiones()
    actual = next((g for g in versiones["gtfs"] if g["id"] == feed["version"]), None)
    if actual and actual.get("sha256") == checksum:
        print("versions.json ya tiene este feed")
        return
    if actual and not a.reemplazar:
        raise ErrorDatos(f"{feed['version']} ya esta registrado con otro SHA-256. Usa --reemplazar.")
    n = {c: len({s["route_id"] for s in sentidos if s["clase"] == c}) for c in ("OBSERVED", "OFFICIAL", "ASSUMED")}
    entrada = {"id": feed["version"],
               "source": "ingestion/tools/gtfs_buses_oficiales (capas MR de la Alcaldia de Medellin, CC BY-SA, y de alimentadoras del Metro; "
                         f"operacion observada en {n['OBSERVED']} rutas, de actos de la Secretaria de Movilidad en {n['OFFICIAL']} y supuesta en {n['ASSUMED']})",
               "path": ruta_repo(zip_path), "sha256": checksum}
    if actual:
        actual.clear()
        actual.update(entrada)
    else:
        versiones["gtfs"].append(entrada)
    guardar_versiones(versiones)
    print("versions.json actualizado")


if __name__ == "__main__":
    ejecutar(main)
