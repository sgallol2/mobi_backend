"""
Modelo interno de telemetria: independiente del formato de la fuente (CSV, JSON, GTFS-RT...) y
del formato de salida (GTFS-RT en Kafka). Los decodificadores del normalizador traducen hacia
este modelo y el codificador, desde el.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime

# Largo maximo del id del vehiculo y de la placa: el de sus columnas en vehicle_state.
MAX_ID = 64


def normalizar_placa(placa: str) -> str:
    """Placa para comparar: "eqr 887" y "EQR-887" son EQR887."""
    return re.sub(r"[\W_]", "", placa).upper()


class QualityFlag:
    INVALID_COORD = "INVALID_COORD"      # fuera de la caja valida: va a cuarentena
    INVALID_TS = "INVALID_TS"            # sin instante valido: va a cuarentena
    FUTURE_TS = "FUTURE_TS"              # posterior a su recepcion: va a cuarentena
    INVALID_ID = "INVALID_ID"            # id o placa muy largos o ilegibles: va a cuarentena
    DUPLICATE = "DUPLICATE"              # repetido exacto en la fuente: se descarta
    OUT_OF_ORDER = "OUT_OF_ORDER"        # mas viejo que el ultimo publicado del vehiculo
    NO_DISPATCH = "NO_DISPATCH"          # el registro no cruza con un despacho conocido
    UNKNOWN_VEHICLE = "UNKNOWN_VEHICLE"  # sin id de vehiculo de la fuente; se usa la placa
    ROUTE_NOT_IN_GTFS = "ROUTE_NOT_IN_GTFS"  # la ruta de la fuente no existe en el GTFS
    LATE_SKIPPED = "LATE_SKIPPED"        # (solo conteo) omitido por superar el atraso maximo

    # Banderas que impiden publicar el registro como posicion.
    BLOQUEANTES = frozenset({INVALID_COORD, INVALID_TS, FUTURE_TS, INVALID_ID})


@dataclass(frozen=True)
class TelemetryRecord:
    """Una observacion de un vehiculo. Instantes en UTC con zona horaria."""

    source_id: str
    source_record_ref: str          # identifica el registro en la fuente (idempotencia)
    source_vehicle_id: str          # id del vehiculo en la fuente (o "placa-XXX")
    plate: str | None
    event_ts: datetime              # instante de captura en la fuente (UTC)
    lat: float | None
    lon: float | None
    speed_mps: float | None
    source_route_code: str | None   # p. ej. "041 I"
    source_trip_ref: str | None     # ejecucion del viaje (despacho)
    trip_start_ts: datetime | None  # inicio del despacho (UTC)
    boarded: int | None = None
    alighted: int | None = None
    quality_flags: tuple[str, ...] = field(default_factory=tuple)
    # Instante original cuando event_ts no es el de la fuente (en el replay, event_ts ya va en
    # reloj simulado y aqui queda el historico). None = igual a event_ts.
    original_event_ts: datetime | None = None

    @property
    def vehicle_key(self) -> str:
        return f"{self.source_id}:{self.source_vehicle_id}"

    @property
    def publicable(self) -> bool:
        return not (set(self.quality_flags) & QualityFlag.BLOQUEANTES)

    def con_bandera(self, bandera: str) -> TelemetryRecord:
        if bandera in self.quality_flags:
            return self
        return replace(self, quality_flags=self.quality_flags + (bandera,))

    # Serializacion JSON: zona de trabajo del replay y formato "secretaria_json" de telemetry.raw.
    def a_dict(self) -> dict:
        d = asdict(self)
        for k in ("event_ts", "trip_start_ts", "original_event_ts"):
            d[k] = d[k].isoformat() if d[k] else None
        d["quality_flags"] = list(self.quality_flags)
        return d

    @classmethod
    def de_dict(cls, d: dict) -> TelemetryRecord:
        d = dict(d)
        for k in ("event_ts", "trip_start_ts", "original_event_ts"):
            d[k] = datetime.fromisoformat(d[k]) if d.get(k) else None
        d["quality_flags"] = tuple(d.get("quality_flags") or ())
        return cls(**d)
