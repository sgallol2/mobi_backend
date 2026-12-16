"""Receptor HTTP: contrato, autenticacion, limites, idempotencia y Kafka caido."""

import json

import pytest
from fastapi.testclient import TestClient

from ingestion.application.receive import Receptor
from ingestion.infrastructure.contracts import raw
from ingestion.infrastructure.credentials import CredencialesJson, hash_clave
from ingestion.infrastructure.decoders import content_types_por_formato
from ingestion.infrastructure.http_receiver import crear_app
from ingestion.infrastructure.memory_stores import (IdempotenciaMemoria, LimitadorCubeta,
                                                    MetricasMemoria)
from ingestion.infrastructure.publishers import PublicadorMemoria
from ingestion.infrastructure.raw_codec import CodificadorRaw
from ingestion.infrastructure.sources_registry import RegistroFuentesJson

CLAVE = "mobi_clave_de_prueba"
CLAVE_SIM = "mobi_clave_simulada"
CLAVE_INACTIVA = "mobi_clave_fuente_inactiva"
CLAVE_PULL = "mobi_clave_fuente_pull"
RUTA = "/telemetry/v1/positions"

FUENTES = {"fuentes": [
    {"source_id": "agencia_a", "formato": "mobi_json_v1", "receptor": "HTTP_PUSH",
     "limite_por_minuto": 3},
    {"source_id": "simulada", "formato": "secretaria_json", "receptor": "HTTP_PUSH",
     "simulada": True},
    {"source_id": "inactiva", "formato": "mobi_json_v1", "receptor": "HTTP_PUSH", "activa": False},
    {"source_id": "de_pull", "formato": "gtfs_rt", "receptor": "PULL"},
]}
CREDENCIALES = {"claves": [
    {"source_id": "agencia_a", "sha256": hash_clave(CLAVE)},
    {"source_id": "simulada", "sha256": hash_clave(CLAVE_SIM)},
    {"source_id": "inactiva", "sha256": hash_clave(CLAVE_INACTIVA)},
    {"source_id": "de_pull", "sha256": hash_clave(CLAVE_PULL)},
    {"source_id": "agencia_a", "sha256": hash_clave("mobi_revocada"), "activa": False},
]}
CUERPO = json.dumps({"positions": [{"vehicle_id": "1", "timestamp": "2026-12-16T07:05:00-05:00",
                                    "lat": 6.28, "lon": -75.55}]}).encode()


def armar(pub=None, max_bytes=1000):
    pub = pub if pub is not None else PublicadorMemoria()
    metricas = MetricasMemoria()
    receptor = Receptor(
        CredencialesJson(json.dumps(CREDENCIALES)), RegistroFuentesJson(json.dumps(FUENTES)),
        content_types_por_formato(), CodificadorRaw(), pub, LimitadorCubeta(),
        IdempotenciaMemoria(), metricas, receiver_id="http:test", max_bytes=max_bytes)
    return TestClient(crear_app(receptor, metricas)), pub


def post(cliente, cuerpo=CUERPO, clave=CLAVE, tipo="application/json", **cabeceras):
    h = {"Content-Type": tipo, **cabeceras}
    if clave:
        h["Authorization"] = f"Bearer {clave}"
    return cliente.post(RUTA, content=cuerpo, headers=h)


def test_guarda_tal_cual_en_raw_y_responde_202():
    cliente, pub = armar()
    r = post(cliente, tipo="application/json; charset=utf-8", **{"User-Agent": "agencia/1.0"})
    assert r.status_code == 202
    (m,) = pub.mensajes
    assert m.topic == "telemetry.raw" and m.clave == b"agencia_a"
    rt = raw.RawTelemetry.FromString(m.valor)
    assert rt.raw_id == r.json()["raw_id"]
    assert rt.source_id == "agencia_a"  # de la credencial
    assert rt.receiver_type == raw.RECEIVER_TYPE_HTTP_PUSH and rt.receiver_id == "http:test"
    assert rt.payload == CUERPO and rt.content_type == "application/json; charset=utf-8"
    assert rt.attributes["user_agent"] == "agencia/1.0"


@pytest.mark.parametrize("cabeceras", [{}, {"Authorization": "Bearer otra"},
                                       {"Authorization": "Bearer mobi_revocada"},
                                       {"Authorization": "Basic abc"}])
