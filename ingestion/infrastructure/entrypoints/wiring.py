"""Raiz de composicion: arma los casos de uso con sus adaptadores a partir de la configuracion."""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from ...application.config import (Config, ConfigNormalizador, cargar_config,
                                   cargar_config_normalizador, resolver_uri)
from ...application.normalize import Normalizador, ResultadoLote
from ...application.ports import FuenteRegistrada, Mensaje, Recepcion
from ...application.prepare import preparar
from ...application.tick import ejecutar_tick
from ..decoders import decodificadores
from ..gtfs_reference import ReferenciaGtfsZip
from ..gtfs_rt_encoder import CodificadorGtfsRt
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


def fuente(cfg: Config):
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


def correr_tick(cfg: Config, pub, ahora=None) -> dict:
    return ejecutar_tick(cfg, abrir_almacen(cfg.resolver(cfg.trabajo_uri)), CodificadorRaw(),
                         pub, ahora)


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


def armar_normalizador(cfg: ConfigNormalizador) -> Normalizador:
    uri_fuentes = cfg.resolver(cfg.fuentes_uri)
    base_fuentes = _base(uri_fuentes)
    registro = RegistroFuentesJson(  # rutas relativas: contra la carpeta del registro
        leer_objeto(uri_fuentes).decode("utf-8"),
        leer=lambda uri: leer_objeto(resolver_uri(base_fuentes, uri)))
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
