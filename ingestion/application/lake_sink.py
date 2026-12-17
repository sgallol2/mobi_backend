"""
Caso de uso: lake-sink. Copia los topics de Kafka al lago en S3 (docs/eventos-kafka.md, seccion 5.7).

Es un consumidor mas, con su propio grupo: no le quita mensajes al normalizador ni a monitoring.
Acumula lo que lee y, cada `cada_s` segundos o `max_mensajes` mensajes, escribe un archivo por
dataset, particion del lago y particion de Kafka. Solo despues de escribir todo se confirma la
posicion en Kafka: si el proceso cae antes, se relee y se vuelve a escribir (al menos una vez).

    telemetry.raw              -> raw/telemetry/source_id=.../ingest_date=.../*.jsonl.gz
    telemetry.raw.rejected     -> raw/quarantine/source_id=.../ingest_date=.../*.jsonl.gz
    telemetry.vehicle-position -> trusted/vehicle_position/event_date=.../source_mode=.../*.parquet
    (no cumple el contrato)    -> raw/undecodable/topic=.../ingest_date=.../*.jsonl.gz

Nombre de archivo: part-<topic>-<particion>-<primer offset>-<ultimo offset>. Releer exactamente el
mismo tramo sobrescribe el mismo archivo; si el tramo releido se corta distinto quedan filas
repetidas, que la compactacion de Trusted a Refined elimina por event_id (o raw_id en Raw).
Nada se descarta: lo que no se puede leer queda en raw/undecodable.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .ports import Almacen, FilaLago, MensajeConsumido, SerializadorLago, TraductorLago


@dataclass
class _Grupo:
    topic: str
    particion: int
    primero: int
    ultimo: int
    filas: list[dict] = field(default_factory=list)


def _ruta(dataset: str, particiones: tuple[tuple[str, str], ...], g: _Grupo, ext: str) -> str:
    carpetas = "/".join(f"{k}={v}" for k, v in particiones)
    nombre = f"part-{g.topic}-{g.particion}-{g.primero:012d}-{g.ultimo:012d}.{ext}"
    return "/".join(p for p in (dataset, carpetas, nombre) if p)


class LakeSink:
    def __init__(self, lago: Almacen, traductor: TraductorLago, serializador: SerializadorLago,
                 cada: timedelta = timedelta(minutes=2), max_mensajes: int = 50_000,
                 reloj: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self._lago = lago
        self._traductor = traductor
        self._serializador = serializador
        self._cada = cada
        self._max = max_mensajes
        self._reloj = reloj
        self._grupos: dict[tuple, _Grupo] = {}
        self._pendientes = 0
        self._desde: datetime | None = None   # primer mensaje del bufer actual
        self._por_dataset: Counter = Counter()

    @property
    def pendientes(self) -> int:
        return self._pendientes

    def agregar(self, mensajes: list[MensajeConsumido]) -> None:
        for m in mensajes:
            try:
                f: FilaLago = self._traductor.traducir(m)
            except ValueError as e:
                f = self._traductor.no_decodificable(m, str(e)[:300])
            clave = (f.dataset, f.particiones, m.topic, m.particion)
            g = self._grupos.get(clave)
            if g is None:
                g = self._grupos[clave] = _Grupo(m.topic, m.particion, m.offset, m.offset)
            g.primero, g.ultimo = min(g.primero, m.offset), max(g.ultimo, m.offset)
            g.filas.append(f.fila)
            self._pendientes += 1
            self._por_dataset[f.dataset] += 1
        if self._pendientes and self._desde is None:
            self._desde = self._reloj()

    def debe_vaciar(self) -> bool:
        if not self._pendientes:
            return False
        return self._pendientes >= self._max or self._reloj() - self._desde >= self._cada

    def vaciar(self) -> dict:
        """Escribe un archivo por grupo. Si una escritura falla, lanza y el bufer se conserva:
        quien llama no debe confirmar la posicion en Kafka."""
        archivos = []
        for (dataset, particiones, _, _), g in sorted(self._grupos.items(),
                                                      key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], kv[0][3])):
            datos, ext = self._serializador.serializar(dataset, g.filas)
            ruta = _ruta(dataset, particiones, g, ext)
            self._lago.escribir(ruta, datos)
            archivos.append({"ruta": ruta, "filas": len(g.filas), "bytes": len(datos)})
        resumen = {"mensajes": self._pendientes, "archivos": len(archivos),
                   "por_dataset": dict(self._por_dataset), "detalle": archivos}
        self._grupos.clear()
        self._pendientes = 0
        self._desde = None
        self._por_dataset = Counter()
        return resumen
