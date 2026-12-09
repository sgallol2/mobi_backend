"""
Puertos de la ingesta (arquitectura hexagonal). Los casos de uso dependen solo de estas
interfaces; la infraestructura las implementa (S3 o disco, CSV, Kafka, GTFS en zip).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from ..domain.replay_clock import RelojReplay
from ..domain.telemetry import TelemetryRecord


class Almacen(Protocol):
    """Almacenamiento de objetos bajo un prefijo (S3 o carpeta local)."""

    def leer(self, ruta: str) -> bytes | None: ...
    def escribir(self, ruta: str, datos: bytes) -> None: ...
    def listar(self, prefijo: str) -> list[str]: ...


class FuenteTelemetria(Protocol):
    """Lee los registros crudos de una fuente y los traduce al modelo interno."""

    def leer(self) -> Iterable[TelemetryRecord]: ...
    def describir(self) -> dict: ...


@dataclass(frozen=True)
class RutaGtfs:
    route_id: str
    trip_id: str | None       # viaje modelo (frecuencias) si la ruta tiene uno solo
    direction_id: int | None


class ReferenciaGtfs(Protocol):
    """Catalogo del GTFS estatico (snapshot que exporta Gestion de la Red)."""

    version: str

    def resolver(self, codigo_ruta_fuente: str | None) -> RutaGtfs | None: ...


@dataclass(frozen=True)
class Mensaje:
    topic: str
    clave: bytes
    valor: bytes
    cabeceras: tuple[tuple[str, bytes], ...] = ()


@dataclass(frozen=True)
class ContextoPublicacion:
    source_mode: str          # LIVE | REPLAY | SIMULATED
    replay_run_id: str
    trace_id: str
    ingest_ts: datetime
    reloj: RelojReplay
    zona_horaria: str
    gtfs_version: str
    placas_accesibles: frozenset[str] = field(default_factory=frozenset)


class CodificadorEventos(Protocol):
    """Traduce un registro interno al mensaje publicado (EventEnvelope + GTFS-RT)."""

    def codificar(self, registro: TelemetryRecord, ruta: RutaGtfs | None,
                  ctx: ContextoPublicacion) -> Mensaje: ...


class Publicador(Protocol):
    """Publica un lote completo o lanza una excepcion (TelemetryPublisher de la propuesta)."""

    def publicar(self, mensajes: list[Mensaje]) -> None: ...
