"""lake-sink: rutas y particiones del lago, contenido de Raw y Trusted, vaciado y confirmacion."""

import base64
import gzip
import io
import json
from datetime import datetime, timedelta, timezone

import pyarrow.parquet as pq
import pytest

from ingestion.application.config import cargar_config_lake_sink
from ingestion.application.lake_sink import LakeSink
from ingestion.application.ports import MensajeConsumido, Recepcion, TipoReceptor
from ingestion.infrastructure.lake_formats import SerializadorArchivos, TraductorProtobuf
from ingestion.infrastructure.raw_codec import CodificadorRaw
from ingestion.infrastructure.storage import AlmacenLocal

UTC = timezone.utc
RECIBIDO = datetime(2026, 12, 10, 1, 30, tzinfo=UTC)   # 20:30 del 9 de diciembre en Medellin


def registro(ts: str, ref: str = "r#1", vehiculo: str = "6522", lat=6.28) -> dict:
    return {"source_id": "x", "source_record_ref": ref, "source_vehicle_id": vehiculo,
            "plate": "EQR887", "event_ts": ts, "lat": lat, "lon": -75.55, "speed_mps": 5.0,
            "source_route_code": "041 I", "source_trip_ref": "d1",
            "trip_start_ts": "2026-12-10T01:00:00+00:00", "boarded": 2, "alighted": 1,
            "original_event_ts": "2026-03-19T00:20:00+00:00"}


def recepcion(cuerpo, tipo=TipoReceptor.HTTP_PUSH, raw_id="raw-1") -> Recepcion:
    payload = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode()
    return Recepcion(raw_id=raw_id, source_id="prueba", receiver_type=tipo, receiver_id="http-test",
                     received_at=RECIBIDO, content_type="application/json", payload=payload,
                     request_id="req-1", attributes={"replay_run_id": "run-1"})


def consumido(m, particion=0, offset=0) -> MensajeConsumido:
    return MensajeConsumido(m.topic, particion, offset, m.clave, m.valor, RECIBIDO)


class Reloj:
    def __init__(self):
        self.t = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.t


@pytest.fixture
def lago(tmp_path):
    return AlmacenLocal(tmp_path)


def sink(lago, **kw) -> LakeSink:
    return LakeSink(lago, TraductorProtobuf("America/Bogota"), SerializadorArchivos(), **kw)


@pytest.fixture
def mensajes(normalizador):
    """Una recepcion con dos posiciones (una invalida): raw, vehicle-position y rejected."""
    rec = recepcion([registro("2026-12-10T01:25:00+00:00"),
                     registro("2026-12-10T01:26:00+00:00", ref="r#2", lat=99.0)])
    raw = CodificadorRaw().codificar(rec, "telemetry.raw")
    res = normalizador().normalizar([rec])
    salida = [m for m in res.mensajes if m.topic == "telemetry.vehicle-position"]
    rechazos = [m for m in res.mensajes if m.topic == "telemetry.raw.rejected"]
    assert len(salida) == 1 and len(rechazos) == 1
    return raw, salida[0], rechazos[0]


def jsonl(datos: bytes) -> list[dict]:
    return [json.loads(l) for l in gzip.decompress(datos).decode("utf-8").splitlines()]


def test_cada_topic_va_a_su_zona_con_particiones_locales(lago, mensajes):
    raw, vp, rej = mensajes
    s = sink(lago)
    s.agregar([consumido(raw, 1, 7), consumido(vp, 2, 40), consumido(rej, 1, 3)])
    r = s.vaciar()
    assert r["mensajes"] == 3 and r["archivos"] == 3
    # 01:25 UTC del 10 es 20:25 del 9 en Medellin: el dia de servicio no se parte en UTC
    assert lago.listar("") == [
        "raw/quarantine/source_id=prueba/ingest_date=2026-12-09/"
        "part-telemetry.raw.rejected-1-000000000003-000000000003.jsonl.gz",
        "raw/telemetry/source_id=prueba/ingest_date=2026-12-09/"
        "part-telemetry.raw-1-000000000007-000000000007.jsonl.gz",
        "trusted/vehicle_position/event_date=2026-12-09/source_mode=LIVE/"
        "part-telemetry.vehicle-position-2-000000000040-000000000040.parquet",
    ]


def test_raw_guarda_el_original_tal_cual_y_la_cuarentena_su_motivo(lago, mensajes):
    raw, _, rej = mensajes
    s = sink(lago)
    s.agregar([consumido(raw, 0, 1), consumido(rej, 0, 2)])
    s.vaciar()
    (fila,) = jsonl(lago.leer(lago.listar("raw/telemetry")[0]))
    original = json.loads(fila["payload"])
    assert fila["payload_encoding"] == "utf-8" and len(original) == 2  # el cuerpo de la agencia
    assert fila["raw_id"] == "raw-1" and fila["receiver_type"] == "HTTP_PUSH"
    assert fila["received_at"] == "2026-12-10T01:30:00+00:00"
    assert fila["attributes"] == {"replay_run_id": "run-1"}
    assert (fila["kafka_topic"], fila["kafka_partition"], fila["kafka_offset"]) == ("telemetry.raw", 0, 1)
    assert "reject_reason" not in fila
    (q,) = jsonl(lago.leer(lago.listar("raw/quarantine")[0]))
    assert q["reject_reason"].startswith("INVALID_COORD")


