"""
Deriva un GTFS utilizable del feed oficial del Metro de Medellin.

El feed oficial (ingestion/data/raw/gtfs/, registrado en infra/otp/versions.json) se copia sin
cambios salvo:

  calendar.txt        end_date de los servicios se extiende hasta extension_calendario.hasta
  calendar_dates.txt  se agregan los festivos de Colombia del periodo extendido, con la misma
                      regla del feed oficial: sin servicio laboral (o de sabado) y con servicio de
                      domingo-festivo; se quitan las filas vacias
  feed_info.txt       se agrega (el oficial no lo trae) con la version derivada

Antes de extender, compara los festivos que trae el feed oficial con los calculados para los
mismos anos y deja las diferencias en el reporte.

Salidas en ingestion/data/gtfs/<version>/ (gtfs.zip no se versiona: el feed fuente no tiene
licencia de redistribucion):
  gtfs.zip         el feed derivado; zip determinista (mismo SHA-256 al regenerarlo)
  provenance.json  registros data_provenance: OFFICIAL (feed del Metro) y ASSUMED (extension)
  reporte.json     festivos agregados y diferencias con el feed oficial

Y registra el feed derivado en versions.json.

Uso:
  py derivar_gtfs_metro.py config\\metro_2025.json
  py derivar_gtfs_metro.py config\\metro_2025.json --no-registrar
"""

from __future__ import annotations

import argparse
import csv
import io
import json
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
    reporte = {
        "fuente": {"gtfs_id": fuente["id"], "path": fuente["path"], "sha256": fuente["sha256"]},
        "calendario_oficial_hasta": fin_fuente.isoformat(),
        "extendido_hasta": hasta.isoformat(),
        "servicios_extendidos": extendidos,
        "festivos_agregados": agregados,
        "comparacion_festivos_oficiales": comparacion,
        "rutas": len(rutas),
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
