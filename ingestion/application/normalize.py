"""
Caso de uso: normalizar un lote de telemetry.raw (docs/eventos-kafka.md, seccion 5.1).

Por cada recepcion:
1. Busca la fuente en el registro (el source_id viene de la recepcion, nunca del contenido).
2. La decodifica con el decodificador de su formato a registros internos.
3. Aplica las reglas de calidad: coordenadas, instantes e ids invalidos van a telemetry.raw.rejected
   con su motivo; los repetidos dentro del lote se descartan; los fuera de orden se marcan.
4. Empareja con el GTFS y codifica EventEnvelope{VehiclePosition} para telemetry.vehicle-position.

Devuelve los mensajes; el adaptador los publica y solo despues confirma su posicion en
telemetry.raw. El ultimo instante por vehiculo (fuera de orden) vive en memoria: cada fuente la
procesa una sola instancia porque la clave de telemetry.raw es source_id. Si se pierde (reinicio o
reasignacion de particiones), Monitoreo igual descarta posiciones mas viejas que las que tiene.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime

from ..domain.quality import depurar, marcar_fuera_de_orden
from ..domain.telemetry import QualityFlag
from .ports import (CodificadorEventos, CodificadorRecepcion, ContextoPublicacion, Decodificador,
                    FuenteRegistrada, Mensaje, Recepcion, ReferenciaGtfs, RegistroFuentes,
                    TipoReceptor)


class Motivo:
    FUENTE_DESCONOCIDA = "UNKNOWN_SOURCE"
    FUENTE_INACTIVA = "INACTIVE_SOURCE"
    FORMATO_NO_SOPORTADO = "UNSUPPORTED_FORMAT"
    NO_DECODIFICABLE = "DECODE_ERROR"
    NO_CODIFICABLE = "ENCODE_ERROR"
    SOBRE_INVALIDO = "INVALID_RAW_ENVELOPE"


def _codificable(texto: str) -> str:
    """El motivo puede citar texto de la fuente que no es UTF-8 valido (surrogates de un JSON)."""
    return texto.encode("utf-8", "replace").decode("utf-8")


@dataclass
class ResultadoLote:
    mensajes: list[Mensaje] = field(default_factory=list)   # salida y rechazos, en orden
    publicados: int = 0
    rechazados: int = 0
    duplicados: int = 0
    sin_ruta_gtfs: int = 0
    banderas: Counter = field(default_factory=Counter)
    rechazos_por_motivo: Counter = field(default_factory=Counter)

    def resumen(self) -> dict:
        return {"publicados": self.publicados, "rechazados": self.rechazados,
                "duplicados": self.duplicados, "sin_ruta_gtfs": self.sin_ruta_gtfs,
                "banderas": dict(self.banderas), "rechazos": dict(self.rechazos_por_motivo)}


class Normalizador:
    def __init__(self, registro: RegistroFuentes, decodificadores: dict[str, Decodificador],
                 referencia_para: Callable[[FuenteRegistrada], ReferenciaGtfs],
                 codificador: CodificadorEventos, codificador_raw: CodificadorRecepcion,
                 topic_rechazos: str = "telemetry.raw.rejected"):
        self._registro = registro
        self._decodificadores = decodificadores
        self._referencia_para = referencia_para
        self._codificador = codificador
        self._codificador_raw = codificador_raw
        self._topic_rechazos = topic_rechazos
        self._ultimo_por_vehiculo: dict[str, datetime] = {}

    def _rechazar(self, res: ResultadoLote, rec: Recepcion, motivo: str, detalle: str = "",
                  **atributos: str) -> None:
        razon = f"{motivo}: {detalle}" if detalle else motivo
        rechazo = replace(rec, reject_reason=_codificable(razon), attributes={
            **rec.attributes, **{k: _codificable(v) for k, v in atributos.items()}})
        res.mensajes.append(self._codificador_raw.codificar(rechazo, self._topic_rechazos))
        res.rechazados += 1
        res.rechazos_por_motivo[motivo] += 1

    def rechazo_sobre_invalido(self, rec: Recepcion, detalle: str) -> Mensaje:
        """Para el adaptador: un mensaje de telemetry.raw que ni siquiera es un RawTelemetry."""
        return self._codificador_raw.codificar(
            replace(rec, reject_reason=f"{Motivo.SOBRE_INVALIDO}: {detalle}"), self._topic_rechazos)

    def normalizar(self, recepciones: list[Recepcion]) -> ResultadoLote:
        res = ResultadoLote()
        vistos: set[tuple] = set()
        for rec in recepciones:
            fuente = self._registro.obtener(rec.source_id)
            if fuente is None:
                self._rechazar(res, rec, Motivo.FUENTE_DESCONOCIDA, rec.source_id)
                continue
            if not fuente.activa:
                self._rechazar(res, rec, Motivo.FUENTE_INACTIVA, rec.source_id)
                continue
            decodificador = self._decodificadores.get(fuente.formato)
            if decodificador is None:
                self._rechazar(res, rec, Motivo.FORMATO_NO_SOPORTADO, fuente.formato)
                continue
            try:
                registros = decodificador.decodificar(rec, fuente)
            except (ValueError, KeyError, TypeError) as e:
                self._rechazar(res, rec, Motivo.NO_DECODIFICABLE, str(e)[:200])
                continue

            depurados = depurar(registros, fuente.caja_valida, rec.received_at)
            for r in depurados.cuarentena:
                bloqueantes = [b for b in r.quality_flags if b in QualityFlag.BLOQUEANTES]
                self._rechazar(res, rec, bloqueantes[0], ",".join(bloqueantes[1:]),
                               source_record_ref=r.source_record_ref)
            res.duplicados += depurados.duplicados

            nuevos = []
            for r in depurados.validos:
                clave = (r.vehicle_key, r.event_ts)  # misma identidad que el event_id
                if clave in vistos:
                    res.duplicados += 1
                    continue
                vistos.add(clave)
                nuevos.append(r)
            nuevos = marcar_fuera_de_orden(nuevos, self._ultimo_por_vehiculo)

            referencia = self._referencia_para(fuente)
            ctx = ContextoPublicacion(
                # Agencia simulada (registro) o receptor de replay: REPLAY. El modo nunca sale
                # del contenido.
                source_mode=("REPLAY" if fuente.simulada or rec.receiver_type == TipoReceptor.REPLAY
                             else "LIVE"),
                replay_run_id=rec.attributes.get("replay_run_id", ""),
                trace_id=rec.request_id or rec.raw_id,
                ingest_ts=rec.received_at,
                zona_horaria=fuente.zona_horaria,
                gtfs_version=referencia.version,
                placas_accesibles=fuente.placas_accesibles)
            for r in nuevos:
                ruta = referencia.resolver(r.source_route_code)
                try:
                    mensaje = self._codificador.codificar(r, ruta, ctx)
                except (ValueError, TypeError) as e:
                    # Un valor que no cabe en el contrato no debe detener el resto de la particion.
                    self._rechazar(res, rec, Motivo.NO_CODIFICABLE, str(e)[:200],
                                   source_record_ref=str(r.source_record_ref))
                    continue
                res.sin_ruta_gtfs += ruta is None
                res.banderas.update(r.quality_flags)
                res.mensajes.append(mensaje)
                res.publicados += 1
        return res
