"""Adaptador de la carga historica: registro interno -> fila de Trusted."""

from __future__ import annotations

from datetime import datetime, timezone

from ..application.compact import MODO_HISTORICO
from ..application.ports import (ContextoPublicacion, FilaLago, FuenteRegistrada, MensajeConsumido,
                                 ReferenciaGtfs)
from ..domain.telemetry import TelemetryRecord
from .gtfs_rt_encoder import CodificadorGtfsRt
from .lake_formats import TraductorProtobuf

TOPIC = "telemetry.vehicle-position"
_SIN_USO = datetime(1970, 1, 1, tzinfo=timezone.utc)


class TraductorHistoricoProtobuf:
    """Usa el codificador del normalizador y el traductor de lake-sink, para que una fila historica
    sea igual a una en vivo. Lo que solo existe al pasar por el receptor y Kafka queda nulo."""

    def __init__(self, fuente: FuenteRegistrada, referencia: ReferenciaGtfs):
        self._referencia = referencia
        self._codificador = CodificadorGtfsRt(TOPIC)
        self._traductor = TraductorProtobuf(fuente.zona_horaria)
        # source_mode e ingest_ts son obligatorios en el sobre; aqui se reemplazan al traducir.
        self._ctx = ContextoPublicacion(
            source_mode="REPLAY", replay_run_id="", trace_id="", ingest_ts=_SIN_USO,
            zona_horaria=fuente.zona_horaria, gtfs_version=referencia.version,
            placas_accesibles=fuente.placas_accesibles)

    def traducir(self, registro: TelemetryRecord) -> FilaLago:
        ruta = self._referencia.resolver(registro.source_route_code)
        m = self._codificador.codificar(registro, ruta, self._ctx)
        f = self._traductor.traducir(MensajeConsumido(TOPIC, 0, 0, m.clave, m.valor, _SIN_USO))
        particiones = tuple((k, MODO_HISTORICO if k == "source_mode" else v)
                            for k, v in f.particiones)
        return FilaLago(f.dataset, particiones, {
            **f.fila, "ingest_ts": None, "kafka_partition": None, "kafka_offset": None})
