"""AlmacenS3 con un cliente falso: el flujo preparar -> tick tal como corre en Lambda."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from ingestion.application.prepare import preparar
from ingestion.application.tick import ejecutar_tick
from ingestion.infrastructure.contracts import envelope
from ingestion.infrastructure.entrypoints.wiring import fuente
from ingestion.infrastructure.gtfs_reference import ReferenciaGtfsZip
from ingestion.infrastructure.gtfs_rt_encoder import CodificadorGtfsRt
from ingestion.infrastructure.publishers import PublicadorMemoria
from ingestion.infrastructure.storage import AlmacenS3


class _NoSuchKey(Exception):
    pass


class S3Falso:
    """Lo minimo de boto3.client('s3') que usa AlmacenS3, con paginas de 2 objetos."""

    class exceptions:
        NoSuchKey = _NoSuchKey

    def __init__(self):
        self.objetos: dict[tuple[str, str], bytes] = {}

    def get_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objetos:
            raise _NoSuchKey(Key)
        datos = self.objetos[(Bucket, Key)]
        return {"Body": type("B", (), {"read": lambda self: datos})()}

    def put_object(self, Bucket, Key, Body):
        self.objetos[(Bucket, Key)] = Body

    def get_paginator(self, _nombre):
        s3 = self

        class Paginador:
            def paginate(self, Bucket, Prefix):
                claves = sorted(k for b, k in s3.objetos if b == Bucket and k.startswith(Prefix))
                for i in range(0, len(claves), 2):
                    yield {"Contents": [{"Key": k} for k in claves[i:i + 2]]}

        return Paginador()


def test_almacen_s3_con_prefijo():
    s3 = S3Falso()
    a = AlmacenS3("bucket", "trabajo/", cliente=s3)
    assert a.leer("no/existe.json") is None
    for n in range(3):
        a.escribir(f"replay/x/{n}.json", b"{}")
    assert ("bucket", "trabajo/replay/x/0.json") in s3.objetos
    assert a.listar("replay/x") == ["replay/x/0.json", "replay/x/1.json", "replay/x/2.json"]


def test_preparar_y_tick_sobre_s3(entorno):
    cfg, _ = entorno()
    trabajo = AlmacenS3("bucket", "trabajo", cliente=S3Falso())
    manifest = preparar(fuente(cfg), trabajo, cfg.source_id, cfg.zona, cfg.caja_valida)
    assert manifest["validos"] == 5
    assert trabajo.leer("replay/prueba/manifest.json") is not None

    ref = ReferenciaGtfsZip(open(cfg.resolver(cfg.gtfs_uri), "rb").read(), cfg.gtfs_regla_codigo_ruta)
    pub = PublicadorMemoria()
    ahora = datetime(2026, 12, 9, 7, 5, tzinfo=ZoneInfo("America/Bogota")).astimezone(timezone.utc)
    r = ejecutar_tick(cfg, trabajo, ref, CodificadorGtfsRt(cfg.topic), pub, ahora)
    assert r["publicados"] == 3
    assert trabajo.leer("replay/prueba/corridas/r1/checkpoint.json") is not None
    assert envelope.EventEnvelope.FromString(pub.mensajes[0].valor).vehicle_position.trip.route_id == "90210"
