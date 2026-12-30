"""
Adaptador de salida: registro interno -> EventEnvelope con VehiclePosition (GTFS-RT).

- vehicle.id = vehicle_key (clave de particion), label y license_plate = placa,
  wheelchair_accessible segun la lista curada de flota (si no esta: UNKNOWN).
- trip: route_id y trip_id del GTFS; start_date/start_time = salida del despacho (identifica la
  ejecucion de un viaje basado en frecuencias).
- timestamp y event_ts = event_ts del registro (en el replay ya viene en reloj simulado); el
  instante de la fuente va en ingestion.original_event_ts.
- event_id deterministico para todas las fuentes: (vehicle_key, event_ts). Un reintento, o la
  misma posicion recibida dos veces, produce el mismo id y Monitoreo la descarta.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from google.protobuf.timestamp_pb2 import Timestamp

from ..application.ports import ContextoPublicacion, Mensaje, RutaGtfs
from .contracts import envelope, gtfs_rt
from ..domain.telemetry import QualityFlag, TelemetryRecord, normalizar_placa

EVENT_TYPE = "telemetry.vehicle-position"
SCHEMA_VERSION = 1
NS_EVENTOS = uuid.UUID("2b0f7e0a-4d4f-4f43-9d7c-6a1d6c0b5e11")
MODOS = {"LIVE": envelope.LIVE, "REPLAY": envelope.REPLAY, "SIMULATED": envelope.SIMULATED}


def _ts(dt: datetime) -> Timestamp:
    t = Timestamp()
    t.FromDatetime(dt)
    return t


def id_evento(registro: TelemetryRecord) -> str:
    return str(uuid.uuid5(NS_EVENTOS, f"{registro.vehicle_key}|{registro.event_ts.astimezone(timezone.utc).isoformat()}"))


class CodificadorGtfsRt:
    def __init__(self, topic: str):
        self.topic = topic

    def codificar(self, registro: TelemetryRecord, ruta: RutaGtfs | None,
                  ctx: ContextoPublicacion) -> Mensaje:
        zona = ZoneInfo(ctx.zona_horaria)
        instante = registro.event_ts
        banderas = list(registro.quality_flags)

        vp = gtfs_rt.VehiclePosition()
        vp.timestamp = int(instante.timestamp())
        vp.vehicle.id = registro.vehicle_key
        if registro.plate:
            vp.vehicle.label = registro.plate
            vp.vehicle.license_plate = registro.plate
            vp.vehicle.wheelchair_accessible = (
                gtfs_rt.VehicleDescriptor.WHEELCHAIR_ACCESSIBLE
                if normalizar_placa(registro.plate) in ctx.placas_accesibles
                else gtfs_rt.VehicleDescriptor.UNKNOWN)
        vp.position.latitude = registro.lat
        vp.position.longitude = registro.lon
        if registro.speed_mps is not None:
            vp.position.speed = registro.speed_mps

        if ruta is None:
            banderas.append(QualityFlag.ROUTE_NOT_IN_GTFS)
        else:
            vp.trip.route_id = ruta.route_id
            if ruta.trip_id:
                vp.trip.trip_id = ruta.trip_id
            if ruta.direction_id is not None:
                vp.trip.direction_id = ruta.direction_id
            if registro.trip_start_ts:
                salida = registro.trip_start_ts.astimezone(zona)
                vp.trip.start_date = salida.strftime("%Y%m%d")
                vp.trip.start_time = salida.strftime("%H:%M:%S")
            vp.trip.schedule_relationship = gtfs_rt.TripDescriptor.SCHEDULED

        env = envelope.EventEnvelope(
            event_id=id_evento(registro),
            event_type=EVENT_TYPE,
            schema_version=SCHEMA_VERSION,
            trace_id=ctx.trace_id,
        )
        env.event_ts.CopyFrom(_ts(instante))
        ing = env.ingestion
        ing.source_id = registro.source_id
        ing.source_mode = MODOS[ctx.source_mode]
        ing.replay_run_id = ctx.replay_run_id
        ing.ingest_ts.CopyFrom(_ts(ctx.ingest_ts))
        ing.original_event_ts.CopyFrom(_ts(registro.original_event_ts or registro.event_ts))
        ing.gtfs_version = ctx.gtfs_version
        ing.source_record_ref = registro.source_record_ref
        ing.source_trip_ref = registro.source_trip_ref or ""
        ing.source_route_code = registro.source_route_code or ""
        ing.quality_flags.extend(banderas)
        if registro.boarded is not None:
            ing.passenger_counts.boarded = registro.boarded
        if registro.alighted is not None:
            ing.passenger_counts.alighted = registro.alighted
        env.vehicle_position.CopyFrom(vp)

        return Mensaje(
            topic=self.topic,
            clave=registro.vehicle_key.encode(),
            valor=env.SerializeToString(),
            cabeceras=(("event_type", EVENT_TYPE.encode()),
                       ("schema_version", str(SCHEMA_VERSION).encode()),
                       ("content_type", b"application/x-protobuf; message=mobi.events.v1.EventEnvelope")),
        )
