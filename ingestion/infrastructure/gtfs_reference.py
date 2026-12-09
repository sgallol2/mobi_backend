"""
Adaptador: catalogo del GTFS estatico a partir del gtfs.zip que exporta Gestion de la Red.

Empareja el codigo de ruta de la fuente con una ruta del GTFS por `route_short_name`, usando
una expresion regular configurable (p. ej. "^(\\d+)" convierte "041 I" en "041"). Si la ruta
tiene un unico viaje modelo (caso de frecuencias), lo devuelve como trip_id.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile

from ..application.ports import RutaGtfs


def _tabla(z: zipfile.ZipFile, nombre: str) -> list[dict]:
    if nombre not in z.namelist():
        return []
    return list(csv.DictReader(io.StringIO(z.read(nombre).decode("utf-8-sig"))))


class ReferenciaGtfsZip:
    def __init__(self, datos_zip: bytes, regla_codigo_ruta: str):
        self._regla = re.compile(regla_codigo_ruta)
        with zipfile.ZipFile(io.BytesIO(datos_zip)) as z:
            info = _tabla(z, "feed_info.txt")
            self.version = info[0].get("feed_version", "") if info else ""
            rutas = _tabla(z, "routes.txt")
            viajes = _tabla(z, "trips.txt")
        self._por_nombre: dict[str, RutaGtfs] = {}
        for r in rutas:
            propios = [v for v in viajes if v["route_id"] == r["route_id"]]
            unico = propios[0] if len(propios) == 1 else None
            direccion = unico.get("direction_id") if unico else None
            self._por_nombre[r.get("route_short_name", "").strip()] = RutaGtfs(
                route_id=r["route_id"],
                trip_id=unico["trip_id"] if unico else None,
                direction_id=int(direccion) if direccion not in (None, "") else None,
            )

    def resolver(self, codigo_ruta_fuente: str | None) -> RutaGtfs | None:
        if not codigo_ruta_fuente:
            return None
        m = self._regla.match(codigo_ruta_fuente.strip())
        return self._por_nombre.get(m.group(1)) if m else None
