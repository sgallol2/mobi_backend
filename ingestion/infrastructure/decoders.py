"""
Decodificadores del normalizador: contenido de una recepcion -> TelemetryRecord. Uno por formato
del registro de fuentes. El source_id siempre sale de la recepcion, nunca del contenido.

| Formato           | Content-Type             | Para                                        |
|-------------------|--------------------------|---------------------------------------------|
| `mobi_json_v1`    | application/json         | Formato publico recomendado a las agencias  |
| `gtfs_rt`         | application/x-protobuf   | GTFS Realtime FeedMessage (VehiclePosition) |
| `secretaria_json` | application/json         | Replay de los CSV de la Secretaria          |
"""

from __future__ import annotations

import json
from dataclasses import fields
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from google.protobuf.message import DecodeError

from ..application.ports import FuenteRegistrada, Recepcion
from ..domain.telemetry import TelemetryRecord
from .contracts import gtfs_rt

_CAMPOS = {f.name for f in fields(TelemetryRecord)}
_OBLIGATORIOS = ("source_record_ref", "source_vehicle_id", "event_ts")


def _json(recepcion: Recepcion):
    try:
        return json.loads(recepcion.payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"JSON invalido: {e}") from e


def _instante(texto, campo: str) -> datetime | None:
    if texto in (None, ""):
        return None
    if not isinstance(texto, str):
        raise ValueError(f"{campo} debe ser texto ISO 8601")
    dt = datetime.fromisoformat(texto)
    if dt.tzinfo is None:
        raise ValueError(f"{campo} sin zona horaria: {texto}")
    return dt.astimezone(timezone.utc)


def _numero(valor, campo: str) -> float | None:
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(f"{campo} debe ser numerico")
    return float(valor)


class DecodificadorSecretariaJson:
    """JSON con los campos de TelemetryRecord (un objeto o una lista). Lo publica el receptor de
    replay de los CSV de la Secretaria; los instantes ya vienen en reloj simulado."""

    content_types = ("application/json",)

    def decodificar(self, recepcion: Recepcion, fuente: FuenteRegistrada) -> list[TelemetryRecord]:
        datos = _json(recepcion)
        objetos = datos if isinstance(datos, list) else [datos]
        registros = []
        for o in objetos:
            if not isinstance(o, dict):
                raise ValueError("Se esperaba un objeto JSON por registro")
            faltan = [c for c in _OBLIGATORIOS if not o.get(c)]
            if faltan:
                raise ValueError(f"Faltan campos: {', '.join(faltan)}")
            d = {k: v for k, v in o.items() if k in _CAMPOS}
            for c in ("plate", "lat", "lon", "speed_mps", "source_route_code", "source_trip_ref",
                      "trip_start_ts"):
                d.setdefault(c, None)
            d["source_id"] = recepcion.source_id
            r = TelemetryRecord.de_dict(d)
            if r.event_ts.tzinfo is None:
                raise ValueError(f"event_ts sin zona horaria: {o['event_ts']}")
            registros.append(r)
        return registros


