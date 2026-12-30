"""
Caso de uso: compactar Trusted. Une los archivos pequenos de lake-sink en uno por dia y
source_mode, sin filas repetidas (mismo event_id).

    trusted/vehicle_position/event_date=.../source_mode=.../part-*.parquet  ->  .../compact.parquet

- Solo dias cerrados: en el de hoy lake-sink sigue escribiendo.
- Los originales se borran despues de releer el archivo unido. Si el proceso cae antes, por un
  momento hay filas repetidas y la siguiente corrida las quita; nunca faltan filas.
- Si llegan posiciones atrasadas a un dia ya compactado, la siguiente corrida las incorpora.
- HISTORICAL no se toca: ya es un archivo por dia y su carga lo reescribe con el mismo nombre.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from .ports import Almacen, CombinadorLago

ARCHIVO = "compact.parquet"
MODO_HISTORICO = "HISTORICAL"


def compactar(lago: Almacen, combinador: CombinadorLago, dataset: str, zona: ZoneInfo,
              simular: bool = False,
              reloj: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> list[dict]:
    """Devuelve un resumen por particion compactada. Con `simular` no escribe ni borra."""
    hoy = reloj().astimezone(zona).date()
    carpetas: dict[str, list[str]] = defaultdict(list)
    for ruta in lago.listar(f"{dataset}/"):
        if ruta.endswith(".parquet"):
            carpetas[ruta.rpartition("/")[0]].append(ruta)

    resumen = []
    for carpeta, rutas in sorted(carpetas.items()):
        particion = dict(p.split("=", 1) for p in carpeta[len(dataset) + 1:].split("/"))
        if (len(rutas) < 2 or particion["source_mode"] == MODO_HISTORICO
                or date.fromisoformat(particion["event_date"]) >= hoy):
            continue
        contenidos = [lago.leer(r) for r in rutas]
        if any(c is None for c in contenidos):
            raise RuntimeError(f"Un archivo de {carpeta} desaparecio mientras se compactaba")
        unido = combinador.combinar(contenidos)
        if not simular:
            destino = f"{carpeta}/{ARCHIVO}"
            lago.escribir(destino, unido.datos)
            if lago.leer(destino) != unido.datos:
                raise RuntimeError(f"{destino} no quedo bien escrito; se conservan los originales")
            for ruta in rutas:
                if ruta != destino:
                    lago.borrar(ruta)
        resumen.append({"particion": carpeta, "archivos": len(rutas),
                        "filas_leidas": unido.filas_leidas, "filas": unido.filas,
                        "bytes_antes": sum(map(len, contenidos)), "bytes": len(unido.datos)})
    return resumen
