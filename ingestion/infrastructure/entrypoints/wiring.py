"""Raiz de composicion: arma los casos de uso con sus adaptadores a partir de la configuracion."""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from ...application.config import (Config, ConfigHistorico, ConfigLakeSink, ConfigNormalizador,
                                   ConfigReceptor, cargar_config, cargar_config_historico,
                                   cargar_config_lake_sink,
                                   cargar_config_normalizador, cargar_config_receptor,
                                   resolver_uri)
from ...application.lake_sink import LakeSink
from ...application.normalize import Normalizador, ResultadoLote
from ...application.ports import FuenteRegistrada, Mensaje, Recepcion
from ...application.prepare import preparar
from ...application.receive import Receptor
from ...application.tick import SalidaRaw, ejecutar_tick
from ..credentials import CredencialesJson
from ..decoders import content_types_por_formato, decodificadores
from ..gtfs_reference import ReferenciaGtfsZip
from ..gtfs_rt_encoder import CodificadorGtfsRt
from ..http_client import SalidaHttp
from ..memory_stores import IdempotenciaMemoria, LimitadorCubeta, MetricasMemoria
from ..publishers import PublicadorJsonl, PublicadorKafka, PublicadorMemoria
from ..raw_codec import CodificadorRaw
from ..secretaria_csv import FuenteSecretariaCsv
from ..sources_registry import RegistroFuentesJson
from ..storage import abrir_almacen, leer_objeto

log = logging.getLogger("ingestion")


def _base(uri: str) -> str:
    return "." if uri.startswith("s3://") else str(Path(uri).resolve().parent)


# --- Receptor de replay ---------------------------------------------------------------------

def cargar(uri_config: str) -> Config:
    return cargar_config(leer_objeto(uri_config).decode("utf-8"), base_dir=_base(uri_config))


def fuente(cfg: Config | ConfigHistorico):
    f = cfg.fuente
    if f["tipo"] != "secretaria_csv":
        raise ValueError(f"Tipo de fuente no soportado: {f['tipo']}")
    return FuenteSecretariaCsv(
        pasajeros=leer_objeto(cfg.resolver(f["pasajeros"])),
        recorridos=leer_objeto(cfg.resolver(f["recorridos"])),
        source_id=cfg.source_id, zona=cfg.zona,
        nombre_pasajeros=f["pasajeros"], nombre_recorridos=f["recorridos"])


def publicador(destino: str, client_id: str = "mobi-ingestion"):
    """kafka | memoria | jsonl:<ruta>"""
    if destino == "kafka":
        bootstrap = os.environ.get("KAFKA_BOOTSTRAP")
        if not bootstrap:
            raise RuntimeError("Defina KAFKA_BOOTSTRAP (host:puerto del broker)")
        return PublicadorKafka(bootstrap, client_id=client_id)
    if destino == "memoria":
        return PublicadorMemoria()
    if destino.startswith("jsonl:"):
        return PublicadorJsonl(destino[6:])
    raise ValueError(f"Destino desconocido: {destino}")


def correr_preparar(cfg: Config) -> dict:
    return preparar(fuente(cfg), abrir_almacen(cfg.resolver(cfg.trabajo_uri)), cfg.source_id,
                    cfg.zona)


def salida_replay(cfg: Config, destino: str):
    """http(s)://receptor -> por el receptor HTTP (API key en INGESTION_API_KEY), como una
    agencia; kafka | memoria | jsonl:<ruta> -> directo a telemetry.raw."""
    if destino.startswith(("http://", "https://")):
        clave = os.environ.get("INGESTION_API_KEY")
        if not clave:
            raise RuntimeError("Defina INGESTION_API_KEY (API key de la fuente en el receptor)")
        return SalidaHttp(destino, clave)
    return SalidaRaw(CodificadorRaw(), publicador(destino, client_id="mobi-ingestion-replay"),
                     cfg.topic)


def correr_tick(cfg: Config, salida, ahora=None) -> dict:
    """`salida`: una SalidaReplay o un Publicador (se escribe directo en telemetry.raw)."""
    if not hasattr(salida, "enviar"):
        salida = SalidaRaw(CodificadorRaw(), salida, cfg.topic)
    return ejecutar_tick(cfg, abrir_almacen(cfg.resolver(cfg.trabajo_uri)), salida, ahora)


def bucle_replay(cfg: Config, pub, cada_s: float) -> None:
    """Receptor de replay como proceso: un tick cada `cada_s` segundos de reloj real. Un tick
    fallido se registra y el siguiente retoma desde el checkpoint."""
    while True:
        inicio = time.monotonic()
        try:
            log.info(json.dumps({"tick": correr_tick(cfg, pub)}, ensure_ascii=False))
        except Exception:  # noqa: BLE001 - el proceso sigue; el checkpoint no avanzo
            log.exception("tick fallido; se reintenta en el siguiente")
        time.sleep(max(0.0, cada_s - (time.monotonic() - inicio)))


# --- Normalizador ---------------------------------------------------------------------------

