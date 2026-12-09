"""Reglas de calidad de la telemetria (sin dependencias de infraestructura)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from .telemetry import QualityFlag, TelemetryRecord


@dataclass(frozen=True)
class CajaValida:
    """Coordenadas aceptadas. Por defecto, el Valle de Aburra con margen."""

    lat_min: float = 6.0
    lat_max: float = 6.5
    lon_min: float = -75.8
    lon_max: float = -75.3

    def contiene(self, lat: float | None, lon: float | None) -> bool:
        return (lat is not None and lon is not None
                and self.lat_min <= lat <= self.lat_max and self.lon_min <= lon <= self.lon_max)


@dataclass
class ResultadoDepuracion:
    validos: list[TelemetryRecord] = field(default_factory=list)
    cuarentena: list[TelemetryRecord] = field(default_factory=list)
    duplicados: int = 0


def depurar(registros: Iterable[TelemetryRecord], caja: CajaValida) -> ResultadoDepuracion:
    """Marca coordenadas e instantes invalidos (a cuarentena) y descarta duplicados exactos.

    Duplicado exacto: mismo vehiculo, mismo despacho, mismo instante y misma posicion.
    """
    res = ResultadoDepuracion()
    vistos: set[tuple] = set()
    for r in registros:
        if r.event_ts is None:
            r = r.con_bandera(QualityFlag.INVALID_TS)
        if not caja.contiene(r.lat, r.lon):
            r = r.con_bandera(QualityFlag.INVALID_COORD)
        if not r.publicable:
            res.cuarentena.append(r)
            continue
        clave = (r.vehicle_key, r.source_trip_ref, r.event_ts, r.lat, r.lon)
        if clave in vistos:
            res.duplicados += 1
            continue
        vistos.add(clave)
        res.validos.append(r)
    return res


def marcar_fuera_de_orden(registros: list[TelemetryRecord],
                          ultimo_por_vehiculo: dict[str, datetime]
                          ) -> list[TelemetryRecord]:
    """Recorre en el orden de publicacion y marca OUT_OF_ORDER lo que es mas viejo que lo ya
    publicado del mismo vehiculo. Actualiza `ultimo_por_vehiculo` (se guarda en el checkpoint).
    Los registros marcados se publican igual: Monitoreo decide no sobrescribir con ellos.
    """
    salida = []
    for r in registros:
        ultimo = ultimo_por_vehiculo.get(r.vehicle_key)
        if ultimo is not None and r.event_ts < ultimo:
            r = r.con_bandera(QualityFlag.OUT_OF_ORDER)
        else:
            ultimo_por_vehiculo[r.vehicle_key] = r.event_ts
        salida.append(r)
    return salida
