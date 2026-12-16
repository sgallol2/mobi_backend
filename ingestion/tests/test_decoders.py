"""Decodificadores del formato publico (mobi_json_v1) y de GTFS Realtime."""

import json
from datetime import datetime, timezone

import pytest

from ingestion.application.ports import FuenteRegistrada, Recepcion
from ingestion.infrastructure.contracts import gtfs_rt
from ingestion.infrastructure.decoders import DecodificadorGtfsRt, DecodificadorMobiJsonV1

UTC = timezone.utc
FUENTE = FuenteRegistrada(source_id="agencia", formato="x", zona_horaria="America/Bogota")


def rec(payload: bytes) -> Recepcion:
    return Recepcion(raw_id="raw-1", source_id="agencia", receiver_type="HTTP_PUSH",
                     receiver_id="t", received_at=datetime(2026, 12, 16, tzinfo=UTC),
                     content_type="application/json", payload=payload)


def mobi(*posiciones) -> bytes:
    return json.dumps({"positions": list(posiciones)}).encode()


def test_mobi_json_v1_completo_y_minimo():
    regs = DecodificadorMobiJsonV1().decodificar(rec(mobi(
        {"vehicle_id": 6522, "timestamp": "2026-12-16T07:05:00-05:00", "lat": 6.28, "lon": -75.55,
         "plate": "EQR887", "speed_mps": 5, "route_code": "041 I", "trip_ref": "d1",
         "trip_start": "2026-12-16T07:00:00-05:00", "boarded": 2, "alighted": 0,
         "record_id": "abc"},
        {"vehicle_id": "7", "timestamp": "2026-12-16T12:06:00Z", "lat": 6.2, "lon": -75.5},
    )), FUENTE)
    a, b = regs
    assert a.source_id == "agencia" and a.vehicle_key == "agencia:6522"
    assert a.event_ts == datetime(2026, 12, 16, 12, 5, tzinfo=UTC)
    assert a.trip_start_ts == datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    assert (a.plate, a.speed_mps, a.source_route_code, a.boarded) == ("EQR887", 5.0, "041 I", 2)
    assert a.source_record_ref == "abc"
    assert b.source_record_ref == "raw-1#1" and b.plate is None and b.trip_start_ts is None


@pytest.mark.parametrize("cuerpo", [
    b"[]",
    mobi({"timestamp": "2026-12-16T12:06:00Z", "lat": 6.2, "lon": -75.5}),          # sin vehiculo
    mobi({"vehicle_id": "1", "timestamp": "2026-12-16T12:06:00", "lat": 6.2, "lon": -75.5}),  # sin zona
    mobi({"vehicle_id": "1", "timestamp": "2026-12-16T12:06:00Z", "lat": "6,2", "lon": -75.5}),
])
def test_mobi_json_v1_invalido(cuerpo):
    with pytest.raises(ValueError):
        DecodificadorMobiJsonV1().decodificar(rec(cuerpo), FUENTE)


def feed() -> bytes:
    f = gtfs_rt.FeedMessage()
    f.header.gtfs_realtime_version = "2.0"
    f.header.timestamp = 1797_000_000
    e = f.entity.add(id="e1")
    e.vehicle.vehicle.id = "bus-9"
    e.vehicle.vehicle.license_plate = "ABC123"
    e.vehicle.position.latitude = 6.25
    e.vehicle.position.longitude = -75.56
    e.vehicle.position.speed = 7.5
    e.vehicle.timestamp = 1797_000_100
    e.vehicle.trip.route_id = "041"
    e.vehicle.trip.trip_id = "t-1"
    e.vehicle.trip.start_date = "20261216"
    e.vehicle.trip.start_time = "25:10:00"  # GTFS admite horas >= 24
    sin_ts = f.entity.add(id="e2")          # usa el instante de la cabecera
    sin_ts.vehicle.vehicle.label = "B-10"
    sin_ts.vehicle.position.latitude = 6.2
    sin_ts.vehicle.position.longitude = -75.5
    alerta = f.entity.add(id="e3")          # sin posicion: se ignora
    alerta.alert.header_text.translation.add(text="x")
    return f.SerializeToString()


def test_gtfs_rt_vehicle_positions():
    a, b = DecodificadorGtfsRt().decodificar(rec(feed()), FUENTE)
    assert a.vehicle_key == "agencia:bus-9" and a.plate == "ABC123"
    assert a.event_ts == datetime.fromtimestamp(1797_000_100, tz=UTC)
    assert a.source_record_ref == "e1@1797000100"
    assert a.speed_mps == 7.5 and a.source_route_code == "041" and a.source_trip_ref == "t-1"
    # 25:10 del 16 de diciembre en Medellin = 17 de diciembre 01:10 -05:00 = 06:10 UTC
    assert a.trip_start_ts == datetime(2026, 12, 17, 6, 10, tzinfo=UTC)
    assert b.source_vehicle_id == "B-10" and b.speed_mps is None
    assert b.event_ts == datetime.fromtimestamp(1797_000_000, tz=UTC)


def test_gtfs_rt_ilegible():
    with pytest.raises(ValueError):
        DecodificadorGtfsRt().decodificar(rec(b"\xff\xff no es protobuf"), FUENTE)
