"""
Adaptador de entrada: CSV de la Secretaria de Movilidad (PASAJEROS + RECORRIDOS).

- PASAJEROS: un registro por evento de puerta con posicion (el "ping").
- RECORRIDOS: un registro por despacho (vuelta de un bus), con idvehiculo y hora de salida.
Se unen por `nombrearchivo` = NIT + placa + ddmmaaaa + hhmmss.

Formato de origen: separador ';', codificacion latin-1, decimales con coma, fechas en hora
local de Medellin. La salida es el modelo interno con instantes en UTC.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from ..domain.telemetry import QualityFlag, TelemetryRecord

NOMBRE_ARCHIVO = re.compile(r"^(\d+?)([A-Z]{3}\d{3})(\d{8})(\d{6})$")
KMH_A_MPS = 1 / 3.6


def _num(texto: str | None) -> float | None:
    if texto is None or not texto.strip():
        return None
    try:
        return float(texto.strip().replace(",", "."))
    except ValueError:
        return None


def _entero(texto: str | None) -> int | None:
    n = _num(texto)
    return int(n) if n is not None else None


def _local_a_utc(texto: str, formato: str, zona: ZoneInfo) -> datetime | None:
    try:
        return datetime.strptime(texto.strip(), formato).replace(tzinfo=zona).astimezone(timezone.utc)
    except (ValueError, AttributeError):
        return None


def _filas(datos: bytes) -> Iterable[dict]:
    lector = csv.DictReader(io.StringIO(datos.decode("latin-1")), delimiter=";")
    for fila in lector:
        yield {k.strip().lower(): (v or "") for k, v in fila.items() if k}


class FuenteSecretariaCsv:
    def __init__(self, pasajeros: bytes, recorridos: bytes, source_id: str, zona: ZoneInfo,
                 nombre_pasajeros: str = "", nombre_recorridos: str = ""):
        self._pasajeros = pasajeros
        self._recorridos = recorridos
        self._source_id = source_id
        self._zona = zona
        self._nombres = (nombre_pasajeros, nombre_recorridos)
        self.estadisticas: dict = {}

    def describir(self) -> dict:
        return {"tipo": "secretaria_csv", "pasajeros": self._nombres[0],
                "recorridos": self._nombres[1], **self.estadisticas}

    def _despachos(self):
        despachos, vehiculo_por_placa = {}, {}
        for f in _filas(self._recorridos):
            inicio = _local_a_utc(f.get("fechainiciodespacho", ""), "%m/%d/%Y %I:%M %p", self._zona)
            placa = f.get("placavehiculo", "").strip() or None
            idv = f.get("idvehiculo", "").strip() or None
            despachos[f.get("nombrearchivo", "").strip()] = {
                "idvehiculo": idv, "placa": placa, "inicio": inicio,
                "codigo_ruta": f.get("codigo_ruta", "").strip() or None}
            if placa and idv:
                vehiculo_por_placa[placa] = idv
        return despachos, vehiculo_por_placa

    def leer(self) -> Iterable[TelemetryRecord]:
        despachos, vehiculo_por_placa = self._despachos()
        n = sin_despacho = sin_vehiculo = 0
        for f in _filas(self._pasajeros):
            n += 1
            nombre = f.get("nombrearchivo", "").strip()
            m = NOMBRE_ARCHIVO.match(nombre)
            placa = m.group(2) if m else None
            desp = despachos.get(nombre)
            banderas = []

            if desp and desp["inicio"]:
                inicio_viaje = desp["inicio"]
            else:
                banderas.append(QualityFlag.NO_DISPATCH)
                sin_despacho += 1
                # Sin despacho: la hora de creacion del archivo aproxima la salida.
                inicio_viaje = (_local_a_utc(m.group(3) + m.group(4), "%d%m%Y%H%M%S", self._zona)
                                if m else None)

            idv = (desp or {}).get("idvehiculo") or vehiculo_por_placa.get(placa)
            if idv:
                source_vehicle_id = idv
            else:
                banderas.append(QualityFlag.UNKNOWN_VEHICLE)
                sin_vehiculo += 1
                source_vehicle_id = f"placa-{placa}" if placa else f"archivo-{nombre}"

            velocidad = _num(f.get("velocidad"))
            yield TelemetryRecord(
                source_id=self._source_id,
                source_record_ref=f"{nombre}#{f.get('consecutivo', '').strip()}",
                source_vehicle_id=source_vehicle_id,
                plate=placa,
                event_ts=_local_a_utc(f"{f.get('fecha', '')} {f.get('horaregistro', '')}",
                                      "%d/%m/%Y %H:%M:%S", self._zona),
                lat=_num(f.get("latitud")),
                lon=_num(f.get("longitud")),
                speed_mps=round(velocidad * KMH_A_MPS, 2) if velocidad is not None else None,
                source_route_code=f.get("rutaot", "").strip() or None,
                source_trip_ref=nombre or None,
                trip_start_ts=inicio_viaje,
                boarded=_entero(f.get("passuben")),
                alighted=_entero(f.get("pasbajan")),
                quality_flags=tuple(banderas),
            )
        self.estadisticas = {"registros": n, "sin_despacho": sin_despacho,
                             "sin_id_vehiculo": sin_vehiculo,
                             "despachos": len(despachos), "vehiculos": len(vehiculo_por_placa)}
