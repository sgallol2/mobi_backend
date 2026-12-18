"""
Genera el GTFS sintetico de la prueba T2 (fixtures/gtfs-t2/gtfs.zip) a partir de diseno.json.

Toma del feed base (diseno.json: base) la geometria real de una ruta (diseno.json: ruta; paradas,
trazado, tiempos entre paradas), que esta sobre calles del extracto OSM fijado, deja solo esa ruta
y cambia solo la accesibilidad:

  stops.txt       wheelchair_boarding segun diseno.json ("resto" para las no listadas)
  trips.txt       un viaje por salida, en ventanas por clase (ACC=1, NOACC=2, UNK=0)
  stop_times.txt  los tiempos del viaje modelo de la ruta, desplazados a cada salida
  feed_info.txt   version del fixture

Sin frequencies.txt: viajes explicitos para que cada tramo de bus se pueda atribuir a una clase.
El zip es determinista. Tambien escribe viajes.json (trip_id -> clase) para evaluar los casos.

Uso (desde mobi_backend):
  py poc\\routing\\scripts\\generar_gtfs_t2.py
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import timedelta
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[3]  # scripts -> routing -> poc -> mobi_backend
FIXTURE = REPO_DIR / "poc" / "routing" / "fixtures" / "gtfs-t2"
FECHA_ZIP = (1980, 1, 1, 0, 0, 0)


def leer(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        lector = csv.DictReader(f)
        return list(lector.fieldnames or []), list(lector)


def csv_bytes(campos: list[str], filas: list[dict]) -> bytes:
    salida = io.StringIO()
    w = csv.DictWriter(salida, fieldnames=campos, lineterminator="\n", extrasaction="ignore")
    w.writeheader()
    w.writerows(filas)
    return salida.getvalue().encode("utf-8")


def a_seg(hhmmss: str) -> int:
    h, m, s = map(int, hhmmss.split(":"))
    return h * 3600 + m * 60 + s


def a_hhmmss(seg: int) -> str:
    h, resto = divmod(seg, 3600)
    m, s = divmod(resto, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def main() -> None:
    diseno = json.loads((FIXTURE / "diseno.json").read_text(encoding="utf-8"))
    base = REPO_DIR / diseno["base"]

    corto = diseno["ruta"]

    # --- la ruta y su viaje modelo
    campos_rt, rutas = leer(base / "routes.txt")
    rutas = [r for r in rutas if r["route_short_name"] == corto]
    if len(rutas) != 1:
        raise SystemExit(f"Se esperaba una ruta {corto} en {base}")
    campos_trip, viajes_ruta = leer(base / "trips.txt")
    viajes_ruta = [v for v in viajes_ruta if v["route_id"] == rutas[0]["route_id"]]
    if len(viajes_ruta) != 1:
        raise SystemExit(f"Se esperaba un solo viaje modelo en la {corto}")
    modelo = viajes_ruta[0]
    campos_stt, tiempos = leer(base / "stop_times.txt")
    tiempos = sorted((t for t in tiempos if t["trip_id"] == modelo["trip_id"]), key=lambda t: int(t["stop_sequence"]))
    origen_modelo = a_seg(tiempos[0]["arrival_time"])
    campos_sh, puntos_shape = leer(base / "shapes.txt")
    puntos_shape = [s for s in puntos_shape if s["shape_id"] == modelo["shape_id"]]

    # --- paradas de la ruta
    campos_st, paradas = leer(base / "stops.txt")
    ids = {t["stop_id"] for t in tiempos}
    paradas = [p for p in paradas if p["stop_id"] in ids]
    reglas = {k: v for k, v in diseno["paradas"].items() if not k.startswith("_") and k != "resto"}
    desconocidas = set(reglas) - ids
    if desconocidas:
        raise SystemExit(f"diseno.json menciona paradas que no estan en la {corto}: {sorted(desconocidas)}")
    for p in paradas:
        p["wheelchair_boarding"] = str(reglas.get(p["stop_id"], {}).get("wheelchair_boarding", diseno["paradas"]["resto"]))

    # --- viajes por clase
    viajes, horarios, clase_de = [], [], {}
    for clase, v in diseno["viajes"].items():
        if clase.startswith("_"):
            continue
        salida, ultima = a_seg(v["primera_salida"]), a_seg(v["ultima_salida"])
        while salida <= ultima:
            trip_id = f"T2_{clase}_{a_hhmmss(salida).replace(':', '')[:4]}"
            viajes.append({**modelo, "trip_id": trip_id, "trip_headsign": f"{modelo['trip_headsign']} ({clase})",
                           "wheelchair_accessible": str(v["wheelchair_accessible"])})
            clase_de[trip_id] = clase
            delta = salida - origen_modelo
            for t in tiempos:
                horarios.append({**t, "trip_id": trip_id,
                                 "arrival_time": a_hhmmss(a_seg(t["arrival_time"]) + delta),
                                 "departure_time": a_hhmmss(a_seg(t["departure_time"]) + delta)})
            salida += int(timedelta(minutes=v["intervalo_min"]).total_seconds())

    # --- casos: las paradas deben existir
    for c in diseno["casos"]:
        for campo in ("origen", "destino"):
            if c[campo] not in ids:
                raise SystemExit(f"Caso {c['id']}: {campo} {c[campo]} no es una parada de la {corto}")

    _, calendario = leer(base / "calendar.txt")
    archivos = {
        "agency.txt": (base / "agency.txt").read_bytes(),
        "routes.txt": csv_bytes(campos_rt, rutas),
        "shapes.txt": csv_bytes(campos_sh, puntos_shape),
        "calendar.txt": (base / "calendar.txt").read_bytes(),
        "stops.txt": csv_bytes(campos_st, paradas),
        "trips.txt": csv_bytes(campos_trip, viajes),
        "stop_times.txt": csv_bytes(campos_stt, horarios),
        "feed_info.txt": csv_bytes(
            ["feed_publisher_name", "feed_publisher_url", "feed_lang", "feed_start_date", "feed_end_date", "feed_version"],
            [{"feed_publisher_name": f"MOBI - prueba T2 (GTFS sintetico sobre la ruta {corto})",
              "feed_publisher_url": "https://www.medellin.gov.co", "feed_lang": "es",
              "feed_start_date": min(c["start_date"] for c in calendario),
              "feed_end_date": max(c["end_date"] for c in calendario),
              "feed_version": diseno["version"]}],
        ),
    }

    zip_path = FIXTURE / "gtfs.zip"
    with zipfile.ZipFile(zip_path, "w") as z:
        for nombre in sorted(archivos):
            info = zipfile.ZipInfo(nombre, date_time=FECHA_ZIP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, archivos[nombre], compresslevel=9)
    (FIXTURE / "viajes.json").write_text(json.dumps(clase_de, indent=2) + "\n", encoding="utf-8", newline="\n")

    resumen = {clase: sum(1 for c in clase_de.values() if c == clase) for clase in set(clase_de.values())}
    print(f"{zip_path}: {len(paradas)} paradas, {len(viajes)} viajes {dict(sorted(resumen.items()))}, "
          f"{len(horarios)} stop_times, {len(diseno['casos'])} casos")


if __name__ == "__main__":
    main()
