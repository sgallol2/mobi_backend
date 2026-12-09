"""
Validacion basica de un feed GTFS (subconjunto de las reglas del validador de MobilityData).

No reemplaza al validador oficial (requiere Java): cubre campos obligatorios, ids unicos,
referencias, coordenadas, tiempos, distancias monotonas, distancia paradero-trazado,
frecuencias y fechas. Cuando haya Java disponible, correr ademas:
    java -jar gtfs-validator-cli.jar -i gtfs.zip -o reporte/

Uso:
    python validar_gtfs.py data/gtfs/<version>/gtfs.zip
Sale con codigo 1 si hay errores.
"""

from __future__ import annotations

import io
import re
import sys
import zipfile
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import shapely

from common import to_metric

OBLIGATORIOS = {
    "agency.txt": ["agency_name", "agency_url", "agency_timezone"],
    "routes.txt": ["route_id", "route_type"],
    "stops.txt": ["stop_id", "stop_lat", "stop_lon"],
    "trips.txt": ["route_id", "service_id", "trip_id"],
    "stop_times.txt": ["trip_id", "stop_id", "stop_sequence"],
}
DIST_PARADERO_MAX_M = 100  # el validador oficial advierte por encima de este orden


def segundos(hhmmss: str) -> int:
    h, m, s = map(int, hhmmss.split(":"))
    return h * 3600 + m * 60 + s


