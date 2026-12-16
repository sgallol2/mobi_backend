"""
Registro de fuentes en un archivo JSON (etapa inicial; luego quizas una tabla de transport).

{
  "fuentes": [
    {"source_id": "secretaria_aranjuez", "formato": "secretaria_json",
     "receptor": "REPLAY", "zona_horaria": "America/Bogota",
     "gtfs_regla_codigo_ruta": "^([0-9]+)",
     "placas_accesibles": ["EQR887"],                      (opcional)
     "placas_accesibles_uri": "../data/raw/flota/placas_accesibles.csv",  (opcional, columna placa)
     "caja_valida": {"lat_min": 6.0, ...},                 (opcional)
     "activa": true}
  ]
}
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable

from ..application.ports import FuenteRegistrada
from ..domain.quality import CajaValida


class RegistroFuentesJson:
    def __init__(self, texto: str, leer: Callable[[str], bytes] | None = None):
        """`leer` recibe una uri (ya resuelta por quien lo construye) y devuelve sus bytes."""
        self._fuentes: dict[str, FuenteRegistrada] = {}
        for f in json.loads(texto)["fuentes"]:
            placas = set(f.get("placas_accesibles", []))
            if f.get("placas_accesibles_uri"):
                if leer is None:
                    raise ValueError("placas_accesibles_uri necesita un lector")
                filas = csv.DictReader(io.StringIO(
                    leer(f["placas_accesibles_uri"]).decode("utf-8-sig")))
                placas |= {r["placa"].strip() for r in filas if r.get("placa", "").strip()}
            self._fuentes[f["source_id"]] = FuenteRegistrada(
                source_id=f["source_id"],
                formato=f["formato"],
                zona_horaria=f.get("zona_horaria", "America/Bogota"),
                gtfs_regla_codigo_ruta=f.get("gtfs_regla_codigo_ruta", r"^(\S+)"),
                placas_accesibles=frozenset(placas),
                caja_valida=CajaValida(**f["caja_valida"]) if f.get("caja_valida") else CajaValida(),
                activa=bool(f.get("activa", True)),
            )

    def obtener(self, source_id: str) -> FuenteRegistrada | None:
        return self._fuentes.get(source_id)

    def todas(self) -> list[FuenteRegistrada]:
        return list(self._fuentes.values())
