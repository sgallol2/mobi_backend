"""
Estado en memoria del receptor HTTP: limite de solicitudes, Idempotency-Key y metricas.

Es por instancia: con una sola instancia (opcion A) basta. Con varias (opcion C) el limite pasa
al ALB o WAF y las Idempotency-Key a un almacen compartido (p. ej. Redis); un duplicado que se
escape igual se descarta mas adelante por event_id.
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict, defaultdict
from datetime import datetime


class LimitadorCubeta:
    """Cubeta de fichas por fuente: hasta `por_minuto` solicitudes seguidas, recarga continua."""

    def __init__(self, reloj=time.monotonic):
        self._reloj = reloj
        self._cubetas: dict[str, tuple[float, float]] = {}   # fuente -> (fichas, instante)
        self._lock = threading.Lock()

    def esperar(self, source_id: str, por_minuto: int) -> int:
        tasa = por_minuto / 60.0
        with self._lock:
            ahora = self._reloj()
            fichas, antes = self._cubetas.get(source_id, (float(por_minuto), ahora))
            fichas = min(float(por_minuto), fichas + (ahora - antes) * tasa)
            if fichas >= 1:
                self._cubetas[source_id] = (fichas - 1, ahora)
                return 0
            self._cubetas[source_id] = (fichas, ahora)
            return max(1, math.ceil((1 - fichas) / tasa))


class IdempotenciaMemoria:
    """Idempotency-Key recientes (por defecto 24 h, a lo sumo 100.000)."""

    def __init__(self, ttl_s: float = 24 * 3600, maximo: int = 100_000, reloj=time.monotonic):
        self._ttl = ttl_s
        self._maximo = maximo
        self._reloj = reloj
        self._claves: OrderedDict[tuple[str, str], tuple[str, float]] = OrderedDict()
        self._lock = threading.Lock()

    def buscar(self, source_id: str, clave: str) -> str | None:
        with self._lock:
            v = self._claves.get((source_id, clave))
            if v is None:
                return None
            raw_id, instante = v
            if self._reloj() - instante > self._ttl:
                del self._claves[(source_id, clave)]
                return None
            return raw_id

    def guardar(self, source_id: str, clave: str, raw_id: str) -> None:
        with self._lock:
            self._claves[(source_id, clave)] = (raw_id, self._reloj())
            self._claves.move_to_end((source_id, clave))
            while len(self._claves) > self._maximo:
                self._claves.popitem(last=False)


class MetricasMemoria:
    """Por fuente: solicitudes por codigo de respuesta y ultima recepcion aceptada."""

    def __init__(self):
        self._conteos: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        self._ultima: dict[str, str] = {}
        self._lock = threading.Lock()

    def registrar(self, source_id: str, resultado: str, instante: datetime) -> None:
        with self._lock:
            self._conteos[source_id][resultado] += 1
            if resultado == "202":
                self._ultima[source_id] = instante.isoformat()

    def resumen(self) -> dict:
        with self._lock:
            return {f: {"responses": dict(c),
                        "accepted": c.get("202", 0),
                        "rejected": sum(v for k, v in c.items() if k != "202"),
                        "last_accepted_at": self._ultima.get(f)}
                    for f, c in self._conteos.items()}