def cargar_normalizador(uri_config: str) -> ConfigNormalizador:
    return cargar_config_normalizador(leer_objeto(uri_config).decode("utf-8"),
                                      base_dir=_base(uri_config))


def cargar_registro(uri_fuentes: str) -> RegistroFuentesJson:
    base = _base(uri_fuentes)
    return RegistroFuentesJson(  # rutas relativas: contra la carpeta del registro
        leer_objeto(uri_fuentes).decode("utf-8"),
        leer=lambda uri: leer_objeto(resolver_uri(base, uri)))


def armar_normalizador(cfg: ConfigNormalizador) -> Normalizador:
    registro = cargar_registro(cfg.resolver(cfg.fuentes_uri))
    gtfs = leer_objeto(cfg.resolver(cfg.gtfs_uri))
    referencias: dict[str, ReferenciaGtfsZip] = {}

    def referencia_para(f: FuenteRegistrada) -> ReferenciaGtfsZip:
        if f.gtfs_regla_codigo_ruta not in referencias:
            referencias[f.gtfs_regla_codigo_ruta] = ReferenciaGtfsZip(gtfs, f.gtfs_regla_codigo_ruta)
        return referencias[f.gtfs_regla_codigo_ruta]

    return Normalizador(registro, decodificadores(), referencia_para,
                        CodificadorGtfsRt(cfg.topic_salida), CodificadorRaw(), cfg.topic_rechazos)


def procesar_lote(normalizador: Normalizador, valores: list[tuple[bytes | None, bytes]],
                  pub) -> ResultadoLote:
    """Lote de telemetry.raw (clave, valor) -> salida publicada. Lanza si la publicacion falla."""
    codec = CodificadorRaw()
    recepciones, invalidos = [], []
    for clave, valor in valores:
        try:
            recepciones.append(codec.decodificar(valor))
        except ValueError as e:
            rec = Recepcion(raw_id="", source_id=(clave or b"").decode("utf-8", "replace"),
                            receiver_type="UNSPECIFIED", receiver_id="",
                            received_at=datetime.now(timezone.utc),
                            content_type="application/octet-stream", payload=valor)
            invalidos.append(normalizador.rechazo_sobre_invalido(rec, str(e)[:200]))
    res = normalizador.normalizar(recepciones)
    res.mensajes = invalidos + res.mensajes
    res.rechazados += len(invalidos)
    if res.mensajes:
        pub.publicar(res.mensajes)
    return res


def bucle_normalizar(cfg: ConfigNormalizador, pub) -> None:
    """Consume telemetry.raw y confirma la posicion solo despues de publicar. Si la publicacion
    falla, el proceso termina sin confirmar (Docker lo reinicia y relee el lote)."""
    from ..consumers import ConsumidorKafka

    bootstrap = os.environ.get("KAFKA_BOOTSTRAP")
    if not bootstrap:
        raise RuntimeError("Defina KAFKA_BOOTSTRAP (host:puerto del broker)")
    normalizador = armar_normalizador(cfg)
    consumidor = ConsumidorKafka(bootstrap, cfg.topic_entrada, cfg.grupo)
    log.info("normalizador escuchando %s (grupo %s)", cfg.topic_entrada, cfg.grupo)
    try:
        while True:
            lote = consumidor.leer_lote()
            if not lote:
                continue
            res = procesar_lote(normalizador, [(m.clave, m.valor) for m in lote], pub)
            consumidor.confirmar()
            log.info(json.dumps({"lote": len(lote), **res.resumen()}, ensure_ascii=False))
    finally:
        consumidor.cerrar()


class PublicadorNormalizando:
    """Para pruebas y `simular --normalizador`: recibe lo que el replay publicaria en
    telemetry.raw, lo pasa por el normalizador y publica la salida en `destino`. Es el mismo
    camino que con Kafka, sin Kafka."""

    def __init__(self, normalizador: Normalizador, destino):
        self.normalizador = normalizador
        self.destino = destino
        self.ultimo: ResultadoLote | None = None

    def publicar(self, mensajes: list[Mensaje]) -> None:
        self.ultimo = procesar_lote(self.normalizador, [(m.clave, m.valor) for m in mensajes],
                                    self.destino)


# --- Receptor HTTP ----------------------------------------------------------------------------

def cargar_receptor(uri_config: str) -> ConfigReceptor:
    return cargar_config_receptor(leer_objeto(uri_config).decode("utf-8"),
                                  base_dir=_base(uri_config))


def publicador_receptor(destino: str):
    """Kafka con tiempos cortos: si no confirma en ~10 s, la agencia recibe 503 y reintenta.
    delivery_timeout_ms < esperar_s: lo que recibio 503 ya vencio en el productor y no se entrega
    despues (si no, el reintento de la agencia lo duplicaria en telemetry.raw)."""
    if destino != "kafka":
        return publicador(destino)
    bootstrap = os.environ.get("KAFKA_BOOTSTRAP")
    if not bootstrap:
        raise RuntimeError("Defina KAFKA_BOOTSTRAP (host:puerto del broker)")
    return PublicadorKafka(bootstrap, client_id="mobi-ingestion-receiver", esperar_s=10,
                           vaciar=False, linger_ms=5, request_timeout_ms=5000,
                           delivery_timeout_ms=9000, max_block_ms=5000)


