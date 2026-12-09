from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from conftest import A1, A3

from ingestion.domain.quality import CajaValida, depurar, marcar_fuera_de_orden
from ingestion.domain.telemetry import QualityFlag
from ingestion.infrastructure.secretaria_csv import FuenteSecretariaCsv

ZONA = ZoneInfo("America/Bogota")


def leer(pas, rec):
    return list(FuenteSecretariaCsv(pas, rec, "prueba", ZONA).leer())


def test_parsea_formatos_de_la_secretaria(csv_pasajeros, csv_recorridos):
    regs = leer(csv_pasajeros, csv_recorridos)
    r = regs[0]
    assert r.source_record_ref == f"{A1}#1"
    assert r.plate == "EQR887"
    assert r.source_vehicle_id == "6522"            # idvehiculo de RECORRIDOS
    assert r.vehicle_key == "prueba:6522"
    assert r.lat == 6.285937 and r.lon == -75.550006  # coma decimal
    assert r.source_route_code == "041 I"           # sin espacios sobrantes
    # 07:01 en Medellin (UTC-5) = 12:01 UTC
    assert r.event_ts == datetime(2026, 3, 19, 12, 1, tzinfo=timezone.utc)
    # hora de despacho de RECORRIDOS (formato m/d/Y h:mm AM)
    assert r.trip_start_ts == datetime(2026, 3, 19, 12, 0, tzinfo=timezone.utc)
    assert r.speed_mps == 5.0                       # 18 km/h
    assert (r.boarded, r.alighted) == (1, 0)
    assert r.quality_flags == ()


def test_sin_despacho_usa_la_hora_del_nombre_de_archivo(csv_pasajeros, csv_recorridos):
    r = [x for x in leer(csv_pasajeros, csv_recorridos) if x.source_trip_ref == A3][0]
    assert QualityFlag.NO_DISPATCH in r.quality_flags
    assert QualityFlag.UNKNOWN_VEHICLE in r.quality_flags
    assert r.source_vehicle_id == "placa-ZZZ999"
    assert r.trip_start_ts == datetime(2026, 3, 19, 13, 0, tzinfo=timezone.utc)


def test_depurar_manda_coordenadas_invalidas_a_cuarentena_y_quita_duplicados(
        csv_pasajeros, csv_recorridos):
    res = depurar(leer(csv_pasajeros, csv_recorridos), CajaValida())
    assert res.duplicados == 1
    assert len(res.cuarentena) == 1
    assert QualityFlag.INVALID_COORD in res.cuarentena[0].quality_flags
    assert len(res.validos) == 5


def test_fuera_de_orden_se_marca_pero_no_mueve_el_ultimo_instante(csv_pasajeros, csv_recorridos):
    validos = depurar(leer(csv_pasajeros, csv_recorridos), CajaValida()).validos
    del_bus = [r for r in validos if r.source_trip_ref == A1]  # orden de la fuente: 07:01, 07:03, 07:02
    ultimo = {}
    marcados = marcar_fuera_de_orden(del_bus, ultimo)
    assert [QualityFlag.OUT_OF_ORDER in r.quality_flags for r in marcados] == [False, False, True]
    assert ultimo["prueba:6522"] == datetime(2026, 3, 19, 12, 3, tzinfo=timezone.utc)
