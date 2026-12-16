"""Adaptador: Recepcion <-> RawTelemetry (telemetry.raw y telemetry.raw.rejected, clave source_id)."""

from __future__ import annotations

from datetime import timezone

from google.protobuf.message import DecodeError
from google.protobuf.timestamp_pb2 import Timestamp

from ..application.ports import Mensaje, Recepcion, TipoReceptor
from .contracts import raw

CONTENT_TYPE = b"application/x-protobuf; message=mobi.events.v1.RawTelemetry"
TIPOS = {
    TipoReceptor.HTTP_PUSH: raw.RECEIVER_TYPE_HTTP_PUSH,
    TipoReceptor.PULL: raw.RECEIVER_TYPE_PULL,
    TipoReceptor.STREAM: raw.RECEIVER_TYPE_STREAM,
    TipoReceptor.FILE: raw.RECEIVER_TYPE_FILE,
    TipoReceptor.REPLAY: raw.RECEIVER_TYPE_REPLAY,
}
TIPOS_INVERSO = {v: k for k, v in TIPOS.items()}


class CodificadorRaw:
    def codificar(self, recepcion: Recepcion, topic: str) -> Mensaje:
        m = raw.RawTelemetry(
            raw_id=recepcion.raw_id,
            source_id=recepcion.source_id,
            receiver_type=TIPOS.get(recepcion.receiver_type, raw.RECEIVER_TYPE_UNSPECIFIED),
            receiver_id=recepcion.receiver_id,
            content_type=recepcion.content_type,
            request_id=recepcion.request_id,
            payload=recepcion.payload,
            payload_uri=recepcion.payload_uri,
            attributes=recepcion.attributes,
            reject_reason=recepcion.reject_reason,
        )
        ts = Timestamp()
        ts.FromDatetime(recepcion.received_at)
        m.received_at.CopyFrom(ts)
        cabeceras = [("content_type", CONTENT_TYPE)]
        if recepcion.reject_reason:
            cabeceras.append(("reject_reason", recepcion.reject_reason.encode()))
        return Mensaje(topic=topic, clave=recepcion.source_id.encode(),
                       valor=m.SerializeToString(), cabeceras=tuple(cabeceras))

    def decodificar(self, valor: bytes) -> Recepcion:
        try:
            m = raw.RawTelemetry.FromString(valor)
        except DecodeError as e:
            raise ValueError(f"No es un RawTelemetry: {e}") from e
        if not m.source_id:
            raise ValueError("RawTelemetry sin source_id")
        return Recepcion(
            raw_id=m.raw_id,
            source_id=m.source_id,
            receiver_type=TIPOS_INVERSO.get(m.receiver_type, "UNSPECIFIED"),
            receiver_id=m.receiver_id,
            received_at=m.received_at.ToDatetime(timezone.utc),
            content_type=m.content_type,
            payload=m.payload,
            request_id=m.request_id,
            payload_uri=m.payload_uri,
            attributes=dict(m.attributes),
            reject_reason=m.reject_reason,
        )
