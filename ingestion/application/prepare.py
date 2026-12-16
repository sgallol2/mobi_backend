"""
Caso de uso: preparar una fuente para reproduccion.

Lee la fuente cruda una sola vez (S3 Raw), une sus archivos y la deja en la zona de trabajo
ordenada y particionada por hora local:

    replay/<source_id>/particiones/<AAAA-MM-DD>/<HH>.jsonl.gz
    replay/<source_id>/cuarentena.jsonl.gz      (sin instante: no se pueden ubicar en el tiempo)
    replay/<source_id>/manifest.json

Cada tick lee solo las particiones de su ventana, en lugar de volver a leer el CSV completo.
No valida coordenadas ni quita duplicados: el replay se comporta como una agencia y esas reglas
las aplica el normalizador, igual para todas las fuentes.
"""

from __future__ import annotations

import gzip
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from ..domain.telemetry import QualityFlag, TelemetryRecord
from .ports import Almacen, FuenteTelemetria


def prefijo_replay(source_id: str) -> str:
    return f"replay/{source_id}"


def ruta_particion(source_id: str, instante: datetime, zona: ZoneInfo) -> str:
    local = instante.astimezone(zona)
    return f"{prefijo_replay(source_id)}/particiones/{local:%Y-%m-%d}/{local:%H}.jsonl.gz"


def _jsonl_gz(registros: list[TelemetryRecord]) -> bytes:
    texto = "".join(json.dumps(r.a_dict(), ensure_ascii=False) + "\n" for r in registros)
    return gzip.compress(texto.encode("utf-8"))


def leer_particion(datos: bytes | None) -> list[TelemetryRecord]:
    if not datos:
        return []
    return [TelemetryRecord.de_dict(json.loads(linea))
            for linea in gzip.decompress(datos).decode("utf-8").splitlines() if linea]


def preparar(fuente: FuenteTelemetria, trabajo: Almacen, source_id: str, zona: ZoneInfo) -> dict:
    validos, cuarentena = [], []
    for r in fuente.leer():
        if r.event_ts is None:
            cuarentena.append(r.con_bandera(QualityFlag.INVALID_TS))
        else:
            validos.append(r)
    validos.sort(key=lambda r: (r.event_ts, r.vehicle_key, r.source_record_ref))

    particiones: dict[str, list[TelemetryRecord]] = defaultdict(list)
    for r in validos:
        particiones[ruta_particion(source_id, r.event_ts, zona)].append(r)
    for ruta, regs in particiones.items():
        trabajo.escribir(ruta, _jsonl_gz(regs))
    trabajo.escribir(f"{prefijo_replay(source_id)}/cuarentena.jsonl.gz", _jsonl_gz(cuarentena))

    banderas = Counter(b for r in validos + cuarentena for b in r.quality_flags)
    manifest = {
        "source_id": source_id,
        "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fuente": fuente.describir(),
        "validos": len(validos),
        "cuarentena": len(cuarentena),
        "banderas": dict(banderas),
        "rango": {"desde": validos[0].event_ts.isoformat() if validos else None,
                  "hasta": validos[-1].event_ts.isoformat() if validos else None},
        "rutas": dict(Counter(r.source_route_code for r in validos)),
        "particiones": {k: len(v) for k, v in sorted(particiones.items())},
    }
    trabajo.escribir(f"{prefijo_replay(source_id)}/manifest.json",
                     json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
    return manifest
