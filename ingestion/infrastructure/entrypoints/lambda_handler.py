"""
Handlers de AWS Lambda (flujo 6.3).

Variables de entorno:
  CONFIG_URI       s3://bucket/config/replay_041.json
  KAFKA_BOOTSTRAP  ip-privada:9092 (broker en EC2, misma VPC)

- handler_preparar: se ejecuta a mano (o al llegar un CSV nuevo a S3 Raw).
- handler_tick:     lo dispara una regla de EventBridge (rate(1 minute)).
"""

from __future__ import annotations

import json
import logging
import os

from .wiring import cargar, correr_preparar, correr_tick, publicador

log = logging.getLogger()
log.setLevel(logging.INFO)

_PUB = None  # se reutiliza entre invocaciones de la misma instancia (conexion a Kafka)


def _config(event):
    uri = (event or {}).get("config_uri") or os.environ["CONFIG_URI"]
    return cargar(uri)


def handler_preparar(event, context):
    manifest = correr_preparar(_config(event))
    resumen = {k: manifest[k] for k in ("validos", "cuarentena", "duplicados_descartados", "rango")}
    log.info(json.dumps({"preparar": resumen}))
    return resumen


def handler_tick(event, context):
    global _PUB
    if _PUB is None:
        _PUB = publicador("kafka")
    resumen = correr_tick(_config(event), _PUB)
    log.info(json.dumps({"tick": resumen}))
    return resumen