class DecodificadorMobiJsonV1:
    """Formato publico de MOBI para agencias (documentado en /docs del receptor):

    {"positions": [{"vehicle_id": "6522", "timestamp": "2026-12-16T07:05:00-05:00",
                    "lat": 6.28, "lon": -75.55,
                    "plate": "EQR887", "speed_mps": 5.0, "route_code": "041 I",
                    "trip_ref": "despacho-123", "trip_start": "2026-12-16T07:00:00-05:00",
                    "boarded": 1, "alighted": 0, "record_id": "abc-1"}]}

    Obligatorios: vehicle_id, timestamp (ISO 8601 con zona), lat, lon. Si falta uno en una
    posicion, se rechaza todo el envio (es un error de integracion, no de un dato).
    """

    content_types = ("application/json",)

    def decodificar(self, recepcion: Recepcion, fuente: FuenteRegistrada) -> list[TelemetryRecord]:
        datos = _json(recepcion)
        if not isinstance(datos, dict) or not isinstance(datos.get("positions"), list):
            raise ValueError('Se esperaba {"positions": [...]}')
        registros = []
        for i, p in enumerate(datos["positions"]):
            if not isinstance(p, dict):
                raise ValueError(f"positions[{i}] no es un objeto")
            faltan = [c for c in ("vehicle_id", "timestamp", "lat", "lon") if p.get(c) in (None, "")]
            if faltan:
                raise ValueError(f"positions[{i}]: faltan {', '.join(faltan)}")
            ts = _instante(p["timestamp"], f"positions[{i}].timestamp")
            registros.append(TelemetryRecord(
                source_id=recepcion.source_id,
                source_record_ref=str(p.get("record_id") or f"{recepcion.raw_id}#{i}"),
                source_vehicle_id=str(p["vehicle_id"]),
                plate=str(p["plate"]) if p.get("plate") else None,
                event_ts=ts,
                lat=_numero(p["lat"], f"positions[{i}].lat"),
                lon=_numero(p["lon"], f"positions[{i}].lon"),
                speed_mps=_numero(p.get("speed_mps"), f"positions[{i}].speed_mps"),
                source_route_code=str(p["route_code"]) if p.get("route_code") else None,
                source_trip_ref=str(p["trip_ref"]) if p.get("trip_ref") else None,
                trip_start_ts=_instante(p.get("trip_start"), f"positions[{i}].trip_start"),
                boarded=int(p["boarded"]) if p.get("boarded") is not None else None,
                alighted=int(p["alighted"]) if p.get("alighted") is not None else None,
            ))
        return registros


class DecodificadorGtfsRt:
    """GTFS Realtime FeedMessage: una posicion por entidad con `vehicle`. Las entidades sin
    posicion (solo TripUpdate o Alert) se ignoran. El instante es el de la entidad o, si falta,
    el de la cabecera del feed. Reutilizable por el consultor de feeds (etapa 3)."""

    content_types = ("application/x-protobuf", "application/octet-stream")

    def decodificar(self, recepcion: Recepcion, fuente: FuenteRegistrada) -> list[TelemetryRecord]:
        try:
            feed = gtfs_rt.FeedMessage.FromString(recepcion.payload)
        except DecodeError as e:
            raise ValueError(f"No es un FeedMessage de GTFS-RT: {e}") from e
        zona = ZoneInfo(fuente.zona_horaria)
        registros = []
        for e in feed.entity:
            if not e.HasField("vehicle") or not e.vehicle.HasField("position"):
                continue
            vp = e.vehicle
            segundos = vp.timestamp or feed.header.timestamp
            if not segundos:
                raise ValueError(f"Entidad {e.id} sin timestamp (ni en la cabecera)")
            vehiculo = vp.vehicle.id or vp.vehicle.label or vp.vehicle.license_plate
            if not vehiculo:
                raise ValueError(f"Entidad {e.id} sin identificador de vehiculo")
            ts = datetime.fromtimestamp(segundos, tz=timezone.utc)
            inicio = None
            if vp.trip.start_date and vp.trip.start_time:
                h, m, s = (int(x) for x in vp.trip.start_time.split(":"))
                fecha = datetime.strptime(vp.trip.start_date, "%Y%m%d").replace(tzinfo=zona)
                # GTFS cuenta las horas desde el inicio del dia de servicio y admite >= 24.
                inicio = (fecha + timedelta(hours=h, minutes=m, seconds=s)).astimezone(timezone.utc)
            registros.append(TelemetryRecord(
                source_id=recepcion.source_id,
                source_record_ref=f"{e.id}@{segundos}",
                source_vehicle_id=vehiculo,
                plate=vp.vehicle.license_plate or None,
                event_ts=ts,
                lat=vp.position.latitude,
                lon=vp.position.longitude,
                speed_mps=vp.position.speed if vp.position.HasField("speed") else None,
                source_route_code=vp.trip.route_id or None,
                source_trip_ref=vp.trip.trip_id or None,
                trip_start_ts=inicio,
            ))
        return registros


def decodificadores() -> dict:
    """Formato del registro de fuentes -> decodificador."""
    return {"secretaria_json": DecodificadorSecretariaJson(),
            "mobi_json_v1": DecodificadorMobiJsonV1(),
            "gtfs_rt": DecodificadorGtfsRt()}


def content_types_por_formato() -> dict[str, tuple[str, ...]]:
    return {formato: d.content_types for formato, d in decodificadores().items()}