def validar(ruta_zip: str):
    errores, avisos = [], []
    with zipfile.ZipFile(ruta_zip) as z:
        t = {n: pd.read_csv(io.BytesIO(z.read(n)), dtype=str, keep_default_na=False)
             for n in z.namelist() if n.endswith(".txt")}

    # Archivos y campos obligatorios.
    for archivo, campos in OBLIGATORIOS.items():
        if archivo not in t:
            errores.append(f"Falta {archivo}")
            continue
        for c in campos:
            if c not in t[archivo].columns:
                errores.append(f"{archivo}: falta la columna {c}")
            elif (t[archivo][c] == "").any():
                errores.append(f"{archivo}: {c} vacio en {(t[archivo][c] == '').sum()} filas")
    if "calendar.txt" not in t and "calendar_dates.txt" not in t:
        errores.append("Falta calendar.txt o calendar_dates.txt")
    if errores:
        return errores, avisos

    # Ids unicos.
    for archivo, clave in [("routes.txt", "route_id"), ("stops.txt", "stop_id"),
                           ("trips.txt", "trip_id")]:
        dup = t[archivo][clave].duplicated().sum()
        if dup:
            errores.append(f"{archivo}: {dup} {clave} repetidos")

    # Referencias.
    def ref(origen, col, destino, col_dest):
        faltan = set(t[origen][col]) - set(t[destino][col_dest]) - {""}
        if faltan:
            errores.append(f"{origen}.{col} sin referencia en {destino}: {sorted(faltan)[:5]}")

    ref("trips.txt", "route_id", "routes.txt", "route_id")
    ref("stop_times.txt", "trip_id", "trips.txt", "trip_id")
    ref("stop_times.txt", "stop_id", "stops.txt", "stop_id")
    if "shapes.txt" in t and "shape_id" in t["trips.txt"]:
        ref("trips.txt", "shape_id", "shapes.txt", "shape_id")
    if "frequencies.txt" in t:
        ref("frequencies.txt", "trip_id", "trips.txt", "trip_id")
    cal = t.get("calendar.txt")
    if cal is not None:
        ref("trips.txt", "service_id", "calendar.txt", "service_id")
    if "agency_id" in t["routes.txt"] and "agency_id" in t["agency.txt"]:
        ref("routes.txt", "agency_id", "agency.txt", "agency_id")
    sin_viajes = set(t["stops.txt"].stop_id) - set(t["stop_times.txt"].stop_id)
    if sin_viajes:
        avisos.append(f"Paraderos sin viajes: {sorted(sin_viajes)}")

    # Agencia y rutas.
    for tz in t["agency.txt"].agency_timezone:
        try:
            ZoneInfo(tz)
        except Exception:
            errores.append(f"agency_timezone invalido: {tz}")
    for u in t["agency.txt"].agency_url:
        if not re.match(r"^https?://", u):
            errores.append(f"agency_url invalida: {u}")
    for c in ["route_color", "route_text_color"]:
        if c in t["routes.txt"]:
            malos = [v for v in t["routes.txt"][c] if v and not re.fullmatch(r"[0-9A-Fa-f]{6}", v)]
            if malos:
                errores.append(f"routes.txt: {c} invalido {malos}")
    r = t["routes.txt"]
    if ((r.get("route_short_name", "") == "") & (r.get("route_long_name", "") == "")).any():
        errores.append("routes.txt: ruta sin route_short_name ni route_long_name")

    # Coordenadas.
    st = t["stops.txt"].copy()
    st["lat"] = st.stop_lat.astype(float)
    st["lon"] = st.stop_lon.astype(float)
    if (~st.lat.between(-90, 90) | ~st.lon.between(-180, 180)).any():
        errores.append("stops.txt: coordenadas fuera de rango")

    # stop_times: secuencia y tiempos crecientes, primera y ultima parada con hora.
    stt = t["stop_times.txt"].copy()
    stt["seq"] = stt.stop_sequence.astype(int)
    for trip, g in stt.sort_values(["trip_id", "seq"]).groupby("trip_id"):
        if g.seq.duplicated().any():
            errores.append(f"{trip}: stop_sequence repetido")
        if g.arrival_time.iloc[0] == "" or g.arrival_time.iloc[-1] == "":
            errores.append(f"{trip}: la primera o la ultima parada no tienen hora")
        horas = []
        for a, d in zip(g.arrival_time, g.departure_time):
            if a and d and segundos(d) < segundos(a):
                errores.append(f"{trip}: salida antes que llegada ({a} > {d})")
            horas += [segundos(x) for x in (a, d) if x]
        if any(b < a for a, b in zip(horas, horas[1:])):
            errores.append(f"{trip}: tiempos que retroceden")
        if "shape_dist_traveled" in g:
            d = g.shape_dist_traveled.replace("", np.nan).astype(float).dropna().values
            if np.any(np.diff(d) < 0):
                errores.append(f"{trip}: shape_dist_traveled de stop_times decrece")

    # shapes: secuencia y distancia crecientes; paraderos cerca del trazado.
    if "shapes.txt" in t:
        sh = t["shapes.txt"].copy()
        sh["seq"] = sh.shape_pt_sequence.astype(int)
        lineas = {}
        for sid, g in sh.sort_values(["shape_id", "seq"]).groupby("shape_id"):
            if "shape_dist_traveled" in g:
                d = g.shape_dist_traveled.astype(float).values
                if np.any(np.diff(d) < 0):
                    errores.append(f"shape {sid}: shape_dist_traveled decrece")
            x, y = to_metric(g.shape_pt_lat.astype(float).values, g.shape_pt_lon.astype(float).values)
            lineas[sid] = shapely.LineString(np.c_[x, y])
            largo = lineas[sid].length
            dmax = g.shape_dist_traveled.astype(float).max()
            if abs(dmax - largo) > 0.01 * largo + 5:
                avisos.append(f"shape {sid}: shape_dist_traveled final {dmax:.0f} vs largo {largo:.0f} m")
        viajes = t["trips.txt"].set_index("trip_id")
        x, y = to_metric(st.lat.values, st.lon.values)
        pos = dict(zip(st.stop_id, shapely.points(x, y)))
        for trip, g in stt.groupby("trip_id"):
            sid = viajes.loc[trip, "shape_id"] if "shape_id" in viajes else ""
            if sid not in lineas:
                continue
            for s in g.stop_id.unique():
                if s not in pos:
                    continue  # referencia rota: ya se reporto como error
                d = lineas[sid].distance(pos[s])
                if d > DIST_PARADERO_MAX_M:
                    avisos.append(f"{trip}: paradero {s} a {d:.0f} m del trazado {sid}")

    # Frecuencias: intervalos validos y sin traslapes por viaje.
    if "frequencies.txt" in t:
        fr = t["frequencies.txt"].copy()
        for trip, g in fr.groupby("trip_id"):
            tramos = sorted((segundos(a), segundos(b), int(h))
                            for a, b, h in zip(g.start_time, g.end_time, g.headway_secs))
            for a, b, h in tramos:
                if b <= a or h <= 0:
                    errores.append(f"frequencies {trip}: intervalo invalido {a}-{b} cada {h}s")
            for (a1, b1, _), (a2, _, _) in zip(tramos, tramos[1:]):
                if a2 < b1:
                    errores.append(f"frequencies {trip}: intervalos traslapados")

    # Fechas del calendario y del feed.
    if cal is not None:
        for _, c in cal.iterrows():
            if c.end_date < c.start_date:
                errores.append(f"calendar {c.service_id}: end_date antes de start_date")
            if not any(c[d] == "1" for d in ["monday", "tuesday", "wednesday", "thursday",
                                             "friday", "saturday", "sunday"]):
                avisos.append(f"calendar {c.service_id}: no opera ningun dia")
    if "feed_info.txt" in t:
        fi = t["feed_info.txt"].iloc[0]
        hoy = pd.Timestamp.today().strftime("%Y%m%d")
        if fi.get("feed_end_date") and fi.feed_end_date < hoy:
            avisos.append(f"feed_info: el feed vencio el {fi.feed_end_date}")
    else:
        avisos.append("Falta feed_info.txt (recomendado)")

    return errores, avisos


def main():
    ruta = sys.argv[1]
    errores, avisos = validar(ruta)
    for e in errores:
        print("ERROR ", e)
    for a in avisos:
        print("AVISO ", a)
    print(f"Resultado: {len(errores)} errores, {len(avisos)} avisos -> "
          f"{'PASSED' if not errores and not avisos else 'WARNINGS' if not errores else 'FAILED'}")
    sys.exit(1 if errores else 0)


if __name__ == "__main__":
    main()
