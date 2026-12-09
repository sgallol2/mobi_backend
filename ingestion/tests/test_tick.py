"""Prueba de punta a punta del flujo: preparar -> ticks -> mensajes GTFS-RT en el publicador."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from conftest import A1, A3

from ingestion.application.prepare import preparar
from ingestion.application.tick import ejecutar_tick
from ingestion.infrastructure.contracts import envelope, gtfs_rt
from ingestion.infrastructure.entrypoints.wiring import fuente
from ingestion.infrastructure.gtfs_reference import ReferenciaGtfsZip
from ingestion.infrastructure.gtfs_rt_encoder import CodificadorGtfsRt
from ingestion.infrastructure.publishers import PublicadorMemoria
from ingestion.infrastructure.storage import AlmacenLocal

ZONA = ZoneInfo("America/Bogota")
HOY = datetime(2026, 12, 9, tzinfo=ZONA)


def a(hh, mm, ss=0):
    """Instante de hoy en hora de Medellin, en UTC."""
    return HOY.replace(hour=hh, minute=mm, second=ss).astimezone(timezone.utc)


@pytest.fixture
def flujo(entorno):
    def hacer(rutas=None, **replay):
        cfg, _ = entorno(rutas=rutas, **replay)
        trabajo = AlmacenLocal(cfg.resolver(cfg.trabajo_uri))
        manifest = preparar(fuente(cfg), trabajo, cfg.source_id, cfg.zona, cfg.caja_valida)
        ref = ReferenciaGtfsZip(open(cfg.resolver(cfg.gtfs_uri), "rb").read(),
                                cfg.gtfs_regla_codigo_ruta)

        def tick(ahora, pub):
            return ejecutar_tick(cfg, trabajo, ref, CodificadorGtfsRt(cfg.topic), pub, ahora)

        return cfg, trabajo, manifest, tick
    return hacer


def decodificar(m):
    return envelope.EventEnvelope.FromString(m.valor)


def test_preparar_particiona_por_hora_local(flujo):
    _, trabajo, manifest, _ = flujo()
    assert manifest["validos"] == 5 and manifest["cuarentena"] == 1
    assert sorted(manifest["particiones"]) == [
        "replay/prueba/particiones/2026-03-19/07.jsonl.gz",
        "replay/prueba/particiones/2026-03-19/08.jsonl.gz"]


def test_ticks_publican_cada_registro_una_sola_vez_y_en_reloj_simulado(flujo):
    _, _, _, tick = flujo()
    pub = PublicadorMemoria()
    t = a(6, 58)
    while t <= a(8, 5):
        tick(t, pub)
        t += timedelta(minutes=1)
    refs = [decodificar(m).ingestion.source_record_ref for m in pub.mensajes]
    assert len(refs) == len(set(refs)) == 5

    primero = decodificar(pub.mensajes[0])
    vp = primero.vehicle_position
    assert primero.event_type == "telemetry.vehicle-position"
    assert primero.ingestion.source_mode == envelope.REPLAY
    # instante original 19-mar 07:01 -> publicado como hoy 07:01
    assert primero.ingestion.original_event_ts.ToDatetime(timezone.utc) == datetime(
        2026, 3, 19, 12, 1, tzinfo=timezone.utc)
    assert vp.timestamp == int(a(7, 1).timestamp())
    assert primero.event_ts.ToDatetime(timezone.utc) == a(7, 1)
    # vehiculo: clave de particion, placa y accesibilidad curada
    assert pub.mensajes[0].clave == b"prueba:6522" and vp.vehicle.id == "prueba:6522"
    assert vp.vehicle.license_plate == "EQR887"
    assert vp.vehicle.wheelchair_accessible == gtfs_rt.VehicleDescriptor.WHEELCHAIR_ACCESSIBLE
    # viaje: ruta y viaje modelo del GTFS + instancia (salida del despacho en reloj simulado)
    assert vp.trip.route_id == "90210" and vp.trip.trip_id == "90210_CIRCULAR"
    assert vp.trip.start_date == "20261209" and vp.trip.start_time == "07:00:00"
    assert primero.ingestion.gtfs_version == "test-1"
    assert primero.ingestion.source_trip_ref == A1
    assert primero.ingestion.passenger_counts.boarded == 1
    assert abs(vp.position.speed - 5.0) < 1e-6


def test_ruta_que_no_esta_en_el_gtfs_se_publica_sin_viaje(flujo):
    _, _, _, tick = flujo()
    pub = PublicadorMemoria()
    tick(a(8, 1, 30), pub)  # atraso > 10 min: salta y publica solo los ultimos 10 min
    (m,) = [decodificar(x) for x in pub.mensajes if decodificar(x).ingestion.source_trip_ref == A3]
    assert not m.vehicle_position.HasField("trip")
    assert "ROUTE_NOT_IN_GTFS" in m.ingestion.quality_flags
    assert "NO_DISPATCH" in m.ingestion.quality_flags


def test_dentro_de_un_tick_se_publica_en_orden_de_instante(flujo):
    # En la fuente el bus reporta 07:01, 07:03 y despues 07:02; el tick los ordena, asi que en
    # replay no hay OUT_OF_ORDER (esa marca aplica a fuentes en vivo; ver prueba de dominio).
    _, _, _, tick = flujo()
    pub = PublicadorMemoria()
    tick(a(7, 5), pub)
    instantes = [decodificar(m).vehicle_position.timestamp for m in pub.mensajes]
    assert instantes == sorted(instantes)
    assert all(not decodificar(m).ingestion.quality_flags for m in pub.mensajes)


def test_un_fallo_de_kafka_no_avanza_el_checkpoint_y_el_reintento_repite_ids(flujo):
    cfg, trabajo, _, tick = flujo()
    caido = PublicadorMemoria(fallar_en=1)
    with pytest.raises(ConnectionError):
        tick(a(7, 5), caido)
    assert trabajo.leer("replay/prueba/corridas/r1/checkpoint.json") is None

    pub = PublicadorMemoria()
    tick(a(7, 5), pub)
    ids = [decodificar(m).event_id for m in pub.mensajes]
    assert len(ids) == 3

    # Publicacion parcial (Kafka recibio el lote pero el checkpoint no se guardo): el
    # reintento desde el mismo estado produce exactamente los mismos event_id.
    ckpt = trabajo.raiz / "replay/prueba/corridas/r1/checkpoint.json"
    ckpt.unlink()
    pub2 = PublicadorMemoria()
    tick(a(7, 5), pub2)
    assert [decodificar(m).event_id for m in pub2.mensajes] == ids


def test_al_cambiar_el_dia_la_reproduccion_vuelve_a_empezar_con_ids_nuevos(flujo):
    _, _, _, tick = flujo()
    pub = PublicadorMemoria()
    tick(a(7, 5), pub)
    manana = a(7, 5) + timedelta(days=1)
    r = tick(manana, pub)
    assert r["nueva_vuelta"]
    ids = [decodificar(m).event_id for m in pub.mensajes]
    assert len(ids) == 6 and len(set(ids)) == 6


def test_filtro_de_rutas(flujo):
    _, _, _, tick = flujo(rutas=["041 D"])
    pub = PublicadorMemoria()
    t = a(6, 58)
    while t <= a(8, 5):
        tick(t, pub)
        t += timedelta(minutes=1)
    assert {decodificar(m).ingestion.source_route_code for m in pub.mensajes} == {"041 D"}
    assert len(pub.mensajes) == 1  # la otra fila de 041 D tiene coordenada invalida
