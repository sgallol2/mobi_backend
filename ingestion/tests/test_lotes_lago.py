"""Trabajos por lotes sobre el lago: carga del historico y compactacion de Trusted."""

import io
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq
import pytest

from ingestion.application.compact import compactar
from ingestion.infrastructure.entrypoints.cli import main
from ingestion.infrastructure.lake_formats import (DATASET_VEHICLE_POSITION as VP, CombinadorParquet,
                                                   ESQUEMA_VEHICLE_POSITION, SerializadorArchivos)
from ingestion.infrastructure.storage import AlmacenLocal

ZONA = ZoneInfo("America/Bogota")
AHORA = datetime(2026, 12, 18, 3, 0, tzinfo=timezone.utc)   # 17 de diciembre, 22:00 en Medellin
AYER = f"{VP}/event_date=2026-12-16/source_mode=REPLAY"


def tabla(datos: bytes):
    return pq.read_table(io.BytesIO(datos))


# --- Historico ----------------------------------------------------------------------------------

@pytest.fixture
def config_historico(entorno, tmp_path):
    entorno()   # escribe los CSV y el GTFS de prueba
    (tmp_path / "fuentes.json").write_text(json.dumps({"fuentes": [{
        "source_id": "prueba", "formato": "secretaria_json", "gtfs_regla_codigo_ruta": "^([0-9]+)",
        "placas_accesibles": ["EQR887"]}]}), encoding="utf-8")
    ruta = tmp_path / "historico.json"
    ruta.write_text(json.dumps({
        "source_id": "prueba", "gtfs_uri": "gtfs.zip", "fuentes_uri": "fuentes.json", "lago_uri": "lago",
        "fuente": {"tipo": "secretaria_csv", "pasajeros": "raw/pas.csv",
                   "recorridos": "raw/rec.csv"}}), encoding="utf-8")
    return ruta


def test_historico_escribe_un_archivo_por_dia_real_y_repetirlo_no_duplica(
        config_historico, tmp_path, capsys):
    main(["historico", "--config", str(config_historico)])
    r = json.loads(capsys.readouterr().out)
    assert r["leidos"] == r["escritos"] + r["repetidos"] + r["invalidos"]
    assert (r["repetidos"], r["invalidos"]) == (1, 1)
    assert r["invalidos_por_motivo"] == {"INVALID_COORD": 1}

    lago = AlmacenLocal(tmp_path / "lago")
    ruta = f"{VP}/event_date=2026-03-19/source_mode=HISTORICAL/historico-prueba.parquet"
    assert lago.listar("") == [ruta]
    t = tabla(lago.leer(ruta))
    assert t.schema == ESQUEMA_VEHICLE_POSITION    # las mismas columnas que lake-sink
    assert t.num_rows == r["escritos"]
    fila = t.to_pylist()[0]
    assert fila["event_ts"] == fila["original_event_ts"]
    assert fila["event_ts"].astimezone(ZONA).date().isoformat() == "2026-03-19"
    assert fila["route_id"] == "90210"
    assert [fila[c] for c in ("ingest_ts", "replay_run_id", "kafka_partition", "kafka_offset")] == [None] * 4

    antes = lago.leer(ruta)
    main(["historico", "--config", str(config_historico)])
    assert lago.listar("") == [ruta] and lago.leer(ruta) == antes


def test_historico_en_otro_lago_y_fuente_desconocida(config_historico, tmp_path):
    main(["historico", "--config", str(config_historico), "--lago", str(tmp_path / "otro")])
    assert AlmacenLocal(tmp_path / "otro").listar("") and not (tmp_path / "lago").exists()
    cfg = json.loads(config_historico.read_text(encoding="utf-8")) | {"source_id": "nadie"}
    config_historico.write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(ValueError, match="nadie"):
        main(["historico", "--config", str(config_historico)])


# --- Compactacion -------------------------------------------------------------------------------

def parte(*filas: tuple[str, int]) -> bytes:
    """Archivo como los de lake-sink: (event_id, offset) por fila."""
    base = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
    return SerializadorArchivos().serializar(VP, [
        {"event_id": e, "vehicle_key": "s:1", "event_ts": base + timedelta(seconds=o),
         "kafka_partition": 0, "kafka_offset": o} for e, o in filas])[0]


@pytest.fixture
def lago(tmp_path):
    lago = AlmacenLocal(tmp_path)
    lago.escribir(f"{AYER}/part-1.parquet", parte(("b", 2), ("a", 1)))
    lago.escribir(f"{AYER}/part-2.parquet", parte(("b", 9), ("c", 3)))   # "b" se releyo
    return lago


def correr(lago, **kw):
    return compactar(lago, CombinadorParquet(), VP, ZONA, reloj=lambda: AHORA, **kw)


def test_une_un_dia_cerrado_sin_perder_ni_repetir_eventos(lago):
    (r,) = correr(lago)
    assert (r["archivos"], r["filas_leidas"], r["filas"]) == (2, 4, 3)
    assert lago.listar("") == [f"{AYER}/compact.parquet"]
    t = tabla(lago.leer(f"{AYER}/compact.parquet"))
    assert t.schema == ESQUEMA_VEHICLE_POSITION
    assert [(f["event_id"], f["kafka_offset"]) for f in t.to_pylist()] == [("a", 1), ("b", 2), ("c", 3)]
    assert correr(lago) == []                      # repetirla no hace nada

    lago.escribir(f"{AYER}/part-3.parquet", parte(("c", 3), ("d", 4)))   # llego atrasado
    assert correr(lago)[0]["filas"] == 4
    assert lago.listar("") == [f"{AYER}/compact.parquet"]


def test_no_toca_el_dia_de_hoy_ni_el_historico(lago):
    intactos = []
    for carpeta in (f"{VP}/event_date=2026-12-17/source_mode=REPLAY",      # hoy en Medellin, ayer en UTC
                    f"{VP}/event_date=2026-03-19/source_mode=HISTORICAL"):
        for n in "12":
            lago.escribir(f"{carpeta}/{n}.parquet", parte((n, 1)))
            intactos.append(f"{carpeta}/{n}.parquet")
    assert [r["particion"] for r in correr(lago)] == [AYER]
    assert set(intactos) < set(lago.listar(""))


def test_simular_no_escribe_ni_borra(lago):
    antes = lago.listar("")
    assert correr(lago, simular=True)[0]["filas"] == 3
    assert lago.listar("") == antes


def test_si_la_escritura_queda_mal_conserva_los_originales(lago, monkeypatch):
    antes = lago.listar("")
    monkeypatch.setattr(lago, "escribir", lambda *_: None)
    with pytest.raises(RuntimeError, match="se conservan los originales"):
        correr(lago)
    assert lago.listar("") == antes


def test_si_cae_antes_de_borrar_la_siguiente_corrida_termina(lago, monkeypatch):
    def caer(_):
        raise OSError("sin permiso")
    with monkeypatch.context() as m:
        m.setattr(lago, "borrar", caer)
        with pytest.raises(OSError):
            correr(lago)
    assert len(lago.listar("")) == 3
    assert correr(lago)[0]["filas"] == 3
    assert lago.listar("") == [f"{AYER}/compact.parquet"]
