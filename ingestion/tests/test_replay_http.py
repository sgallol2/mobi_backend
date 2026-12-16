"""
El replay como agencia que envia por HTTP: reintentos, Idempotency-Key y, de punta a punta sin
Kafka, replay -> receptor HTTP -> telemetry.raw -> normalizador -> vehicle-position.
"""

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from ingestion.application.normalize import Normalizador
from ingestion.application.prepare import preparar
from ingestion.application.ports import LoteReplay
from ingestion.application.receive import Receptor
from ingestion.application.tick import ejecutar_tick
from ingestion.domain.telemetry import TelemetryRecord
from ingestion.infrastructure.contracts import envelope
from ingestion.infrastructure.credentials import CredencialesJson, hash_clave
from ingestion.infrastructure.decoders import content_types_por_formato, decodificadores
from ingestion.infrastructure.entrypoints.wiring import fuente, procesar_lote
from ingestion.infrastructure.gtfs_reference import ReferenciaGtfsZip
from ingestion.infrastructure.gtfs_rt_encoder import CodificadorGtfsRt
from ingestion.infrastructure.http_client import ErrorEnvio, SalidaHttp
from ingestion.infrastructure.http_receiver import crear_app
from ingestion.infrastructure.memory_stores import (IdempotenciaMemoria, LimitadorCubeta,
                                                    MetricasMemoria)
from ingestion.infrastructure.publishers import PublicadorMemoria
from ingestion.infrastructure.raw_codec import CodificadorRaw
from ingestion.infrastructure.sources_registry import RegistroFuentesJson
from ingestion.infrastructure.storage import AlmacenLocal

UTC = timezone.utc
CLAVE = "mobi_replay_prueba"
LOTE = LoteReplay("prueba", "r1", "2026-12-09T12:00:00+00:00", datetime(2026, 12, 9, 12, 5, tzinfo=UTC))


def registros(n):
    return [TelemetryRecord("prueba", f"ref#{i}", "1", None,
                            datetime(2026, 12, 9, 12, 0, tzinfo=UTC) + timedelta(seconds=i),
                            6.28, -75.55, None, None, None, None) for i in range(n)]


class TransporteFalso:
    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []

    def __call__(self, url, cuerpo, cabeceras, timeout):
        self.llamadas.append((url, cuerpo, dict(cabeceras)))
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_reintenta_con_la_misma_idempotency_key_respetando_retry_after():
    t = TransporteFalso([(503, {"Retry-After": "5"}, b""), ConnectionError("caido"),
                         (202, {}, b"{}")])
    pausas = []
    SalidaHttp("http://receptor:8081/", CLAVE, transporte=t, dormir=pausas.append).enviar(
        registros(2), LOTE)
    assert len(t.llamadas) == 3 and pausas == [5.0, 2.0]
    url, cuerpo, cab = t.llamadas[0]
    assert url == "http://receptor:8081/telemetry/v1/positions"
    assert cab["Authorization"] == f"Bearer {CLAVE}" and cab["X-Replay-Run-Id"] == "r1"
    assert len({c[2]["Idempotency-Key"] for c in t.llamadas}) == 1
    assert [r["source_record_ref"] for r in json.loads(cuerpo)] == ["ref#0", "ref#1"]


def test_divide_en_bloques_y_un_rechazo_definitivo_no_se_reintenta():
    t = TransporteFalso([(202, {}, b"{}"), (202, {}, b"{}"), (202, {}, b"{}")])
    SalidaHttp("http://r", CLAVE, por_envio=2, transporte=t, dormir=lambda s: None).enviar(
        registros(5), LOTE)
    assert [len(json.loads(c[1])) if c[1].startswith(b"[") else 1 for c in t.llamadas] == [2, 2, 1]
    assert len({c[2]["Idempotency-Key"] for c in t.llamadas}) == 3

    t = TransporteFalso([(401, {}, b'{"error":"unauthorized"}')])
    with pytest.raises(ErrorEnvio, match="401"):
        SalidaHttp("http://r", CLAVE, transporte=t, dormir=lambda s: None).enviar(registros(1), LOTE)
    assert len(t.llamadas) == 1


