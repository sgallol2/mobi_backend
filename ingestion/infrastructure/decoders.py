"""
Decodificadores del normalizador: contenido de una recepcion -> TelemetryRecord. Uno por formato
del registro de fuentes. El source_id siempre sale de la recepcion, nunca del contenido.
"""

from __future__ import annotations

import json
from dataclasses import fields

from ..application.ports import Recepcion
from ..domain.telemetry import TelemetryRecord

_CAMPOS = {f.name for f in fields(TelemetryRecord)}
_OBLIGATORIOS = ("source_record_ref", "source_vehicle_id", "event_ts")


class DecodificadorSecretariaJson:
    """JSON con los campos de TelemetryRecord (un objeto o una lista). Lo publica el receptor de
    replay de los CSV de la Secretaria; los instantes ya vienen en reloj simulado."""

    content_types = ("application/json",)

    def decodificar(self, recepcion: Recepcion) -> list[TelemetryRecord]:
        try:
            datos = json.loads(recepcion.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise ValueError(f"JSON invalido: {e}") from e
        objetos = datos if isinstance(datos, list) else [datos]
        registros = []
        for o in objetos:
            if not isinstance(o, dict):
                raise ValueError("Se esperaba un objeto JSON por registro")
            faltan = [c for c in _OBLIGATORIOS if not o.get(c)]
            if faltan:
                raise ValueError(f"Faltan campos: {', '.join(faltan)}")
            d = {k: v for k, v in o.items() if k in _CAMPOS}
            d.setdefault("plate", None)
            for c in ("lat", "lon", "speed_mps", "source_route_code", "source_trip_ref",
                      "trip_start_ts"):
                d.setdefault(c, None)
            d["source_id"] = recepcion.source_id
            r = TelemetryRecord.de_dict(d)
            if r.event_ts.tzinfo is None:
                raise ValueError(f"event_ts sin zona horaria: {o['event_ts']}")
            registros.append(r)
        return registros


def decodificadores() -> dict:
    """Formato del registro de fuentes -> decodificador."""
    return {"secretaria_json": DecodificadorSecretariaJson()}