def test_sin_credencial_valida_401(cabeceras):
    cliente, pub = armar()
    r = cliente.post(RUTA, content=CUERPO, headers={"Content-Type": "application/json", **cabeceras})
    assert r.status_code == 401 and r.headers["WWW-Authenticate"] == "Bearer"
    assert not pub.mensajes


def test_x_api_key_tambien_autentica():
    cliente, _ = armar()
    r = cliente.post(RUTA, content=CUERPO, headers={"Content-Type": "application/json",
                                                     "X-API-Key": CLAVE})
    assert r.status_code == 202


@pytest.mark.parametrize("clave,esperado", [(CLAVE_INACTIVA, "source_inactive"),
                                             (CLAVE_PULL, "receiver_not_allowed")])
def test_fuente_inactiva_o_no_http_403(clave, esperado):
    cliente, _ = armar()
    r = post(cliente, clave=clave)
    assert r.status_code == 403 and r.json()["error"] == esperado


def test_tipo_tamano_y_cuerpo():
    cliente, pub = armar(max_bytes=200)
    assert post(cliente, tipo="text/csv").status_code == 415
    assert post(cliente, tipo="application/x-protobuf").status_code == 415  # su formato es JSON
    assert post(cliente, cuerpo=b"x" * 201).status_code == 413
    assert post(cliente, cuerpo=b"").status_code == 400
    assert not pub.mensajes


def test_limite_por_minuto_429_con_retry_after():
    cliente, _ = armar()
    estados = [post(cliente).status_code for _ in range(4)]
    assert estados == [202, 202, 202, 429]
    r = post(cliente)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1


def test_kafka_caido_503_y_el_reintento_no_duplica():
    pub = PublicadorMemoria(fallar_en=1)
    cliente, _ = armar(pub)
    r = post(cliente, **{"Idempotency-Key": "envio-1"})
    assert r.status_code == 503 and r.headers["Retry-After"] == "5"
    assert not pub.mensajes

    r1 = post(cliente, **{"Idempotency-Key": "envio-1"})   # reintento: Kafka volvio
    r2 = post(cliente, **{"Idempotency-Key": "envio-1"})   # reintento de algo ya guardado
    assert r1.status_code == r2.status_code == 202
    assert r2.json()["duplicate"] is True
    assert r1.json()["raw_id"] == r2.json()["raw_id"]
    assert len(pub.mensajes) == 1
    assert raw.RawTelemetry.FromString(pub.mensajes[0].valor).request_id == "envio-1"


def test_la_misma_idempotency_key_de_otra_fuente_no_choca():
    cliente, pub = armar()
    post(cliente, **{"Idempotency-Key": "k"})
    cuerpo_sim = json.dumps({"source_record_ref": "r", "source_vehicle_id": "1",
                             "event_ts": "2026-12-16T12:00:00+00:00"}).encode()
    r = post(cliente, cuerpo=cuerpo_sim, clave=CLAVE_SIM, **{"Idempotency-Key": "k"})
    assert r.status_code == 202 and "duplicate" not in r.json()
    assert len(pub.mensajes) == 2


def test_replay_run_id_solo_para_fuentes_simuladas():
    cliente, pub = armar()
    post(cliente, **{"X-Replay-Run-Id": "falso"})
    cuerpo_sim = json.dumps({"source_record_ref": "r", "source_vehicle_id": "1",
                             "event_ts": "2026-12-16T12:00:00+00:00"}).encode()
    post(cliente, cuerpo=cuerpo_sim, clave=CLAVE_SIM, **{"X-Replay-Run-Id": "r1"})
    a, b = (raw.RawTelemetry.FromString(m.valor) for m in pub.mensajes)
    assert "replay_run_id" not in a.attributes
    assert b.attributes["replay_run_id"] == "r1"


def test_metricas_salud_y_documentacion():
    cliente, _ = armar()
    post(cliente)
    post(cliente, tipo="text/csv")
    m = cliente.get("/metrics").json()["agencia_a"]
    assert m["accepted"] == 1 and m["rejected"] == 1 and m["responses"]["415"] == 1
    assert m["last_accepted_at"]
    assert cliente.get("/health").json()["status"] == "ok"
    rutas = cliente.get("/openapi.json").json()["paths"]
    assert "application/x-protobuf" in rutas[RUTA]["post"]["requestBody"]["content"]
