"""
Deriva un GTFS utilizable del feed oficial del Metro de Medellin.

El feed oficial (ingestion/data/raw/gtfs/, registrado en infra/otp/versions.json) se copia sin
cambios salvo:

  calendar.txt        end_date de los servicios se extiende hasta extension_calendario.hasta
  calendar_dates.txt  se agregan los festivos de Colombia del periodo extendido, con la misma
                      regla del feed oficial: sin servicio laboral (o de sabado) y con servicio de
                      domingo-festivo; se quitan las filas vacias
  feed_info.txt       se agrega (el oficial no lo trae) con la version derivada

Con "filtro": {"agencias": [...]} en la configuracion, el derivado solo conserva esas agencias y lo
que usan sus rutas (viajes, horarios, paradas, trazados, servicios y transbordos). Sirve para
tomar de un feed viejo solo lo que el vigente no trae (las rutas integradas del GTFS 2024).

Antes de extender, compara los festivos que trae el feed oficial con los calculados para los
mismos anos y deja las diferencias en el reporte.

Con "correcciones" en la configuracion se arreglan errores del feed oficial en stop_times.txt y
shapes.txt; quedan como ASSUMED en provenance.json y detallados en reporte.json:
  cerrar_circulares  a las rutas circulares que terminan una parada antes les agrega la parada inicial
                     al final. El tiempo sale del largo que falta del trazado y la velocidad de la ruta
  duracion_linea     estira los viajes que van mas rapido que el umbral hasta la duracion real de la
                     linea completa; no cambia la hora de salida ni la frecuencia
  quitar_puntos_trazado  quita de shapes.txt puntos sueltos mal ubicados; falla si el punto no esta lejos
                     de sus dos vecinos (por si el feed fuente cambia)

Salidas en ingestion/data/gtfs/<version>/ (gtfs.zip no se versiona: el feed fuente no tiene
licencia de redistribucion):
  gtfs.zip         el feed derivado; zip determinista (mismo SHA-256 al regenerarlo)
  provenance.json  registros data_provenance: OFFICIAL (feed del Metro) y ASSUMED (extension)
  reporte.json     festivos agregados y diferencias con el feed oficial

Y registra el feed derivado en versions.json.

Uso:
  py derivar_gtfs_metro.py config\\metro_2025.json
  py derivar_gtfs_metro.py config\\metro_2025.json --no-registrar
  py derivar_gtfs_metro.py config\\integrados_2024.json
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys
import uuid
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from festivos_colombia import festivos

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "routing_data"))
from comun import (  # noqa: E402
    DATA_DIR,
    ErrorDatos,
    cargar_versiones,
    desde_repo,
    ejecutar,
    guardar_versiones,
    ruta_repo,
    sha256,
)

GTFS_DIR = DATA_DIR / "gtfs"
PROV_NS = uuid.UUID("6f1c2a52-6a0e-4c35-9a52-0b6d1f3c0a41")  # el mismo de tools/gtfs_alimentadoras
FECHA_ZIP = (1980, 1, 1, 0, 0, 0)


def prov_id(*partes: object) -> str:
    return str(uuid.uuid5(PROV_NS, "|".join(map(str, partes))))


def fecha_gtfs(d: date) -> str:
    return d.strftime("%Y%m%d")


def leer_gtfs(d: str) -> date:
    return datetime.strptime(d, "%Y%m%d").date()


def tabla(contenido: bytes) -> tuple[list[str], list[dict[str, str]]]:
    lector = csv.DictReader(io.StringIO(contenido.decode("utf-8-sig")))
    filas = [f for f in lector if any((v or "").strip() for v in f.values())]
    return list(lector.fieldnames or []), filas


def csv_bytes(campos: list[str], filas: list[dict[str, str]]) -> bytes:
    salida = io.StringIO()
    w = csv.DictWriter(salida, fieldnames=campos, lineterminator="\n", extrasaction="ignore")
    w.writeheader()
    w.writerows(filas)
    return salida.getvalue().encode("utf-8")


def leer_fuente(gtfs_id: str) -> tuple[dict, dict[str, bytes]]:
    entrada = next((g for g in cargar_versiones()["gtfs"] if g["id"] == gtfs_id), None)
    if not entrada or not entrada.get("sha256"):
        raise ErrorDatos(f"{gtfs_id} no esta registrado en versions.json (usa routing_data/registrar_gtfs.py)")
    archivo = desde_repo(entrada["path"])
    if not archivo.is_file():
        raise ErrorDatos(f"Falta {entrada['path']}: copialo del archivo compartido")
    if sha256(archivo) != entrada["sha256"]:
        raise ErrorDatos(f"{entrada['path']} no coincide con el SHA-256 de versions.json")
    archivos: dict[str, bytes] = {}
    with zipfile.ZipFile(archivo) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            nombre = Path(info.filename).name  # el zip 2025 trae todo dentro de GTFS-2025/
            if nombre in archivos:
                raise ErrorDatos(f"El zip trae {nombre} dos veces")
            archivos[nombre] = z.read(info)
    return entrada, archivos


def filtrar_agencias(archivos: dict[str, bytes], agencias: list[str]) -> dict:
    """Deja solo las agencias pedidas y lo que sus rutas usan. Devuelve un resumen."""
    campos, agencia = tabla(archivos["agency.txt"])
    faltan = set(agencias) - {x["agency_id"] for x in agencia}
    if faltan:
        raise ErrorDatos(f"agency.txt no tiene {sorted(faltan)}")
    archivos["agency.txt"] = csv_bytes(campos, [x for x in agencia if x["agency_id"] in agencias])

    campos, rutas = tabla(archivos["routes.txt"])
    rutas = [r for r in rutas if r["agency_id"] in agencias]
    ids_rutas = {r["route_id"] for r in rutas}
    archivos["routes.txt"] = csv_bytes(campos, rutas)

    campos, viajes = tabla(archivos["trips.txt"])
    viajes = [v for v in viajes if v["route_id"] in ids_rutas]
    ids_viajes = {v["trip_id"] for v in viajes}
    servicios = {v["service_id"] for v in viajes}
    # El feed 2024 trae espacios al final del shape_id en trips.txt pero no en shapes.txt; los
    # validadores y OTP los recortan, asi que se compara recortado y se dejan las filas como vienen
    trazados = {v["shape_id"].strip() for v in viajes if v.get("shape_id", "").strip()}
    archivos["trips.txt"] = csv_bytes(campos, viajes)

    campos, horarios = tabla(archivos["stop_times.txt"])
    horarios = [h for h in horarios if h["trip_id"] in ids_viajes]
    ids_paradas = {h["stop_id"] for h in horarios}
    archivos["stop_times.txt"] = csv_bytes(campos, horarios)

    campos, paradas = tabla(archivos["stops.txt"])
    padres = {x["parent_station"] for x in paradas if x["stop_id"] in ids_paradas and x.get("parent_station")}
    paradas = [x for x in paradas if x["stop_id"] in ids_paradas | padres]
    archivos["stops.txt"] = csv_bytes(campos, paradas)
    conservadas = {x["stop_id"] for x in paradas}

    for nombre, clave, validos in (("calendar.txt", "service_id", servicios),
                                   ("calendar_dates.txt", "service_id", servicios),
                                   ("shapes.txt", "shape_id", trazados)):
        if nombre in archivos:
            campos, filas = tabla(archivos[nombre])
            archivos[nombre] = csv_bytes(campos, [f for f in filas if f[clave].strip() in validos])
    transbordos = 0
    if "transfers.txt" in archivos:
        campos, filas = tabla(archivos["transfers.txt"])
        filas = [f for f in filas if f["from_stop_id"] in conservadas and f["to_stop_id"] in conservadas]
        transbordos = len(filas)
        if filas:
            archivos["transfers.txt"] = csv_bytes(campos, filas)
        else:
            del archivos["transfers.txt"]
    return {"agencias": agencias, "rutas": len(rutas), "viajes": len(viajes), "horarios": len(horarios),
            "paradas": len(paradas), "trazados": len(trazados), "transbordos": transbordos}


def segundos(hora: str) -> int:
    h, m, s = map(int, hora.split(":"))
    return h * 3600 + m * 60 + s


def hora_gtfs(seg: float) -> str:
    seg = round(seg)
    return f"{seg // 3600:02d}:{seg % 3600 // 60:02d}:{seg % 60:02d}"


def metros(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot((a[0] - b[0]) * 110_600, (a[1] - b[1]) * 111_320 * math.cos(math.radians(a[0])))


def corregir_horarios(archivos: dict[str, bytes], correcciones: dict) -> dict:
    """Aplica cerrar_circulares y duracion_linea sobre stop_times.txt. Devuelve lo que cambio."""
    campos, horarios = tabla(archivos["stop_times.txt"])
    paradas = {p["stop_id"]: (float(p["stop_lat"]), float(p["stop_lon"])) for p in tabla(archivos["stops.txt"])[1]}
    viajes = {v["trip_id"]: v for v in tabla(archivos["trips.txt"])[1]}
    trazados: dict[str, list] = {}
    for f in tabla(archivos["shapes.txt"])[1]:
        trazados.setdefault(f["shape_id"].strip(), []).append((int(f["shape_pt_sequence"]), (float(f["shape_pt_lat"]), float(f["shape_pt_lon"]))))
    trazados = {k: [p for _, p in sorted(v)] for k, v in trazados.items()}
    largo = lambda pts: sum(metros(a, b) for a, b in zip(pts, pts[1:]))
    por_viaje: dict[str, list[dict]] = {}
    for h in horarios:
        por_viaje.setdefault(h["trip_id"], []).append(h)
    for filas in por_viaje.values():
        filas.sort(key=lambda h: int(h["stop_sequence"]))
    cambios: dict = {}

    for ruta in correcciones.get("cerrar_circulares", {}).get("rutas", []):
        n = seg_extra = 0
        for t, filas in por_viaje.items():
            if viajes[t]["route_id"] != ruta:
                continue
            pts, primera, ultima = trazados[viajes[t]["shape_id"].strip()], filas[0], filas[-1]
            if primera["stop_id"] == ultima["stop_id"] or metros(pts[-1], paradas[primera["stop_id"]]) > 50:
                raise ErrorDatos(f"{ruta}: el viaje {t} ya cierra o su trazado no vuelve a la primera parada")
            corte = min(range(len(pts) // 2, len(pts)), key=lambda i: metros(pts[i], paradas[ultima["stop_id"]]))
            velocidad = largo(pts[:corte + 1]) / (segundos(ultima["arrival_time"]) - segundos(primera["departure_time"]))
            seg_extra = largo(pts[corte:]) / velocidad
            llega = hora_gtfs(segundos(ultima["departure_time"]) + seg_extra)
            filas.append({**ultima, "stop_id": primera["stop_id"], "stop_sequence": str(int(ultima["stop_sequence"]) + 1),
                          "arrival_time": llega, "departure_time": llega})
            n += 1
        if not n:
            raise ErrorDatos(f"cerrar_circulares: la ruta {ruta} no tiene viajes")
        cambios.setdefault("cerrar_circulares", {})[ruta] = {"viajes": n, "parada_agregada": filas_parada(por_viaje, viajes, ruta), "segundos_agregados": round(seg_extra)}

    for ruta, c in correcciones.get("duracion_linea", {}).get("rutas", {}).items():
        def duracion(filas):
            return segundos(filas[-1]["arrival_time"]) - segundos(filas[0]["departure_time"])
        propios = {t: f for t, f in por_viaje.items() if viajes[t]["route_id"] == ruta}
        maximo = max(len(f) for f in propios.values())
        factor = {}
        for f in propios.values():
            if len(f) == maximo:
                factor[f[0]["stop_id"]] = c["minutos_linea_completa"] * 60 / duracion(f)
        sentido = {t: next(k for k, x in propios.items() if len(x) == maximo and viajes[k]["direction_id"] == viajes[t]["direction_id"]) for t in propios}
        n = 0
        for t, f in propios.items():
            km = largo([paradas[h["stop_id"]] for h in f]) / 1000
            if km / (duracion(f) / 3600) <= c["umbral_kmh"]:
                continue
            k, base = factor[propios[sentido[t]][0]["stop_id"]], segundos(f[0]["departure_time"])
            for h in f[1:]:
                for campo in ("arrival_time", "departure_time"):
                    h[campo] = hora_gtfs(base + (segundos(h[campo]) - base) * k)
            n += 1
        cambios.setdefault("duracion_linea", {})[ruta] = {"viajes_corregidos": n, "viajes_sin_cambio": len(propios) - n,
                                                         "factores": {k: round(v, 3) for k, v in factor.items()}, **c}
    archivos["stop_times.txt"] = csv_bytes(campos, [h for filas in por_viaje.values() for h in filas])
    return cambios


def quitar_puntos_trazado(archivos: dict[str, bytes], puntos: dict[str, list[int]]) -> dict:
    """Quita puntos sueltos de shapes.txt, comprobando que sean un error evidente. Devuelve lo que cambio."""
    campos, filas = tabla(archivos["shapes.txt"])
    cambios = {}
    for trazado, secuencias in puntos.items():
        orden = sorted((f for f in filas if f["shape_id"].strip() == trazado), key=lambda f: int(f["shape_pt_sequence"]))
        coord = [(float(f["shape_pt_lat"]), float(f["shape_pt_lon"])) for f in orden]
        for s in secuencias:
            i = next((i for i, f in enumerate(orden) if int(f["shape_pt_sequence"]) == s), 0)
            if not 0 < i < len(orden) - 1:
                raise ErrorDatos(f"quitar_puntos_trazado: {trazado} no tiene el punto intermedio {s}")
            antes, despues, entre = metros(coord[i - 1], coord[i]), metros(coord[i], coord[i + 1]), metros(coord[i - 1], coord[i + 1])
            if min(antes, despues) < 1500 or entre > 800:
                raise ErrorDatos(f"quitar_puntos_trazado: el punto {s} de {trazado} no parece un error; revisar la configuracion")
            filas.remove(orden[i])
            cambios.setdefault(trazado, []).append({"shape_pt_sequence": s, "lat": coord[i][0], "lon": coord[i][1], "metros_al_anterior": round(antes),
                                                    "metros_al_siguiente": round(despues), "metros_entre_vecinos": round(entre)})
    archivos["shapes.txt"] = csv_bytes(campos, filas)
    return cambios


def filas_parada(por_viaje: dict, viajes: dict, ruta: str) -> str:
    return next(f[-1]["stop_id"] for t, f in por_viaje.items() if viajes[t]["route_id"] == ruta)


def comparar_festivos(excepciones: list[dict[str, str]], festivo: str) -> dict:
    """Festivos del feed oficial (dias con servicio festivo agregado) frente a los calculados."""
    del_feed = {leer_gtfs(e["date"]) for e in excepciones
                if e["service_id"] == festivo and e["exception_type"] == "1"}
    anios = sorted({d.year for d in del_feed})
    calculados = {d for a in anios for d in festivos(a) if d.weekday() != 6}
    return {
        "anios_comparados": anios,
        "festivos_en_feed": len(del_feed),
        "solo_en_feed": [d.isoformat() for d in sorted(del_feed - calculados)],
        "solo_calculados": [d.isoformat() for d in sorted(calculados - del_feed)],
    }


def zip_determinista(destino: Path, archivos: dict[str, bytes]) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destino, "w") as z:
        for nombre in sorted(archivos):
            info = zipfile.ZipInfo(nombre, date_time=FECHA_ZIP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, archivos[nombre], compresslevel=9)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("config", type=Path)
    p.add_argument("--no-registrar", action="store_true", help="no modificar versions.json")
    p.add_argument("--reemplazar", action="store_true", help="reemplazar el registro si el SHA-256 cambio")
    a = p.parse_args()

    cfg = json.loads(a.config.read_text(encoding="utf-8"))
    fuente_cfg, feed, ext = cfg["fuente"], cfg["feed"], cfg["extension_calendario"]
    serv = ext["servicios"]
    hasta = date.fromisoformat(ext["hasta"])

    fuente, archivos = leer_fuente(fuente_cfg["gtfs_id"])
    filtro = None
    if cfg.get("filtro"):
        filtro = filtrar_agencias(archivos, cfg["filtro"]["agencias"])
    correcciones = corregir_horarios(archivos, cfg["correcciones"]) if cfg.get("correcciones") else None
    if "quitar_puntos_trazado" in cfg.get("correcciones", {}):
        correcciones["quitar_puntos_trazado"] = quitar_puntos_trazado(archivos, cfg["correcciones"]["quitar_puntos_trazado"]["puntos"])
    for requerido in ("calendar.txt", "calendar_dates.txt", "routes.txt"):
        if requerido not in archivos:
            raise ErrorDatos(f"El feed fuente no trae {requerido}")
    if "feed_info.txt" in archivos:
        raise ErrorDatos("El feed fuente ya trae feed_info.txt: revisar antes de sobrescribirlo")

    # --- calendar.txt: extender end_date
    campos_cal, calendario = tabla(archivos["calendar.txt"])
    ids_cal = {c["service_id"] for c in calendario}
    faltan = set(serv.values()) - ids_cal
    if faltan:
        raise ErrorDatos(f"calendar.txt no tiene los servicios {sorted(faltan)}")
    fin_fuente = max(leer_gtfs(c["end_date"]) for c in calendario)
    if hasta <= fin_fuente:
        raise ErrorDatos(f"El calendario oficial ya llega a {fin_fuente}; no hay nada que extender")
    extendidos = []
    for c in calendario:
        if leer_gtfs(c["end_date"]) == fin_fuente:
            c["end_date"] = fecha_gtfs(hasta)
            extendidos.append(c["service_id"])

    # --- calendar_dates.txt: festivos del periodo extendido
    campos_cd, excepciones = tabla(archivos["calendar_dates.txt"])
    comparacion = comparar_festivos(excepciones, serv["festivo"])
    agregados = []
    for anio in range(fin_fuente.year, hasta.year + 1):
        for dia, nombres in festivos(anio).items():
            if not (fin_fuente < dia <= hasta) or dia.weekday() == 6:
                continue
            quitar = serv["sabado"] if dia.weekday() == 5 else serv["laboral"]
            excepciones.append({"service_id": quitar, "date": fecha_gtfs(dia), "exception_type": "2"})
            excepciones.append({"service_id": serv["festivo"], "date": fecha_gtfs(dia), "exception_type": "1"})
            agregados.append({"fecha": dia.isoformat(), "festivo": " / ".join(nombres), "sin_servicio": quitar})

    # --- feed_info.txt
    inicio = min(leer_gtfs(c["start_date"]) for c in calendario)
    feed_info = [{
        "feed_publisher_name": feed["publisher_name"],
        "feed_publisher_url": feed["publisher_url"],
        "feed_lang": feed["lang"],
        "feed_start_date": fecha_gtfs(inicio),
        "feed_end_date": fecha_gtfs(hasta),
        "feed_version": feed["version"],
    }]

    archivos["calendar.txt"] = csv_bytes(campos_cal, calendario)
    archivos["calendar_dates.txt"] = csv_bytes(campos_cd, excepciones)
    archivos["feed_info.txt"] = csv_bytes(list(feed_info[0]), feed_info)

    salida = GTFS_DIR / feed["version"]
    zip_path = salida / "gtfs.zip"
    zip_determinista(zip_path, archivos)
    checksum = sha256(zip_path)

    # --- proveniencia y reporte
    _, rutas = tabla(archivos["routes.txt"])
    p_oficial = prov_id(fuente_cfg["source_id"], fuente["sha256"])
    p_supuesto = prov_id("extension_calendario", feed["version"], ext["hasta"])
    proveniencia = {
        "feed_version": {
            "feed_id": feed["feed_id"],
            "version": feed["version"],
            "checksum_sha256": checksum,
            "generado_en": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
        "data_provenance": [
            {"provenance_id": p_oficial, "source_id": fuente_cfg["source_id"],
             "source_ref": f"{fuente['path']} (sha256 {fuente['sha256']})", "data_class": "OFFICIAL",
             "method": "OFFICIAL_SCHEDULE", "confidence": "MEDIUM", "notes": fuente_cfg["descripcion"]},
            {"provenance_id": p_supuesto, "source_id": "supuestos_configuracion",
             "source_ref": f"config/{a.config.name}", "data_class": "ASSUMED",
             "method": "EXPERT_ESTIMATE", "confidence": "MEDIUM", "notes": ext["motivo"]},
        ],
        "aplica_a": {
            p_oficial: [f"route:{r['route_id']}" for r in rutas],
            p_supuesto: [f"service:{s}@{fecha_gtfs(fin_fuente + timedelta(days=1))}-{fecha_gtfs(hasta)}"
                         for s in extendidos]
                        + [f"calendar_date:{x['fecha'].replace('-', '')}" for x in agregados],
        },
    }
    for tipo, detalle in (correcciones or {}).items():
        p_corr = prov_id("correccion", tipo, feed["version"])
        proveniencia["data_provenance"].append(
            {"provenance_id": p_corr, "source_id": "supuestos_configuracion", "source_ref": f"config/{a.config.name}",
             "data_class": "ASSUMED", "method": "EXPERT_ESTIMATE", "confidence": "MEDIUM", "notes": cfg["correcciones"][tipo]["motivo"]})
        proveniencia["aplica_a"][p_corr] = [f"shape:{r}" if tipo == "quitar_puntos_trazado" else f"stop_times:route:{r}" for r in detalle]
    reporte = {
        "fuente": {"gtfs_id": fuente["id"], "path": fuente["path"], "sha256": fuente["sha256"]},
        "calendario_oficial_hasta": fin_fuente.isoformat(),
        "extendido_hasta": hasta.isoformat(),
        "servicios_extendidos": extendidos,
        "festivos_agregados": agregados,
        "comparacion_festivos_oficiales": comparacion,
        "rutas": len(rutas),
        "filtro": filtro,
        "correcciones": correcciones,
        "archivos": sorted(archivos),
    }
    for nombre, contenido in (("provenance.json", proveniencia), ("reporte.json", reporte)):
        (salida / nombre).write_text(json.dumps(contenido, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8", newline="\n")

    print(f"{zip_path}: sha256 {checksum}")
    print(f"Calendario {fin_fuente} -> {hasta}; {len(agregados)} festivos agregados")
    if comparacion["solo_en_feed"] or comparacion["solo_calculados"]:
        print(f"Diferencias con los festivos del feed oficial: {comparacion['solo_en_feed']} solo en el feed, "
              f"{comparacion['solo_calculados']} solo calculados (ver reporte.json)")

    if a.no_registrar:
        return
    versiones = cargar_versiones()
    actual = next((g for g in versiones["gtfs"] if g["id"] == feed["version"]), None)
    if actual and actual.get("sha256") == checksum:
        print("versions.json ya tiene este feed")
        return
    if actual and not a.reemplazar:
        raise ErrorDatos(f"{feed['version']} ya esta registrado con otro SHA-256. Usa --reemplazar.")
    entrada = {"id": feed["version"], "derived_from": fuente["id"], "path": ruta_repo(zip_path),
               "sha256": checksum}
    if actual:
        actual.clear()
        actual.update(entrada)
    else:
        versiones["gtfs"].append(entrada)
    guardar_versiones(versiones)
    print("versions.json actualizado")


if __name__ == "__main__":
    ejecutar(main)
