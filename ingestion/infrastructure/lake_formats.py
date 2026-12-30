"""
Adaptadores de lake-sink: mensajes de Kafka (protobuf) -> filas del lago, y filas -> archivos.

- Raw (telemetry.raw y la cuarentena telemetry.raw.rejected): JSON Lines con gzip. Una linea por
  RawTelemetry con el payload tal como llego (texto si es UTF-8; si no, base64). Es la copia fiel
  para volver a normalizar si cambian las reglas.
- Trusted (telemetry.vehicle-position): Parquet con columnas planas (tabla vehicle_position de
  docs/esquemas-datos.md, seccion 8). event_date y source_mode van en la ruta (particiones Hive) y
  no dentro del archivo, como espera Athena.
- raw/undecodable: lo que no cumple el contrato, en base64 con el error.

Las fechas de particion son locales (zona de la configuracion): un dia de servicio en Medellin no
se parte a las 19:00, que es la medianoche UTC.
"""

from __future__ import annotations

import base64
import gzip
import io
import json
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

from ..application.ports import ArchivoUnido, FilaLago, MensajeConsumido
from .contracts import envelope, gtfs_rt
from .raw_codec import CodificadorRaw

UTC = timezone.utc
_NO_SEGURO = re.compile(r"[^A-Za-z0-9_.-]")

DATASET_RAW = "raw/telemetry"
DATASET_CUARENTENA = "raw/quarantine"
DATASET_NO_DECODIFICABLE = "raw/undecodable"
DATASET_VEHICLE_POSITION = "trusted/vehicle_position"

DATASET_POR_TOPIC = {
    "telemetry.raw": DATASET_RAW,
    "telemetry.raw.rejected": DATASET_CUARENTENA,
    "telemetry.vehicle-position": DATASET_VEHICLE_POSITION,
}

TS = pa.timestamp("us", tz="UTC")
ESQUEMA_VEHICLE_POSITION = pa.schema([
    ("event_id", pa.string()),
    ("event_type", pa.string()),
    ("schema_version", pa.int32()),
    ("event_ts", TS),
    ("trace_id", pa.string()),
    ("source_id", pa.string()),
    ("vehicle_key", pa.string()),
    ("vehicle_label", pa.string()),
    ("license_plate", pa.string()),
    ("wheelchair_accessible", pa.string()),
    ("route_id", pa.string()),
    ("trip_id", pa.string()),
    ("direction_id", pa.int32()),
    ("trip_start_date", pa.string()),
    ("trip_start_time", pa.string()),
    ("lat", pa.float64()),
    ("lon", pa.float64()),
    ("bearing", pa.float64()),
    ("speed_mps", pa.float64()),
    ("replay_run_id", pa.string()),
    ("ingest_ts", TS),
    ("original_event_ts", TS),
    ("gtfs_version", pa.string()),
    ("source_record_ref", pa.string()),
    ("source_trip_ref", pa.string()),
    ("source_route_code", pa.string()),
    ("quality_flags", pa.list_(pa.string())),
    ("boarded", pa.int32()),
    ("alighted", pa.int32()),
    ("kafka_partition", pa.int32()),
    ("kafka_offset", pa.int64()),
])


def _seguro(valor: str) -> str:
    """Valor apto para una carpeta de particion (source_id=..., topic=...)."""
    return _NO_SEGURO.sub("_", valor) or "_"


def _o_nulo(texto: str) -> str | None:
    return texto or None


def _payload(datos: bytes) -> tuple[str, str]:
    try:
        return datos.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return base64.b64encode(datos).decode("ascii"), "base64"


