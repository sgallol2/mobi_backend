"""Adaptadores de salida: Kafka, memoria (pruebas) y JSONL decodificado (inspeccion local)."""

from __future__ import annotations

import json
from pathlib import Path

from google.protobuf.json_format import MessageToDict

from ..application.ports import Mensaje
from .contracts import envelope, raw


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


def a_dict(m: Mensaje) -> dict:
    """Mensaje decodificado (EventEnvelope o RawTelemetry) como dict, para inspeccion."""
    if m.topic.startswith("telemetry.raw"):
        valor = MessageToDict(raw.RawTelemetry.FromString(m.valor), preserving_proto_field_name=True)
        try:  # el payload como texto si lo es (base64 en MessageToDict)
            valor["payload"] = raw.RawTelemetry.FromString(m.valor).payload.decode("utf-8")
        except UnicodeDecodeError:
            pass
    else:
        valor = MessageToDict(envelope.EventEnvelope.FromString(m.valor),
                              preserving_proto_field_name=True)
    return {"topic": m.topic, "key": m.clave.decode(), "value": valor}


class PublicadorJsonl:
    """Escribe cada mensaje decodificado como JSON, para revisar el contrato sin Kafka."""

    def __init__(self, ruta: str | Path):
        self.ruta = Path(ruta)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)

    def publicar(self, mensajes: list[Mensaje]) -> None:
        with open(self.ruta, "a", encoding="utf-8") as f:
            for m in mensajes:
                f.write(json.dumps(a_dict(m), ensure_ascii=False) + "\n")


class PublicadorKafka:
    """Kafka privado (broker en EC2). La clave (source_id en telemetry.raw, vehicle_key en
    telemetry.vehicle-position) conserva el orden dentro de una particion; no hay orden global."""

    def __init__(self, bootstrap: str, client_id: str = "mobi-ingestion", esperar_s: float = 30,
                 vaciar: bool = True, **extra):
        """`vaciar=False` para el receptor HTTP: cada solicitud espera solo sus mensajes, no los
        de las demas que comparten el productor."""
        from kafka import KafkaProducer

        opciones = dict(acks="all", retries=5, linger_ms=50,
                        max_in_flight_requests_per_connection=1)  # reintentos sin reordenar
        opciones.update(extra)
        self._p = KafkaProducer(bootstrap_servers=bootstrap.split(","), client_id=client_id,
                                **opciones)
        self._esperar = esperar_s
        self._vaciar = vaciar

    def publicar(self, mensajes: list[Mensaje]) -> None:
        futuros = [self._p.send(m.topic, key=m.clave, value=m.valor, headers=list(m.cabeceras))
                   for m in mensajes]
        if self._vaciar:
            self._p.flush()
        for f in futuros:
            f.get(timeout=self._esperar)  # lanza si fallo: no se avanza checkpoint ni offset,
            # y el receptor responde 503

    def cerrar(self, timeout: float = 5):
        self._p.close(timeout=timeout)
