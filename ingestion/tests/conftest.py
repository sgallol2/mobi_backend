import io
import json
import zipfile
from pathlib import Path

import pytest

from ingestion.application.config import cargar_config
from ingestion.application.normalize import Normalizador
from ingestion.infrastructure.decoders import decodificadores
from ingestion.infrastructure.entrypoints.wiring import PublicadorNormalizando
from ingestion.infrastructure.gtfs_reference import ReferenciaGtfsZip
from ingestion.infrastructure.gtfs_rt_encoder import CodificadorGtfsRt
from ingestion.infrastructure.publishers import PublicadorMemoria
from ingestion.infrastructure.raw_codec import CodificadorRaw
from ingestion.infrastructure.sources_registry import RegistroFuentesJson

ENC_PAS = "EMPRESA;CODIGORUTA;RUTAOT;DESCRIPCION;FECHA;HORAREGISTRO;LONGITUD;LATITUD;VELOCIDAD;PASSUBEN;PASBAJAN;NOMBREARCHIVO;CONSECUTIVO"
ENC_REC = "NOMBREARCHIVO;IDVEHICULO;PLACAVEHICULO;CODIGO_RUTA;FECHAINICIODESPACHO;FECHAFINDESPACHO"
NIT = "8909119066"


def nombre_archivo(placa: str, ddmmaaaa: str, hhmmss: str) -> str:
    return f"{NIT}{placa}{ddmmaaaa}{hhmmss}"


A1 = nombre_archivo("EQR887", "19032026", "070012")   # despacho con RECORRIDOS (bus accesible)
A2 = nombre_archivo("TSE678", "19032026", "071530")   # despacho con RECORRIDOS
A3 = nombre_archivo("ZZZ999", "19032026", "080000")   # despacho SIN RECORRIDOS (ruta 022)


def fila_pas(rutaot, fecha, hora, lon, lat, vel, suben, bajan, archivo, consecutivo):
    return (f"TRANSPORTES ARANJUEZ SANTA CRUZ;121265;{rutaot};ARANJUEZ;{fecha};{hora};"
            f"{lon};{lat};{vel};{suben};{bajan};{archivo};{consecutivo}")


@pytest.fixture
def csv_pasajeros() -> bytes:
    filas = [
        fila_pas("041 I ", "19/03/2026", "07:01:00", "-75,550006", "6,285937", "18", "1", "0", A1, 1),
        fila_pas("041 I ", "19/03/2026", "07:03:00", "-75,550506", "6,280550", "20", "0", "2", A1, 2),
        # duplicado exacto del anterior (otro consecutivo, misma posicion e instante)
        fila_pas("041 I ", "19/03/2026", "07:03:00", "-75,550506", "6,280550", "20", "0", "2", A1, 3),
        # instante anterior al ultimo del mismo bus: fuera de orden
        fila_pas("041 I ", "19/03/2026", "07:02:00", "-75,550200", "6,283000", "15", "1", "0", A1, 4),
        fila_pas("041 D", "19/03/2026", "07:16:10", "-75,552681", "6,286985", "9", "4", "0", A2, 1),
        fila_pas("041 D", "19/03/2026", "07:20:00", "0", "0", "0", "1", "0", A2, 2),  # coordenada invalida
        fila_pas("022", "19/03/2026", "08:01:00", "-75,560000", "6,270000", "30", "2", "0", A3, 1),
    ]
    return ("\n".join([ENC_PAS, *filas]) + "\n").encode("latin-1")


@pytest.fixture
def csv_recorridos() -> bytes:
    filas = [
        f"{A1};6522;EQR887;041 I ;3/19/2026 7:00 AM;3/19/2026 8:30 AM",
        f"{A2};6600;TSE678;041 D;3/19/2026 7:15 AM;3/19/2026 8:45 AM",
    ]
    return ("\n".join([ENC_REC, *filas]) + "\n").encode("latin-1")


@pytest.fixture
def gtfs_zip() -> bytes:
    tablas = {
        "feed_info.txt": "feed_publisher_name,feed_publisher_url,feed_lang,feed_version\nX,https://x.org,es,test-1\n",
        "routes.txt": "route_id,route_short_name,route_type\n90210,041,3\n",
        "trips.txt": "route_id,service_id,trip_id,direction_id\n90210,DIARIO,90210_CIRCULAR,0\n",
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for nombre, texto in tablas.items():
            z.writestr(nombre, texto)
    return buf.getvalue()


@pytest.fixture
def entorno(tmp_path: Path, csv_pasajeros, csv_recorridos, gtfs_zip):
    """Carpeta con fuentes, GTFS y configuracion; devuelve (config, ruta_config)."""
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "pas.csv").write_bytes(csv_pasajeros)
    (tmp_path / "raw" / "rec.csv").write_bytes(csv_recorridos)
    (tmp_path / "gtfs.zip").write_bytes(gtfs_zip)

    def hacer(rutas=None, **replay):
        cfg = {
            "source_id": "prueba",
            "zona_horaria": "America/Bogota",
            "fuente": {"tipo": "secretaria_csv", "pasajeros": "raw/pas.csv",
                       "recorridos": "raw/rec.csv", "rutas": rutas},
            "trabajo_uri": "trabajo",
            "replay": {"run_id": "r1", "inicio": "2026-03-19T07:00:00",
                       "fin": "2026-03-19T09:00:00", "modo": "alineado", "max_atraso_min": 10,
                       **replay},
        }
        ruta = tmp_path / "config.json"
        ruta.write_text(json.dumps(cfg), encoding="utf-8")
        return cargar_config(ruta.read_text(encoding="utf-8"), base_dir=str(tmp_path)), ruta

    return hacer


FUENTES = {"fuentes": [{"source_id": "prueba", "formato": "secretaria_json",
                        "gtfs_regla_codigo_ruta": "^([0-9]+)", "placas_accesibles": ["EQR887"]}]}


@pytest.fixture
def normalizador(gtfs_zip):
    """Normalizador con el registro de fuentes de prueba (fuente "prueba")."""
    def hacer():
        ref = ReferenciaGtfsZip(gtfs_zip, "^([0-9]+)")
        return Normalizador(RegistroFuentesJson(json.dumps(FUENTES)), decodificadores(),
                            lambda f: ref, CodificadorGtfsRt("telemetry.vehicle-position"),
                            CodificadorRaw())
    return hacer


@pytest.fixture
def cadena(normalizador):
    """Replay -> normalizador sin Kafka. Devuelve (publicador para el tick, salida en memoria)."""
    def hacer(destino=None):
        salida = destino or PublicadorMemoria()
        return PublicadorNormalizando(normalizador(), salida), salida
    return hacer