def test_trusted_es_parquet_con_columnas_planas(lago, mensajes):
    _, vp, _ = mensajes
    s = sink(lago)
    s.agregar([consumido(vp, 0, 5)])
    s.vaciar()
    tabla = pq.read_table(io.BytesIO(lago.leer(lago.listar("trusted")[0])))
    assert "event_date" not in tabla.column_names and "source_mode" not in tabla.column_names
    (f,) = tabla.to_pylist()
    assert f["vehicle_key"] == "prueba:6522" and f["license_plate"] == "EQR887"
    assert f["wheelchair_accessible"] == "WHEELCHAIR_ACCESSIBLE"
    assert f["route_id"] and f["source_route_code"] == "041 I"
    assert f["event_ts"] == datetime(2026, 12, 10, 1, 25, tzinfo=UTC)
    assert f["original_event_ts"] == datetime(2026, 3, 19, 0, 20, tzinfo=UTC)
    assert f["ingest_ts"] == RECIBIDO
    assert (f["lat"], f["speed_mps"], f["boarded"], f["alighted"]) == (6.28, 5.0, 2, 1)
    assert f["bearing"] is None and f["kafka_offset"] == 5
    assert isinstance(f["quality_flags"], list) and len(f["event_id"]) == 36


def test_simulado_y_vivo_quedan_en_particiones_distintas(lago, normalizador):
    rec = recepcion(registro("2026-12-10T01:25:00+00:00"), tipo=TipoReceptor.REPLAY)
    (vp,) = [m for m in normalizador().normalizar([rec]).mensajes]
    s = sink(lago)
    s.agregar([consumido(vp)])
    s.vaciar()
    (ruta,) = lago.listar("trusted")
    assert "/source_mode=REPLAY/" in ruta
    assert pq.read_table(io.BytesIO(lago.leer(ruta))).to_pylist()[0]["replay_run_id"] == "run-1"


def test_lo_que_no_cumple_el_contrato_no_se_pierde(lago):
    basura = MensajeConsumido("telemetry.vehicle-position", 0, 9, b"k", b"\xff\x00no-proto", RECIBIDO)
    s = sink(lago)
    s.agregar([basura])
    s.vaciar()
    (ruta,) = lago.listar("")
    assert ruta.startswith("raw/undecodable/topic=telemetry.vehicle-position/ingest_date=2026-12-09/")
    (f,) = jsonl(lago.leer(ruta))
    assert base64.b64decode(f["value_base64"]) == b"\xff\x00no-proto" and f["error"]


def test_un_archivo_por_particion_de_kafka_con_el_rango_de_offsets(lago, mensajes):
    raw, _, _ = mensajes
    s = sink(lago)
    s.agregar([consumido(raw, 0, 10), consumido(raw, 0, 11), consumido(raw, 2, 4)])
    s.vaciar()
    nombres = [r.rsplit("/", 1)[1] for r in lago.listar("raw/telemetry")]
    assert nombres == ["part-telemetry.raw-0-000000000010-000000000011.jsonl.gz",
                       "part-telemetry.raw-2-000000000004-000000000004.jsonl.gz"]
    # releer el mismo tramo sobrescribe el mismo archivo (no duplica)
    s.agregar([consumido(raw, 0, 10), consumido(raw, 0, 11)])
    s.vaciar()
    assert len(lago.listar("raw/telemetry")) == 2
    assert len(jsonl(lago.leer(lago.listar("raw/telemetry")[0]))) == 2


def test_vacia_por_tiempo_o_por_cantidad(lago, mensajes):
    raw, _, _ = mensajes
    reloj = Reloj()
    s = sink(lago, cada=timedelta(minutes=5), max_mensajes=3, reloj=reloj)
    assert not s.debe_vaciar()  # sin mensajes no escribe archivos vacios
    s.agregar([consumido(raw, 0, 1)])
    reloj.t += timedelta(minutes=4)
    assert not s.debe_vaciar()
    reloj.t += timedelta(minutes=1)
    assert s.debe_vaciar()
    s.vaciar()
    s.agregar([consumido(raw, 0, i) for i in range(2, 5)])
    assert s.debe_vaciar()  # 3 mensajes: llego al maximo antes del intervalo


class LagoQueFalla(AlmacenLocal):
    fallar = True

    def escribir(self, ruta, datos):
        if self.fallar:
            raise ConnectionError("S3 no disponible (simulado)")
        super().escribir(ruta, datos)


def test_si_falla_la_escritura_conserva_el_bufer(tmp_path, mensajes):
    raw, vp, _ = mensajes
    lago = LagoQueFalla(tmp_path)
    s = sink(lago)
    s.agregar([consumido(raw, 0, 1), consumido(vp, 0, 1)])
    with pytest.raises(ConnectionError):
        s.vaciar()   # quien llama no confirma la posicion en Kafka
    assert s.pendientes == 2
    lago.fallar = False
    assert s.vaciar()["archivos"] == 2 and s.pendientes == 0


def test_config_rechaza_topics_que_no_sabe_escribir():
    cfg = cargar_config_lake_sink(json.dumps({"lago_uri": "s3://b/lago"}))
    assert cfg.grupo == "lake-sink" and len(cfg.topics) == 3 and cfg.cada_s == 120
    with pytest.raises(ValueError, match="incident.report"):
        cargar_config_lake_sink(json.dumps({"lago_uri": "x", "kafka": {"topics": ["incident.report"]}}))
