"""
Punta a punta sin Kafka: preparar -> ticks del receptor de replay (telemetry.raw) -> normalizador
-> mensajes GTFS-RT de telemetry.vehicle-position.
"""

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from conftest import A1, A3

from ingestion.application.prepare import preparar
from ingestion.application.tick import SalidaRaw, ejecutar_tick
from ingestion.infrastructure.contracts import envelope, gtfs_rt, raw
from ingestion.infrastructure.entrypoints.wiring import fuente
from ingestion.infrastructure.publishers import PublicadorMemoria
from ingestion.infrastructure.raw_codec import CodificadorRaw
from ingestion.infrastructure.storage import AlmacenLocal

ZONA = ZoneInfo("America/Bogota")
HOY = datetime(2026, 12, 9, tzinfo=ZONA)
VP = "telemetry.vehicle-position"


def a(hh, mm, ss=0):
    """Instante de hoy en hora de Medellin, en UTC."""
    return HOY.replace(hour=hh, minute=mm, second=ss).astimezone(timezone.utc)


@pytest.fixture
def flujo(entorno):
    def hacer(rutas=None, **replay):
        cfg, _ = entorno(rutas=rutas, **replay)
        trabajo = AlmacenLocal(cfg.resolver(cfg.trabajo_uri))
        manifest = preparar(fuente(cfg), trabajo, cfg.source_id, cfg.zona)

        def tick(ahora, pub):
            return ejecutar_tick(cfg, trabajo, SalidaRaw(CodificadorRaw(), pub), ahora)

        return cfg, trabajo, manifest, tick
    return hacer


def decodificar(m):
    return envelope.EventEnvelope.FromString(m.valor)


def posiciones(salida):
    return [decodificar(m) for m in salida.mensajes if m.topic == VP]


def correr(tick, pub, desde, hasta):
    t = desde
    while t <= hasta:
        tick(t, pub)
        t += timedelta(minutes=1)


def test_preparar_particiona_por_hora_local_sin_validar(flujo):
    # La validacion la hace el normalizador: preparar conserva la coordenada invalida y el repetido.
    _, _, manifest, _ = flujo()
    assert manifest["validos"] == 7 and manifest["cuarentena"] == 0
    assert sorted(manifest["particiones"]) == [
        "replay/prueba/particiones/2026-03-19/07.jsonl.gz",
        "replay/prueba/particiones/2026-03-19/08.jsonl.gz"]


def test_el_replay_publica_raw_como_una_agencia(flujo):
    _, _, _, tick = flujo()
    pub = PublicadorMemoria()
    r = tick(a(7, 5), pub)
    assert r["publicados"] == 4
    m = pub.mensajes[0]
    assert m.topic == "telemetry.raw" and m.clave == b"prueba"
    rt = raw.RawTelemetry.FromString(m.valor)
    assert rt.receiver_type == raw.RECEIVER_TYPE_REPLAY
    assert rt.content_type == "application/json"
    assert rt.attributes["replay_run_id"] == "r1"
    assert rt.received_at.ToDatetime(timezone.utc) == a(7, 5)
    cuerpo = json.loads(rt.payload)
    # instantes corridos al reloj simulado; el historico va en original_event_ts
    assert datetime.fromisoformat(cuerpo["event_ts"]) == a(7, 1)
    assert datetime.fromisoformat(cuerpo["trip_start_ts"]) == a(7, 0)
    assert datetime.fromisoformat(cuerpo["original_event_ts"]) == datetime(
        2026, 3, 19, 12, 1, tzinfo=timezone.utc)


def test_cada_registro_sale_una_sola_vez_y_en_reloj_simulado(flujo, cadena):
    _, _, _, tick = flujo()
    pub, salida = cadena()
    correr(tick, pub, a(6, 58), a(8, 5))
    vps = posiciones(salida)
    refs = [e.ingestion.source_record_ref for e in vps]
    assert len(refs) == len(set(refs)) == 5  # 7 en la fuente - 1 invalido - 1 repetido

    primero = vps[0]
    vp = primero.vehicle_position
    assert primero.event_type == VP
    assert primero.ingestion.source_mode == envelope.REPLAY
    assert primero.ingestion.replay_run_id == "r1"
    # instante original 19-mar 07:01 -> publicado como hoy 07:01
    assert primero.ingestion.original_event_ts.ToDatetime(timezone.utc) == datetime(
        2026, 3, 19, 12, 1, tzinfo=timezone.utc)
    assert vp.timestamp == int(a(7, 1).timestamp())
    assert primero.event_ts.ToDatetime(timezone.utc) == a(7, 1)
    # vehiculo: clave de particion, placa y accesibilidad curada (registro de fuentes)
    m = next(x for x in salida.mensajes if x.topic == VP)
    assert m.clave == b"prueba:6522" and vp.vehicle.id == "prueba:6522"
    assert vp.vehicle.license_plate == "EQR887"
    assert vp.vehicle.wheelchair_accessible == gtfs_rt.VehicleDescriptor.WHEELCHAIR_ACCESSIBLE
    # viaje: ruta y viaje modelo del GTFS + instancia (salida del despacho en reloj simulado)
    assert vp.trip.route_id == "90210" and vp.trip.trip_id == "90210_CIRCULAR"
    assert vp.trip.start_date == "20261209" and vp.trip.start_time == "07:00:00"
    assert primero.ingestion.gtfs_version == "test-1"
    assert primero.ingestion.source_trip_ref == A1
    assert primero.ingestion.passenger_counts.boarded == 1
    assert abs(vp.position.speed - 5.0) < 1e-6