class TraductorProtobuf:
    def __init__(self, zona_horaria: str = "America/Bogota"):
        self._zona = ZoneInfo(zona_horaria)
        self._raw = CodificadorRaw()

    def _fecha(self, instante: datetime) -> str:
        return instante.astimezone(self._zona).date().isoformat()

    @staticmethod
    def _kafka(m: MensajeConsumido) -> dict:
        return {"kafka_topic": m.topic, "kafka_partition": m.particion, "kafka_offset": m.offset,
                "kafka_ts": m.kafka_ts}

    def traducir(self, m: MensajeConsumido) -> FilaLago:
        dataset = DATASET_POR_TOPIC.get(m.topic)
        if dataset is None:
            raise ValueError(f"Topic sin dataset en el lago: {m.topic}")
        if dataset == DATASET_VEHICLE_POSITION:
            return self._vehicle_position(m)
        return self._recepcion(m, dataset)

    def _recepcion(self, m: MensajeConsumido, dataset: str) -> FilaLago:
        r = self._raw.decodificar(m.valor)   # ValueError si no es un RawTelemetry
        payload, codificacion = _payload(r.payload)
        fila = {
            "raw_id": r.raw_id, "source_id": r.source_id, "receiver_type": r.receiver_type,
            "receiver_id": r.receiver_id, "received_at": r.received_at,
            "content_type": r.content_type, "request_id": r.request_id,
            "attributes": dict(r.attributes), "payload_uri": r.payload_uri,
            "payload_encoding": codificacion, "payload": payload, **self._kafka(m)}
        if dataset == DATASET_CUARENTENA:
            fila["reject_reason"] = r.reject_reason
        return FilaLago(dataset, (("source_id", _seguro(r.source_id)),
                                  ("ingest_date", self._fecha(r.received_at))), fila)

    def _vehicle_position(self, m: MensajeConsumido) -> FilaLago:
        try:
            e = envelope.EventEnvelope.FromString(m.valor)
        except Exception as ex:  # noqa: BLE001 - DecodeError u otros del runtime de protobuf
            raise ValueError(f"No es un EventEnvelope: {ex}") from ex
        if not e.event_id or e.WhichOneof("payload") != "vehicle_position":
            raise ValueError("EventEnvelope sin event_id o sin vehicle_position")
        vp, ing = e.vehicle_position, e.ingestion
        if not vp.HasField("position"):
            raise ValueError("VehiclePosition sin posicion")
        event_ts = e.event_ts.ToDatetime(UTC)
        modo = envelope.SourceMode.Name(ing.source_mode)
        accesible = (gtfs_rt.VehicleDescriptor.WheelchairAccessible.Name(vp.vehicle.wheelchair_accessible)
                     if vp.vehicle.HasField("wheelchair_accessible") else None)
        conteo = ing.passenger_counts if ing.HasField("passenger_counts") else None
        fila = {
            "event_id": e.event_id, "event_type": e.event_type,
            "schema_version": e.schema_version, "event_ts": event_ts,
            "trace_id": _o_nulo(e.trace_id), "source_id": ing.source_id,
            "vehicle_key": vp.vehicle.id, "vehicle_label": _o_nulo(vp.vehicle.label),
            "license_plate": _o_nulo(vp.vehicle.license_plate),
            "wheelchair_accessible": accesible,
            "route_id": _o_nulo(vp.trip.route_id), "trip_id": _o_nulo(vp.trip.trip_id),
            "direction_id": vp.trip.direction_id if vp.trip.HasField("direction_id") else None,
            "trip_start_date": _o_nulo(vp.trip.start_date),
            "trip_start_time": _o_nulo(vp.trip.start_time),
            # GTFS-RT usa float32: se redondea a la precision real (6 decimales, ~0,1 m) para no
            # guardar ruido como 6.28000020980835.
            "lat": round(vp.position.latitude, 6), "lon": round(vp.position.longitude, 6),
            "bearing": round(vp.position.bearing, 1) if vp.position.HasField("bearing") else None,
            "speed_mps": round(vp.position.speed, 2) if vp.position.HasField("speed") else None,
            "replay_run_id": _o_nulo(ing.replay_run_id),
            "ingest_ts": ing.ingest_ts.ToDatetime(UTC) if ing.HasField("ingest_ts") else None,
            "original_event_ts": (ing.original_event_ts.ToDatetime(UTC)
                                  if ing.HasField("original_event_ts") else None),
            "gtfs_version": _o_nulo(ing.gtfs_version),
            "source_record_ref": _o_nulo(ing.source_record_ref),
            "source_trip_ref": _o_nulo(ing.source_trip_ref),
            "source_route_code": _o_nulo(ing.source_route_code),
            "quality_flags": list(ing.quality_flags),
            "boarded": conteo.boarded if conteo else None,
            "alighted": conteo.alighted if conteo else None,
            "kafka_partition": m.particion, "kafka_offset": m.offset,
        }
        return FilaLago(DATASET_VEHICLE_POSITION,
                        (("event_date", self._fecha(event_ts)), ("source_mode", modo)), fila)

    def no_decodificable(self, m: MensajeConsumido, error: str) -> FilaLago:
        fila = {**self._kafka(m),
                "key": (m.clave or b"").decode("utf-8", "replace"),
                "value_base64": base64.b64encode(m.valor).decode("ascii"), "error": error}
        return FilaLago(DATASET_NO_DECODIFICABLE,
                        (("topic", _seguro(m.topic)), ("ingest_date", self._fecha(m.kafka_ts))), fila)


def _json(valor):
    if isinstance(valor, datetime):
        return valor.astimezone(UTC).isoformat()
    raise TypeError(f"No serializable: {type(valor).__name__}")


class SerializadorArchivos:
    """Trusted en Parquet (snappy); Raw y no decodificables en JSON Lines con gzip."""

    def serializar(self, dataset: str, filas: list[dict]) -> tuple[bytes, str]:
        if dataset == DATASET_VEHICLE_POSITION:
            tabla = pa.Table.from_pylist(filas, schema=ESQUEMA_VEHICLE_POSITION)
            buf = io.BytesIO()
            pq.write_table(tabla, buf, compression="snappy")
            return buf.getvalue(), "parquet"
        texto = "".join(json.dumps(f, ensure_ascii=False, default=_json) + "\n" for f in filas)
        return gzip.compress(texto.encode("utf-8")), "jsonl.gz"


class CombinadorParquet:
    """Une archivos de Trusted. De un event_id repetido queda el de menor offset de Kafka, para que
    el resultado no dependa del orden de los archivos."""

    def combinar(self, archivos: list[bytes]) -> ArchivoUnido:
        t = pa.concat_tables([pq.read_table(io.BytesIO(a)) for a in archivos],
                             promote_options="default")
        t = t.sort_by([(c, "ascending") for c in ("event_id", "kafka_partition", "kafka_offset")])
        ids = t["event_id"].to_pylist()
        unida = t.take([i for i, e in enumerate(ids) if i == 0 or e != ids[i - 1]])
        # Las posiciones de un bus juntas y en orden: comprime mejor y es como se analizan.
        unida = unida.sort_by([(c, "ascending") for c in ("vehicle_key", "event_ts", "event_id")])
        buf = io.BytesIO()
        pq.write_table(unida, buf, compression="snappy")
        datos = buf.getvalue()

        escritos = pq.read_table(io.BytesIO(datos), columns=["event_id"])["event_id"].to_pylist()
        if len(escritos) != len(set(ids)) or set(escritos) != set(ids):
            raise RuntimeError("El archivo unido no tiene los mismos eventos que los originales")
        return ArchivoUnido(datos, filas_leidas=len(ids), filas=len(escritos))
