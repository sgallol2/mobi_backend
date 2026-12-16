"""Normalizador: registro de fuentes, decodificacion, rechazos, duplicados, orden y event_id."""

import json
from datetime import datetime, timezone

from ingestion.application.ports import Recepcion, TipoReceptor
from ingestion.infrastructure.contracts import envelope, raw
from ingestion.infrastructure.entrypoints.wiring import procesar_lote
from ingestion.infrastructure.publishers import PublicadorMemoria
from ingestion.infrastructure.raw_codec import CodificadorRaw

UTC = timezone.utc
RECIBIDO = datetime(2026, 12, 9, 12, 10, tzinfo=UTC)


def registro(ts: str, ref: str = "r#1", vehiculo: str = "6522", lat=6.28, **extra) -> dict:
    return {"source_id": "otra_fuente", "source_record_ref": ref, "source_vehicle_id": vehiculo,
            "plate": "EQR887", "event_ts": ts, "lat": lat, "lon": -75.55, "speed_mps": 5.0,
            "source_route_code": "041 I", "source_trip_ref": "d1", "trip_start_ts": None, **extra}


def recepcion(cuerpo, source_id="prueba", tipo=TipoReceptor.HTTP_PUSH, raw_id="x") -> Recepcion:
    payload = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode()
    return Recepcion(raw_id=raw_id, source_id=source_id, receiver_type=tipo, receiver_id="t",
                     received_at=RECIBIDO, content_type="application/json", payload=payload,
                     request_id="req-1")


def salida(res, topic="telemetry.vehicle-position"):
    return [m for m in res.mensajes if m.topic == topic]


def rechazos(res):
    return [raw.RawTelemetry.FromString(m.valor) for m in salida(res, "telemetry.raw.rejected")]


def test_publica_en_vivo_con_el_source_id_de_la_recepcion(normalizador):
    res = normalizador().normalizar([recepcion(registro("2026-12-09T12:05:00+00:00"))])
    (m,) = salida(res)
    e = envelope.EventEnvelope.FromString(m.valor)
    assert m.clave == b"prueba:6522"  # nunca el source_id del cuerpo
    assert e.ingestion.source_id == "prueba"
    assert e.ingestion.source_mode == envelope.LIVE
    assert e.ingestion.ingest_ts.ToDatetime(UTC) == RECIBIDO
    assert e.trace_id == "req-1"
    # sin original_event_ts en el cuerpo, el original es el mismo event_ts
    assert e.ingestion.original_event_ts.ToDatetime(UTC) == datetime(2026, 12, 9, 12, 5, tzinfo=UTC)


def test_fuente_desconocida_o_contenido_ilegible_van_a_rejected(normalizador):
    n = normalizador()
    res = n.normalizar([recepcion(registro("2026-12-09T12:05:00+00:00"), source_id="nadie"),
                        recepcion(b"{no es json"),
                        recepcion({"source_record_ref": "r#1"}),
                        recepcion(registro("2026-12-09T12:05:00"))])  # sin zona horaria
    motivos = [r.reject_reason.split(":")[0] for r in rechazos(res)]
    assert motivos == ["UNKNOWN_SOURCE", "DECODE_ERROR", "DECODE_ERROR", "DECODE_ERROR"]
    assert not salida(res)
    assert rechazos(res)[1].payload == b"{no es json"  # el original, para reprocesar


def test_un_lote_puede_traer_varios_registros_y_solo_se_rechaza_el_invalido(normalizador):
    cuerpo = [registro("2026-12-09T12:05:00+00:00", "r#1"),
              registro("2026-12-09T12:06:00+00:00", "r#2", lat=0.0)]
    res = normalizador().normalizar([recepcion(cuerpo)])
    assert len(salida(res)) == 1
    (r,) = rechazos(res)
    assert r.reject_reason.startswith("INVALID_COORD")
    assert r.attributes["source_record_ref"] == "r#2"


def test_misma_posicion_recibida_dos_veces_tiene_el_mismo_event_id(normalizador):
    n = normalizador()
    a = n.normalizar([recepcion(registro("2026-12-09T12:05:00+00:00", "r#1"), raw_id="a")])
    b = n.normalizar([recepcion(registro("2026-12-09T07:05:00-05:00", "r#9"), raw_id="b")])
    ids = [envelope.EventEnvelope.FromString(m.valor).event_id for m in salida(a) + salida(b)]
    assert ids[0] == ids[1]  # vehiculo + instante (en UTC): Monitoreo descarta el segundo
    # dentro de un mismo lote, el repetido ni siquiera se publica
    res = n.normalizar([recepcion(registro("2026-12-09T12:07:00+00:00")),
                        recepcion(registro("2026-12-09T12:07:00+00:00"))])
    assert len(salida(res)) == 1 and res.duplicados == 1


def test_fuera_de_orden_entre_lotes_se_marca(normalizador):
    n = normalizador()
    n.normalizar([recepcion(registro("2026-12-09T12:05:00+00:00"))])
    res = n.normalizar([recepcion(registro("2026-12-09T12:04:00+00:00"))])
    (m,) = salida(res)
    assert "OUT_OF_ORDER" in envelope.EventEnvelope.FromString(m.valor).ingestion.quality_flags


def test_replay_conserva_corrida_e_instante_original(normalizador):
    cuerpo = registro("2026-12-09T12:05:00+00:00",
                      original_event_ts="2026-03-19T12:05:00+00:00")
    rec = recepcion(cuerpo, tipo=TipoReceptor.REPLAY)
    rec = Recepcion(**{**rec.__dict__, "attributes": {"replay_run_id": "r1"}})
    (m,) = salida(normalizador().normalizar([rec]))
    e = envelope.EventEnvelope.FromString(m.valor)
    assert e.ingestion.source_mode == envelope.REPLAY and e.ingestion.replay_run_id == "r1"
    assert e.ingestion.original_event_ts.ToDatetime(UTC) == datetime(2026, 3, 19, 12, 5, tzinfo=UTC)
    assert e.event_ts.ToDatetime(UTC) == datetime(2026, 12, 9, 12, 5, tzinfo=UTC)


def test_mensaje_de_raw_que_no_es_rawtelemetry_va_a_rejected(normalizador):
    codec = CodificadorRaw()
    bueno = codec.codificar(recepcion(registro("2026-12-09T12:05:00+00:00")), "telemetry.raw")
    pub = PublicadorMemoria()
    res = procesar_lote(normalizador(), [(b"prueba", b"\xff\xff basura"),
                                         (bueno.clave, bueno.valor)], pub)
    assert res.rechazados == 1 and res.publicados == 1
    (r,) = [raw.RawTelemetry.FromString(m.valor) for m in pub.mensajes
            if m.topic == "telemetry.raw.rejected"]
    assert r.reject_reason.startswith("INVALID_RAW_ENVELOPE")
    assert r.source_id == "prueba" and r.payload == b"\xff\xff basura"


def test_codec_raw_ida_y_vuelta():
    codec = CodificadorRaw()
    rec = Recepcion(raw_id="1", source_id="s", receiver_type=TipoReceptor.PULL, receiver_id="p",
                    received_at=RECIBIDO, content_type="application/x-protobuf", payload=b"\x01",
                    request_id="etag", attributes={"url": "https://x"})
    m = codec.codificar(rec, "telemetry.raw")
    assert m.clave == b"s"
    assert codec.decodificar(m.valor) == rec