def test_sin_202_tras_los_intentos_falla_el_tick():
    t = TransporteFalso([(503, {}, b"")] * 3)
    with pytest.raises(ErrorEnvio):
        SalidaHttp("http://r", CLAVE, max_intentos=3, transporte=t, dormir=lambda s: None).enviar(
            registros(1), LOTE)


@pytest.fixture
def cadena_http(entorno, gtfs_zip):
    """Replay -> SalidaHttp -> receptor (TestClient) -> raw en memoria."""
    cfg, _ = entorno()
    trabajo = AlmacenLocal(cfg.resolver(cfg.trabajo_uri))
    preparar(fuente(cfg), trabajo, cfg.source_id, cfg.zona)
    registro = RegistroFuentesJson(json.dumps({"fuentes": [
        {"source_id": "prueba", "formato": "secretaria_json", "receptor": "HTTP_PUSH",
         "simulada": True, "gtfs_regla_codigo_ruta": "^([0-9]+)", "placas_accesibles": ["EQR887"]}]}))
    raw_kafka = PublicadorMemoria()
    caida = {"activa": False}

    class KafkaQuePuedeCaer:
        def publicar(self, mensajes):
            if caida["activa"]:
                raise ConnectionError("Kafka caido")
            raw_kafka.publicar(mensajes)

    receptor = Receptor(CredencialesJson(json.dumps({"claves": [
        {"source_id": "prueba", "sha256": hash_clave(CLAVE)}]})), registro,
        content_types_por_formato(), CodificadorRaw(), KafkaQuePuedeCaer(), LimitadorCubeta(),
        IdempotenciaMemoria(), MetricasMemoria(), receiver_id="http:test")
    cliente = TestClient(crear_app(receptor, MetricasMemoria()))

    def transporte(url, cuerpo, cabeceras, timeout):
        r = cliente.post(url.replace("http://receptor", ""), content=cuerpo, headers=cabeceras)
        return r.status_code, dict(r.headers), r.content

    salida = SalidaHttp("http://receptor", CLAVE, max_intentos=2, transporte=transporte,
                        dormir=lambda s: None)
    ref = ReferenciaGtfsZip(gtfs_zip, "^([0-9]+)")
    normalizador = Normalizador(registro, decodificadores(), lambda f: ref,
                                CodificadorGtfsRt("telemetry.vehicle-position"), CodificadorRaw())

    def tick(ahora):
        return ejecutar_tick(cfg, trabajo, salida, ahora)

    return tick, raw_kafka, normalizador, caida


def a(hh, mm):
    return datetime(2026, 12, 9, hh, mm, tzinfo=ZoneInfo("America/Bogota")).astimezone(UTC)


def test_punta_a_punta_por_http(cadena_http):
    tick, raw_kafka, normalizador, _ = cadena_http
    t = a(6, 58)
    while t <= a(8, 5):
        tick(t)
        t += timedelta(minutes=1)
    salida = PublicadorMemoria()
    procesar_lote(normalizador, [(m.clave, m.valor) for m in raw_kafka.mensajes], salida)
    vps = [envelope.EventEnvelope.FromString(m.valor) for m in salida.mensajes
           if m.topic == "telemetry.vehicle-position"]
    assert len(vps) == 5  # igual que el replay directo: 7 - 1 invalido - 1 repetido
    e = vps[0]
    assert e.ingestion.source_mode == envelope.REPLAY  # fuente simulada en el registro
    assert e.ingestion.replay_run_id == "r1"            # X-Replay-Run-Id
    assert e.ingestion.original_event_ts.ToDatetime(UTC) == datetime(2026, 3, 19, 12, 1, tzinfo=UTC)


def test_kafka_caido_el_tick_falla_y_el_siguiente_no_duplica(cadena_http):
    tick, raw_kafka, _, caida = cadena_http
    caida["activa"] = True
    with pytest.raises(ErrorEnvio):
        tick(a(7, 5))           # el receptor responde 503: el checkpoint no avanza
    assert not raw_kafka.mensajes
    caida["activa"] = False
    tick(a(7, 6))
    enviados = len(raw_kafka.mensajes)
    assert enviados == 1        # un bloque con los registros 07:01-07:06
    tick(a(7, 6))               # mismo instante: nada nuevo
    assert len(raw_kafka.mensajes) == enviados
