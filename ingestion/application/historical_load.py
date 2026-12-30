"""
Caso de uso: cargar un historico (CSV) en Trusted, sin pasar por Kafka.

    trusted/vehicle_position/event_date=<fecha real>/source_mode=HISTORICAL/historico-<fuente>.parquet

Un archivo por dia, con las mismas columnas y reglas de calidad que lo que llega en vivo. Parte del
original y no del replay, que repite los mismos dias con otra fecha y otro event_id. Repetir la
carga reescribe los mismos archivos: no duplica.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from itertools import groupby

from ..domain.quality import CajaValida, depurar
from ..domain.telemetry import TelemetryRecord
from .ports import Almacen, FilaLago, FuenteTelemetria, SerializadorLago, TraductorHistorico


def _sin_repetidos(registros: list[TelemetryRecord]) -> Iterator[TelemetryRecord]:
    """Un registro por vehiculo e instante, que es la identidad del event_id."""
    vistos = set()
    for r in registros:
        clave = (r.vehicle_key, r.event_ts)
        if clave not in vistos:
            vistos.add(clave)
            yield r


def cargar_historico(fuente: FuenteTelemetria, source_id: str, caja: CajaValida,
                     traductor: TraductorHistorico, serializador: SerializadorLago,
                     lago: Almacen) -> dict:
    leidos = list(fuente.leer())
    depurados = depurar(leidos, caja)
    # En orden de instante, cada dia es un tramo seguido: se traduce y escribe un dia a la vez.
    validos = sorted(depurados.validos,
                     key=lambda r: (r.event_ts, r.vehicle_key, r.source_record_ref))

    archivos, banderas = [], Counter()

    def filas() -> Iterator[FilaLago]:
        for r in _sin_repetidos(validos):
            banderas.update(r.quality_flags)
            yield traductor.traducir(r)

    for (dataset, particiones), grupo in groupby(filas(), key=lambda f: (f.dataset, f.particiones)):
        datos, ext = serializador.serializar(dataset, [f.fila for f in grupo])
        carpetas = "/".join(f"{k}={v}" for k, v in particiones)
        ruta = f"{dataset}/{carpetas}/historico-{source_id}.{ext}"
        lago.escribir(ruta, datos)
        archivos.append({"ruta": ruta, "bytes": len(datos)})
    escritos = len({(r.vehicle_key, r.event_ts) for r in validos})
    return {
        "leidos": len(leidos), "escritos": escritos,
        "repetidos": depurados.duplicados + len(validos) - escritos,
        "invalidos": len(depurados.cuarentena),   # quedan solo en el CSV original
        "invalidos_por_motivo": dict(Counter(
            b for r in depurados.cuarentena for b in r.quality_flags)),
        "banderas": dict(banderas), "archivos": archivos}
