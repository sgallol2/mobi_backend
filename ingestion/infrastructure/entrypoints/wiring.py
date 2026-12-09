"""Raiz de composicion: arma los casos de uso con sus adaptadores a partir de la configuracion."""

from __future__ import annotations

import csv
import io
import os
from dataclasses import replace
from pathlib import Path

from ...application.config import Config, cargar_config
from ...application.prepare import preparar
from ...application.tick import ejecutar_tick
from ..gtfs_reference import ReferenciaGtfsZip
from ..gtfs_rt_encoder import CodificadorGtfsRt
from ..publishers import PublicadorJsonl, PublicadorKafka, PublicadorMemoria
from ..secretaria_csv import FuenteSecretariaCsv
from ..storage import abrir_almacen, leer_objeto


def cargar(uri_config: str) -> Config:
    base = "." if uri_config.startswith("s3://") else str(Path(uri_config).resolve().parent)
    cfg = cargar_config(leer_objeto(uri_config).decode("utf-8"), base_dir=base)
    if cfg.placas_accesibles_uri:
        filas = csv.DictReader(io.StringIO(
            leer_objeto(cfg.resolver(cfg.placas_accesibles_uri)).decode("utf-8-sig")))
        placas = {f["placa"].strip() for f in filas if f.get("placa", "").strip()}
        cfg = replace(cfg, placas_accesibles=cfg.placas_accesibles | placas)
    return cfg


def fuente(cfg: Config):
    f = cfg.fuente
    if f["tipo"] != "secretaria_csv":
        raise ValueError(f"Tipo de fuente no soportado: {f['tipo']}")
    return FuenteSecretariaCsv(
        pasajeros=leer_objeto(cfg.resolver(f["pasajeros"])),
        recorridos=leer_objeto(cfg.resolver(f["recorridos"])),
        source_id=cfg.source_id, zona=cfg.zona,
        nombre_pasajeros=f["pasajeros"], nombre_recorridos=f["recorridos"])


def publicador(destino: str):
    """kafka | memoria | jsonl:<ruta>"""
    if destino == "kafka":
        bootstrap = os.environ.get("KAFKA_BOOTSTRAP")
        if not bootstrap:
            raise RuntimeError("Defina KAFKA_BOOTSTRAP (host:puerto del broker)")
        return PublicadorKafka(bootstrap)
    if destino == "memoria":
        return PublicadorMemoria()
    if destino.startswith("jsonl:"):
        return PublicadorJsonl(destino[6:])
    raise ValueError(f"Destino desconocido: {destino}")


def correr_preparar(cfg: Config) -> dict:
    return preparar(fuente(cfg), abrir_almacen(cfg.resolver(cfg.trabajo_uri)), cfg.source_id,
                    cfg.zona, cfg.caja_valida)


def correr_tick(cfg: Config, pub, ahora=None) -> dict:
    referencia = ReferenciaGtfsZip(leer_objeto(cfg.resolver(cfg.gtfs_uri)), cfg.gtfs_regla_codigo_ruta)
    return ejecutar_tick(cfg, abrir_almacen(cfg.resolver(cfg.trabajo_uri)), referencia,
                         CodificadorGtfsRt(cfg.topic), pub, ahora)
