"""
Configuracion (JSON) del receptor de replay y del normalizador. Las rutas pueden ser s3://... o
locales; las locales relativas se resuelven contra la carpeta del archivo de configuracion.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


def resolver_uri(base_dir: str, uri: str) -> str:
    if uri.startswith("s3://") or Path(uri).is_absolute():
        return uri
    return str((Path(base_dir) / uri).resolve())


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
    """Receptor de replay: agencia simulada que reproduce un historico hacia telemetry.raw."""

    source_id: str
    zona_horaria: str
    fuente: dict                     # tipo + ubicaciones de la fuente cruda
    trabajo_uri: str                 # zona de trabajo: particiones del replay y checkpoints
    replay: ConfigReplay
    topic: str = "telemetry.raw"     # salida directa a Kafka (sin receptor HTTP)
    rutas: tuple[str, ...] | None = None    # filtro de rutas de la fuente; None = todas
    base_dir: str = "."

    @property
    def zona(self) -> ZoneInfo:
        return ZoneInfo(self.zona_horaria)

    def resolver(self, uri: str) -> str:
        return resolver_uri(self.base_dir, uri)


def cargar_config(texto: str, base_dir: str = ".") -> Config:
    d = json.loads(texto)
    r = d["replay"]
    return Config(
        source_id=d["source_id"],
        zona_horaria=d.get("zona_horaria", "America/Bogota"),
        fuente=d["fuente"],
        trabajo_uri=d["trabajo_uri"],
        replay=ConfigReplay(
            run_id=r["run_id"],
            inicio_local=datetime.fromisoformat(r["inicio"]),
            fin_local=datetime.fromisoformat(r["fin"]),
            modo=r.get("modo", "alineado"),
            velocidad=float(r.get("velocidad", 1.0)),
            max_atraso=timedelta(minutes=float(r.get("max_atraso_min", 10))),
            repetir=bool(r.get("repetir", True)),
        ),
        topic=d.get("kafka", {}).get("topic", "telemetry.raw"),
        rutas=tuple(d["fuente"]["rutas"]) if d["fuente"].get("rutas") else None,
        base_dir=base_dir,
    )


@dataclass(frozen=True)
class ConfigNormalizador:
    gtfs_uri: str
    fuentes_uri: str                 # registro de fuentes (JSON)
    topic_entrada: str = "telemetry.raw"
    topic_salida: str = "telemetry.vehicle-position"
    topic_rechazos: str = "telemetry.raw.rejected"
    grupo: str = "ingestion-normalizer"
    base_dir: str = "."

    def resolver(self, uri: str) -> str:
        return resolver_uri(self.base_dir, uri)


def cargar_config_normalizador(texto: str, base_dir: str = ".") -> ConfigNormalizador:
    d = json.loads(texto)
    k = d.get("kafka", {})
    return ConfigNormalizador(
        gtfs_uri=d["gtfs_uri"],
        fuentes_uri=d["fuentes_uri"],
        topic_entrada=k.get("topic_entrada", "telemetry.raw"),
        topic_salida=k.get("topic_salida", "telemetry.vehicle-position"),
        topic_rechazos=k.get("topic_rechazos", "telemetry.raw.rejected"),
        grupo=k.get("grupo", "ingestion-normalizer"),
        base_dir=base_dir,
    )


@dataclass(frozen=True)
class ConfigReceptor:
    fuentes_uri: str                 # registro de fuentes (JSON)
    credenciales_uri: str            # hashes de las API keys (JSON)
    topic: str = "telemetry.raw"
    max_bytes: int = 1_048_576
    receiver_id: str = ""            # vacio: el nombre del host
    base_dir: str = "."

    def resolver(self, uri: str) -> str:
        return resolver_uri(self.base_dir, uri)


def cargar_config_receptor(texto: str, base_dir: str = ".") -> ConfigReceptor:
    d = json.loads(texto)
    return ConfigReceptor(
        fuentes_uri=d["fuentes_uri"],
        credenciales_uri=d["credenciales_uri"],
        topic=d.get("kafka", {}).get("topic", "telemetry.raw"),
        max_bytes=int(d.get("max_bytes", 1_048_576)),
        receiver_id=d.get("receiver_id", ""),
        base_dir=base_dir,
    )


TOPICS_LAGO = ("telemetry.raw", "telemetry.raw.rejected", "telemetry.vehicle-position")


@dataclass(frozen=True)
class ConfigLakeSink:
    lago_uri: str                    # raiz del lago: s3://bucket[/prefijo] o carpeta local
    topics: tuple[str, ...] = TOPICS_LAGO
    grupo: str = "lake-sink"
    cada_s: int = 120                # escribe al menos cada 2 minutos si hay mensajes
    max_mensajes: int = 50_000       # o antes, si se acumulan tantos
    zona_horaria: str = "America/Bogota"   # fecha local de las particiones (ingest_date, event_date)
    base_dir: str = "."

    def resolver(self, uri: str) -> str:
        return resolver_uri(self.base_dir, uri)


def cargar_config_lake_sink(texto: str, base_dir: str = ".") -> ConfigLakeSink:
    d = json.loads(texto)
    k = d.get("kafka", {})
    v = d.get("vaciado", {})
    topics = tuple(k.get("topics", TOPICS_LAGO))
    desconocidos = [t for t in topics if t not in TOPICS_LAGO]
    if desconocidos:
        raise ValueError(f"lake-sink no sabe escribir estos topics: {', '.join(desconocidos)}")
    return ConfigLakeSink(
        lago_uri=d["lago_uri"],
        topics=topics,
        grupo=k.get("grupo", "lake-sink"),
        cada_s=int(v.get("cada_s", 120)),
        max_mensajes=int(v.get("max_mensajes", 50_000)),
        zona_horaria=d.get("zona_horaria", "America/Bogota"),
        base_dir=base_dir,
    )


@dataclass(frozen=True)
class ConfigHistorico:
    source_id: str
    fuente: dict                     # tipo + ubicaciones de los CSV, como en el replay
    gtfs_uri: str
    fuentes_uri: str                 # registro de fuentes: regla de rutas y flota accesible
    lago_uri: str
    zona_horaria: str = "America/Bogota"
    base_dir: str = "."

    @property
    def zona(self) -> ZoneInfo:
        return ZoneInfo(self.zona_horaria)

    def resolver(self, uri: str) -> str:
        return resolver_uri(self.base_dir, uri)


def cargar_config_historico(texto: str, base_dir: str = ".") -> ConfigHistorico:
    return ConfigHistorico(**json.loads(texto), base_dir=base_dir)