def test_la_coordenada_invalida_va_a_rejected_con_su_motivo(flujo, cadena):
    _, _, _, tick = flujo()
    pub, salida = cadena()
    correr(tick, pub, a(6, 58), a(8, 5))
    (rechazo,) = [raw.RawTelemetry.FromString(m.valor) for m in salida.mensajes
                  if m.topic == "telemetry.raw.rejected"]
    assert rechazo.reject_reason.startswith("INVALID_COORD")
    assert rechazo.source_id == "prueba"
    assert json.loads(rechazo.payload)["lat"] == 0.0  # el original, para reprocesar


def test_ruta_que_no_esta_en_el_gtfs_se_publica_sin_viaje(flujo, cadena):
    _, _, _, tick = flujo()
    pub, salida = cadena()
    tick(a(8, 1, 30), pub)  # atraso > 10 min: salta y publica solo los ultimos 10 min
    (m,) = [e for e in posiciones(salida) if e.ingestion.source_trip_ref == A3]
    assert not m.vehicle_position.HasField("trip")
    assert "ROUTE_NOT_IN_GTFS" in m.ingestion.quality_flags
    assert "NO_DISPATCH" in m.ingestion.quality_flags


def test_dentro_de_un_tick_se_publica_en_orden_de_instante(flujo, cadena):
    # En la fuente el bus reporta 07:01, 07:03 y despues 07:02; el replay los ordena, asi que no
    # hay OUT_OF_ORDER (esa marca aplica a fuentes en vivo; ver test_normalize).
    _, _, _, tick = flujo()
    pub, salida = cadena()
    tick(a(7, 5), pub)
    instantes = [e.vehicle_position.timestamp for e in posiciones(salida)]
    assert instantes == sorted(instantes)
    assert all(not e.ingestion.quality_flags for e in posiciones(salida))


def test_un_fallo_de_kafka_no_avanza_el_checkpoint_y_el_reintento_repite_ids(flujo, cadena):
    _, trabajo, _, tick = flujo()
    caido, _ = cadena(PublicadorMemoria(fallar_en=1))
    with pytest.raises(ConnectionError):
        tick(a(7, 5), caido)
    assert trabajo.leer("replay/prueba/corridas/r1/checkpoint.json") is None

    pub, salida = cadena()
    tick(a(7, 5), pub)
    ids = [e.event_id for e in posiciones(salida)]
    assert len(ids) == 3

    # Publicacion parcial (Kafka recibio el lote pero el checkpoint no se guardo): el
    # reintento desde el mismo estado produce exactamente los mismos event_id.
    (trabajo.raiz / "replay/prueba/corridas/r1/checkpoint.json").unlink()
    pub2, salida2 = cadena()
    tick(a(7, 5), pub2)
    assert [e.event_id for e in posiciones(salida2)] == ids


def test_al_cambiar_el_dia_la_reproduccion_vuelve_a_empezar_con_ids_nuevos(flujo, cadena):
    _, _, _, tick = flujo()
    pub, salida = cadena()
    tick(a(7, 5), pub)
    r = tick(a(7, 5) + timedelta(days=1), pub)
    assert r["nueva_vuelta"]
    ids = [e.event_id for e in posiciones(salida)]
    assert len(ids) == 6 and len(set(ids)) == 6


def test_filtro_de_rutas(flujo, cadena):
    _, _, _, tick = flujo(rutas=["041 D"])
    pub, salida = cadena()
    correr(tick, pub, a(6, 58), a(8, 5))
    assert {e.ingestion.source_route_code for e in posiciones(salida)} == {"041 D"}
    assert len(posiciones(salida)) == 1  # la otra fila de 041 D tiene coordenada invalida
