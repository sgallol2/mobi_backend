"""Configuracion de una corrida de ingesta (JSON). Las rutas pueden ser s3://... o locales."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ..domain.quality import CajaValida


@dataclass(frozen=True)
class ConfigReplay:
    run_id: str
    inicio_local: datetime     # ventana del historico, hora local de la fuente
    fin_local: datetime
    modo: str = "alineado"     # alineado | acelerado
    velocidad: float = 1.0
    max_atraso: timedelta = timedelta(minutes=10)
    repetir: bool = True       # al terminar la ventana (o cambiar el dia) vuelve a empezar


@dataclass(frozen=True)
class Config:
    source_id: str
    zona_horaria: str
    fuente: dict                     # tipo + ubicaciones de la fuente cruda
    trabajo_uri: str                 # zona de trabajo: particiones del replay y checkpoints
    gtfs_uri: str
    gtfs_regla_codigo_ruta: str
    replay: ConfigReplay
    topic: str = "telemetry.vehicle-position"
    rutas: tuple[str, ...] | None = None    # filtro de rutas de la fuente; None = todas
    placas_accesibles: frozenset[str] = field(default_factory=frozenset)
    placas_accesibles_uri: str | None = None  # CSV con columna "placa" (se carga en wiring)
    caja_valida: CajaValida = CajaValida()
    base_dir: str = "."              # para resolver rutas locales relativas

    @property
    def zona(self) -> ZoneInfo:
        return ZoneInfo(self.zona_horaria)

    def resolver(self, uri: str) -> str:
        """Rutas locales relativas se resuelven contra la carpeta del archivo de configuracion."""
        if uri.startswith("s3://") or Path(uri).is_absolute():
            return uri
        return str((Path(self.base_dir) / uri).resolve())


def cargar_config(texto: str, base_dir: str = ".") -> Config:
    d = json.loads(texto)
    r = d["replay"]
    return Config(
        source_id=d["source_id"],
        zona_horaria=d.get("zona_horaria", "America/Bogota"),
        fuente=d["fuente"],
        trabajo_uri=d["trabajo_uri"],
        gtfs_uri=d["gtfs"]["uri"],
        gtfs_regla_codigo_ruta=d["gtfs"].get("regla_codigo_ruta", r"^(\S+)"),
        replay=ConfigReplay(
            run_id=r["run_id"],
            inicio_local=datetime.fromisoformat(r["inicio"]),
            fin_local=datetime.fromisoformat(r["fin"]),
            modo=r.get("modo", "alineado"),
            velocidad=float(r.get("velocidad", 1.0)),
            max_atraso=timedelta(minutes=float(r.get("max_atraso_min", 10))),
            repetir=bool(r.get("repetir", True)),
        ),
        topic=d.get("kafka", {}).get("topic", "telemetry.vehicle-position"),
        rutas=tuple(d["fuente"]["rutas"]) if d["fuente"].get("rutas") else None,
        placas_accesibles=frozenset(d.get("flota", {}).get("placas_accesibles", [])),
        placas_accesibles_uri=d.get("flota", {}).get("placas_accesibles_uri"),
        caja_valida=CajaValida(**d["caja_valida"]) if d.get("caja_valida") else CajaValida(),
        base_dir=base_dir,
    )
