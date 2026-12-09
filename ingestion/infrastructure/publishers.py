"""Adaptadores de salida: Kafka, memoria (pruebas) y JSONL decodificado (inspeccion local)."""

from __future__ import annotations

import json
from pathlib import Path

from google.protobuf.json_format import MessageToDict

from ..application.ports import Mensaje
from .contracts import envelope


class PublicadorMemoria:
    def __init__(self, fallar_en: int | None = None):
        self.mensajes: list[Mensaje] = []
        self._fallar_en = fallar_en  # simula una caida en la llamada numero N
        self._llamadas = 0

    def publicar(self, mensajes: list[Mensaje]) -> None:
        self._llamadas += 1
        if self._fallar_en == self._llamadas:
            raise ConnectionError("Kafka no disponible (simulado)")
        self.mensajes.extend(mensajes)


class PublicadorJsonl:
    """Escribe cada mensaje decodificado como JSON, para revisar el contrato sin Kafka."""

    def __init__(self, ruta: str | Path):
        self.ruta = Path(ruta)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)

    def publicar(self, mensajes: list[Mensaje]) -> None:
        with open(self.ruta, "a", encoding="utf-8") as f:
            for m in mensajes:
                env = envelope.EventEnvelope.FromString(m.valor)
                f.write(json.dumps({"topic": m.topic, "key": m.clave.decode(),
                                    "value": MessageToDict(env, preserving_proto_field_name=True)},
                                   ensure_ascii=False) + "\n")


class PublicadorKafka:
    """Kafka privado (broker en EC2). La clave (vehicle_key) conserva el orden por vehiculo
    dentro de una particion; no se promete orden global."""

    def __init__(self, bootstrap: str, client_id: str = "mobi-ingestion", **extra):
        from kafka import KafkaProducer

        self._p = KafkaProducer(
            bootstrap_servers=bootstrap.split(","),
            client_id=client_id,
            acks="all",
            retries=5,
            linger_ms=50,
            max_in_flight_requests_per_connection=1,  # reintentos sin reordenar
            **extra,
        )

    def publicar(self, mensajes: list[Mensaje]) -> None:
        futuros = [self._p.send(m.topic, key=m.clave, value=m.valor, headers=list(m.cabeceras))
                   for m in mensajes]
        self._p.flush()
        for f in futuros:
            f.get(timeout=30)  # lanza si algun envio fallo: el checkpoint no avanza

    def cerrar(self):
        self._p.close()
