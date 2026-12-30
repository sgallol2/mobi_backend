"""
Puertos de la ingesta (arquitectura hexagonal). Los casos de uso dependen solo de estas
interfaces; la infraestructura las implementa (S3 o disco, CSV, Kafka, GTFS en zip).

Flujo (docs/eventos-kafka.md, seccion 5):

    receptor (replay, HTTP, pull...) --Recepcion--> telemetry.raw
    telemetry.raw --Recepcion--> normalizador --Decodificador--> TelemetryRecord
        --ReferenciaGtfs + CodificadorEventos--> telemetry.vehicle-position
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from ..domain.quality import CajaValida
from ..domain.telemetry import TelemetryRecord


class Almacen(Protocol):
    """Almacenamiento de objetos bajo un prefijo (S3 o carpeta local)."""

    def leer(self, ruta: str) -> bytes | None: ...
    def escribir(self, ruta: str, datos: bytes) -> None: ...
    def listar(self, prefijo: str) -> list[str]: ...
    def borrar(self, ruta: str) -> None: ...


class FuenteTelemetria(Protocol):
    """Lee los registros crudos de una fuente historica y los traduce al modelo interno."""

    def leer(self) -> Iterable[TelemetryRecord]: ...
    def describir(self) -> dict: ...


@dataclass(frozen=True)
class Mensaje:
    topic: str
    clave: bytes
    valor: bytes
    cabeceras: tuple[tuple[str, bytes], ...] = ()


class Publicador(Protocol):
    """Publica un lote completo o lanza una excepcion."""

    def publicar(self, mensajes: list[Mensaje]) -> None: ...


# --- Recepcion: lo que un receptor escribe en telemetry.raw (RawTelemetry) --------------------

class TipoReceptor:
    HTTP_PUSH = "HTTP_PUSH"
    PULL = "PULL"
    STREAM = "STREAM"
    FILE = "FILE"
    REPLAY = "REPLAY"


@dataclass(frozen=True)
class Recepcion:
    """Bytes recibidos de una fuente, sin interpretar, con los datos de la recepcion."""

    raw_id: str
    source_id: str              # de la credencial o del registro de fuentes, nunca del cuerpo
    receiver_type: str          # TipoReceptor
    receiver_id: str
    received_at: datetime
    content_type: str
    payload: bytes
    request_id: str = ""
    payload_uri: str = ""
    attributes: dict[str, str] = field(default_factory=dict)
    reject_reason: str = ""     # solo en telemetry.raw.rejected


class CodificadorRecepcion(Protocol):
    """Recepcion <-> mensaje de telemetry.raw / telemetry.raw.rejected (RawTelemetry)."""

    def codificar(self, recepcion: Recepcion, topic: str) -> Mensaje: ...
    def decodificar(self, valor: bytes) -> Recepcion: ...


# --- Normalizador -----------------------------------------------------------------------------

@dataclass(frozen=True)
class FuenteRegistrada:
    """Entrada del registro de fuentes: como recibir e interpretar lo que llega de una agencia."""

    source_id: str
    formato: str                         # decodificador, p. ej. "secretaria_json", "gtfs_rt"
    receptor: str = TipoReceptor.HTTP_PUSH   # por donde llega (el receptor HTTP lo exige)
    zona_horaria: str = "America/Bogota"
    gtfs_regla_codigo_ruta: str = r"^(\S+)"
    placas_accesibles: frozenset[str] = field(default_factory=frozenset)  # normalizar_placa
    caja_valida: CajaValida = CajaValida()
    activa: bool = True
    simulada: bool = False               # agencia simulada (replay): sus posiciones salen como REPLAY
    limite_por_minuto: int = 120         # solicitudes HTTP por minuto


class RegistroFuentes(Protocol):
    def obtener(self, source_id: str) -> FuenteRegistrada | None: ...


class Decodificador(Protocol):
    """Traduce el contenido de una recepcion (un formato) a registros internos. El source_id de
    los registros es siempre el de la recepcion. Lanza ValueError si el contenido no se entiende."""

    content_types: tuple[str, ...]       # los que acepta el receptor HTTP para este formato

    def decodificar(self, recepcion: Recepcion, fuente: FuenteRegistrada
                    ) -> list[TelemetryRecord]: ...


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
class ContextoPublicacion:
    source_mode: str          # LIVE | REPLAY | SIMULATED
    replay_run_id: str
    trace_id: str
    ingest_ts: datetime       # cuando el receptor lo recibio
    zona_horaria: str
    gtfs_version: str
    placas_accesibles: frozenset[str] = field(default_factory=frozenset)  # normalizar_placa


class CodificadorEventos(Protocol):
    """Traduce un registro interno al mensaje publicado (EventEnvelope + GTFS-RT)."""

    def codificar(self, registro: TelemetryRecord, ruta: RutaGtfs | None,
                  ctx: ContextoPublicacion) -> Mensaje: ...


# --- Receptor HTTP ----------------------------------------------------------------------------

class Credenciales(Protocol):
    """Credencial (API key) -> source_id. Solo guarda hashes de las claves."""

    def fuente_de(self, credencial: str) -> str | None: ...


class Limitador(Protocol):
    """Limite de solicitudes por fuente. Devuelve 0 si se permite, o los segundos a esperar."""

    def esperar(self, source_id: str, por_minuto: int) -> int: ...


class RegistroIdempotencia(Protocol):
    """Idempotency-Key ya aceptadas (por fuente) y el raw_id con que se guardaron."""

    def buscar(self, source_id: str, clave: str) -> str | None: ...
    def guardar(self, source_id: str, clave: str, raw_id: str) -> None: ...


class Metricas(Protocol):
    def registrar(self, source_id: str, resultado: str, instante: datetime) -> None: ...


# --- Salida del receptor de replay --------------------------------------------------------------

@dataclass(frozen=True)
class LoteReplay:
    source_id: str
    run_id: str
    ancla: str                # ancla del reloj simulado (identifica la vuelta)
    ahora: datetime


class SalidaReplay(Protocol):
    """Entrega los registros del tick (ya en reloj simulado): directo a telemetry.raw o por HTTP
    como una agencia. Lanza si no se entregaron todos: el checkpoint no avanza."""

    def enviar(self, registros: list[TelemetryRecord], lote: LoteReplay) -> None: ...


# --- lake-sink --------------------------------------------------------------------------------

@dataclass(frozen=True)
class MensajeConsumido:
    """Un mensaje leido de Kafka con su ubicacion (topic, particion, offset)."""

    topic: str
    particion: int
    offset: int
    clave: bytes | None
    valor: bytes
    kafka_ts: datetime        # instante en que Kafka lo guardo (UTC)


@dataclass(frozen=True)
class FilaLago:
    """Lo que lake-sink escribe de un mensaje: dataset (zona/tabla), valores de particion y fila."""

    dataset: str                          # p. ej. "trusted/vehicle_position"
    particiones: tuple[tuple[str, str], ...]   # (("event_date", "2026-12-16"), ...)
    fila: dict


class TraductorLago(Protocol):
    """Mensaje de un topic -> fila del lago. Lanza ValueError si el mensaje no cumple el contrato."""

    def traducir(self, m: MensajeConsumido) -> FilaLago: ...
    def no_decodificable(self, m: MensajeConsumido, error: str) -> FilaLago: ...


class SerializadorLago(Protocol):
    """Filas de un dataset -> bytes de un archivo (JSONL comprimido o Parquet) y su extension."""

    def serializar(self, dataset: str, filas: list[dict]) -> tuple[bytes, str]: ...


# --- Trabajos por lotes sobre el lago -----------------------------------------------------------

class TraductorHistorico(Protocol):
    """Registro de un historico -> fila de Trusted, igual a la que deja lake-sink."""

    def traducir(self, registro: TelemetryRecord) -> FilaLago: ...


@dataclass(frozen=True)
class ArchivoUnido:
    datos: bytes
    filas_leidas: int
    filas: int                            # sin repetidas


class CombinadorLago(Protocol):
    """Une archivos de una particion y quita filas con el mismo event_id. Lanza si falta alguna."""

    def combinar(self, archivos: list[bytes]) -> ArchivoUnido: ...
