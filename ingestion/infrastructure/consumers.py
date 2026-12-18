"""
Adaptador de entrada del normalizador (telemetry.raw, grupo ingestion-normalizer) y de lake-sink
(varios topics, grupo lake-sink).

Confirmacion manual: la posicion en telemetry.raw se confirma solo despues de publicar la salida
(telemetry.vehicle-position y telemetry.raw.rejected). Si el proceso cae antes, el lote se vuelve
a leer y produce los mismos event_id (entrega al menos una vez; Monitoreo deduplica).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from ..application.ports import MensajeConsumido


@dataclass(frozen=True)
class MensajeRaw:
    clave: bytes | None
    valor: bytes


class ConsumidorKafka:
    def __init__(self, bootstrap: str, topic: str | list[str], grupo: str,
                 client_id: str = "mobi-ingestion-normalizer", max_registros: int = 500):
        from kafka import KafkaConsumer

        topics = [topic] if isinstance(topic, str) else list(topic)
        self._c = KafkaConsumer(
            *topics,
            bootstrap_servers=bootstrap.split(","),
            group_id=grupo,
            client_id=client_id,
            enable_auto_commit=False,
            auto_offset_reset="earliest",  # una fuente nueva o un grupo nuevo empieza desde lo retenido
            max_poll_records=max_registros,
        )

    def leer_lote(self, espera_ms: int = 1000) -> list[MensajeRaw]:
        lote = self._c.poll(timeout_ms=espera_ms)
        return [MensajeRaw(r.key, r.value) for registros in lote.values() for r in registros]

    def leer_consumidos(self, espera_ms: int = 1000) -> list[MensajeConsumido]:
        """Como leer_lote, con topic, particion, offset e instante de Kafka (para lake-sink)."""
        lote = self._c.poll(timeout_ms=espera_ms)
        return [MensajeConsumido(r.topic, r.partition, r.offset, r.key, r.value,
                                 datetime.fromtimestamp(r.timestamp / 1000, tz=timezone.utc))
                for registros in lote.values() for r in registros]

    def confirmar(self) -> None:
        self._c.commit()

    def cerrar(self) -> None:
        self._c.close()