def armar_receptor(cfg: ConfigReceptor, pub) -> tuple[Receptor, MetricasMemoria]:
    import socket

    metricas = MetricasMemoria()
    receptor = Receptor(
        credenciales=CredencialesJson(leer_objeto(cfg.resolver(cfg.credenciales_uri)).decode("utf-8")),
        registro=cargar_registro(cfg.resolver(cfg.fuentes_uri)),
        content_types_por_formato=content_types_por_formato(),
        codificador=CodificadorRaw(), publicador=pub, limitador=LimitadorCubeta(),
        idempotencia=IdempotenciaMemoria(), metricas=metricas,
        receiver_id=cfg.receiver_id or f"http:{socket.gethostname()}",
        topic=cfg.topic, max_bytes=cfg.max_bytes)
    return receptor, metricas


# --- Trabajos por lotes sobre el lago -----------------------------------------------------------

def cargar_historico_config(uri_config: str) -> ConfigHistorico:
    return cargar_config_historico(leer_objeto(uri_config).decode("utf-8"),
                                   base_dir=_base(uri_config))


def correr_historico(cfg: ConfigHistorico) -> dict:
    from ...application.historical_load import cargar_historico
    from ..lake_formats import SerializadorArchivos
    from ..lake_historical import TraductorHistoricoProtobuf

    registrada = cargar_registro(cfg.resolver(cfg.fuentes_uri)).obtener(cfg.source_id)
    if registrada is None:
        raise ValueError(f"La fuente {cfg.source_id} no esta en el registro de fuentes")
    referencia = ReferenciaGtfsZip(leer_objeto(cfg.resolver(cfg.gtfs_uri)),
                                   registrada.gtfs_regla_codigo_ruta)
    return cargar_historico(fuente(cfg), cfg.source_id, registrada.caja_valida,
                            TraductorHistoricoProtobuf(registrada, referencia),
                            SerializadorArchivos(), abrir_almacen(cfg.resolver(cfg.lago_uri)))


def correr_compactar(cfg: ConfigLakeSink, simular: bool = False) -> list[dict]:
    from zoneinfo import ZoneInfo

    from ...application.compact import compactar
    from ..lake_formats import DATASET_VEHICLE_POSITION, CombinadorParquet

    return compactar(abrir_almacen(cfg.resolver(cfg.lago_uri)), CombinadorParquet(),
                     DATASET_VEHICLE_POSITION, ZoneInfo(cfg.zona_horaria), simular)


# --- lake-sink --------------------------------------------------------------------------------

def cargar_lake_sink(uri_config: str) -> ConfigLakeSink:
    return cargar_config_lake_sink(leer_objeto(uri_config).decode("utf-8"),
                                   base_dir=_base(uri_config))


def armar_lake_sink(cfg: ConfigLakeSink, reloj=None) -> LakeSink:
    from datetime import timedelta

    from ..lake_formats import SerializadorArchivos, TraductorProtobuf

    extra = {"reloj": reloj} if reloj else {}
    return LakeSink(abrir_almacen(cfg.resolver(cfg.lago_uri)), TraductorProtobuf(cfg.zona_horaria),
                    SerializadorArchivos(), cada=timedelta(seconds=cfg.cada_s),
                    max_mensajes=cfg.max_mensajes, **extra)


def bucle_lake_sink(cfg: ConfigLakeSink) -> None:
    """Lee los topics y escribe en el lago. Confirma la posicion en Kafka solo despues de escribir
    todo lo leido. Si una escritura falla, el proceso termina sin confirmar (Docker lo reinicia y
    relee desde lo ultimo confirmado). Al detenerse (SIGTERM) escribe lo pendiente."""
    from ..consumers import ConsumidorKafka

    bootstrap = os.environ.get("KAFKA_BOOTSTRAP")
    if not bootstrap:
        raise RuntimeError("Defina KAFKA_BOOTSTRAP (host:puerto del broker)")
    sink = armar_lake_sink(cfg)
    consumidor = ConsumidorKafka(bootstrap, list(cfg.topics), cfg.grupo,
                                 client_id="mobi-lake-sink", max_registros=2000)
    log.info("lake-sink escuchando %s (grupo %s) -> %s", ", ".join(cfg.topics), cfg.grupo,
             cfg.lago_uri)

    def vaciar() -> None:
        r = sink.vaciar()
        consumidor.confirmar()
        log.info(json.dumps({k: v for k, v in r.items() if k != "detalle"}, ensure_ascii=False))

    try:
        while True:
            sink.agregar(consumidor.leer_consumidos())
            if sink.debe_vaciar():
                vaciar()
    except (SystemExit, KeyboardInterrupt):
        if sink.pendientes:
            vaciar()
        raise
    finally:
        consumidor.cerrar()
