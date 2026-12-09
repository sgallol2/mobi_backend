"""
Caso de uso: un tick de reproduccion (lo dispara EventBridge, p. ej. cada minuto).

1. Calcula hasta donde de la fuente se debe haber publicado "ahora" (reloj de replay).
2. Lee de la zona de trabajo los registros entre el checkpoint y ese punto.
3. Marca los fuera de orden, los mapea al GTFS y los publica en Kafka (clave = vehiculo).
4. Solo si la publicacion completa tuvo exito, avanza el checkpoint.

Si el tick falla despues de publicar parte del lote, el siguiente reintenta el mismo tramo
con los mismos event_id: Monitoreo los descarta como ya procesados (processed_event).
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone

from ..domain.quality import marcar_fuera_de_orden
from ..domain.replay_clock import RelojReplay, tramo_a_publicar
from ..domain.telemetry import QualityFlag
from .config import Config
from .ports import Almacen, CodificadorEventos, ContextoPublicacion, Publicador, ReferenciaGtfs
from .prepare import leer_particion, prefijo_replay, ruta_particion

UN_MICRO = timedelta(microseconds=1)


def _ruta_checkpoint(cfg: Config) -> str:
    return f"{prefijo_replay(cfg.source_id)}/corridas/{cfg.replay.run_id}/checkpoint.json"


def _reloj(cfg: Config, ahora: datetime, ckpt: dict | None) -> tuple[RelojReplay, bool]:
    """Devuelve el reloj y si la corrida (re)empieza en este tick."""
    zona = cfg.zona
    inicio = cfg.replay.inicio_local.replace(tzinfo=zona).astimezone(timezone.utc)
    fin = cfg.replay.fin_local.replace(tzinfo=zona).astimezone(timezone.utc)
    if cfg.replay.modo == "alineado":
        reloj = RelojReplay.alineado(inicio, fin, ahora, zona)
        if ckpt and ckpt["ancla_simulada"] != reloj.ancla_simulada.isoformat():
            if not cfg.replay.repetir:  # termino su dia y no se repite
                return RelojReplay(inicio, fin, datetime.fromisoformat(ckpt["ancla_simulada"])), False
            return reloj, True  # cambio el dia: la reproduccion empieza de nuevo
        return reloj, ckpt is None
    if cfg.replay.modo == "acelerado":
        if ckpt is None:
            return RelojReplay.acelerado(inicio, fin, ahora, cfg.replay.velocidad), True
        reloj = RelojReplay.acelerado(inicio, fin, datetime.fromisoformat(ckpt["ancla_simulada"]),
                                      cfg.replay.velocidad)
        termino = datetime.fromisoformat(ckpt["cursor_fuente"]) >= fin
        if termino and cfg.replay.repetir:
            return RelojReplay.acelerado(inicio, fin, ahora, cfg.replay.velocidad), True
        return reloj, False
    raise ValueError(f"Modo de replay desconocido: {cfg.replay.modo}")


def ejecutar_tick(cfg: Config, trabajo: Almacen, referencia: ReferenciaGtfs,
                  codificador: CodificadorEventos, publicador: Publicador,
                  ahora: datetime | None = None) -> dict:
    ahora = ahora or datetime.now(timezone.utc)
    if trabajo.leer(f"{prefijo_replay(cfg.source_id)}/manifest.json") is None:
        raise RuntimeError(f"La fuente {cfg.source_id} no esta preparada: ejecute 'preparar'")

    datos = trabajo.leer(_ruta_checkpoint(cfg))
    ckpt = json.loads(datos) if datos else None
    reloj, nueva = _reloj(cfg, ahora, ckpt)
    if nueva or ckpt is None:
        ckpt = {"run_id": cfg.replay.run_id, "vueltas": (ckpt or {}).get("vueltas", 0) + 1,
                "ancla_simulada": reloj.ancla_simulada.isoformat(),
                "cursor_fuente": (reloj.inicio_fuente - UN_MICRO).isoformat(),
                "ultimo_por_vehiculo": {}, "publicados_total": (ckpt or {}).get("publicados_total", 0),
                "ticks": (ckpt or {}).get("ticks", 0), "saltos": []}

    cursor = datetime.fromisoformat(ckpt["cursor_fuente"])
    objetivo = reloj.cursor_objetivo(ahora)
    desde, hasta, salto = tramo_a_publicar(cursor, objetivo, cfg.replay.max_atraso)
    resumen = {"run_id": cfg.replay.run_id, "ahora": ahora.isoformat(), "nueva_vuelta": nueva,
               "fuente_desde": desde.isoformat(), "fuente_hasta": hasta.isoformat(),
               "salto_por_atraso": salto, "publicados": 0}
    ckpt["ticks"] += 1

    if hasta > desde:
        registros = []
        hora = desde.replace(minute=0, second=0, microsecond=0)
        rutas_leidas = []
        while hora <= hasta:
            ruta = ruta_particion(cfg.source_id, hora, cfg.zona)
            if ruta not in rutas_leidas:
                rutas_leidas.append(ruta)
                registros += [r for r in leer_particion(trabajo.leer(ruta))
                              if desde < r.event_ts <= hasta
                              and (cfg.rutas is None or r.source_route_code in cfg.rutas)]
            hora += timedelta(hours=1)
        registros.sort(key=lambda r: (r.event_ts, r.vehicle_key, r.source_record_ref))

        ultimo = {k: datetime.fromisoformat(v) for k, v in ckpt["ultimo_por_vehiculo"].items()}
        registros = marcar_fuera_de_orden(registros, ultimo)

        ctx = ContextoPublicacion(
            source_mode="REPLAY", replay_run_id=cfg.replay.run_id,
            trace_id=f"{cfg.replay.run_id}:{ahora.isoformat(timespec='seconds')}",
            ingest_ts=ahora, reloj=reloj, zona_horaria=cfg.zona_horaria,
            gtfs_version=referencia.version, placas_accesibles=cfg.placas_accesibles)
        mensajes, sin_ruta = [], 0
        for r in registros:
            ruta_gtfs = referencia.resolver(r.source_route_code)
            sin_ruta += ruta_gtfs is None
            mensajes.append(codificador.codificar(r, ruta_gtfs, ctx))
        if mensajes:
            publicador.publicar(mensajes)  # si falla, el checkpoint no avanza

        ckpt["ultimo_por_vehiculo"] = {k: v.isoformat() for k, v in ultimo.items()}
        ckpt["publicados_total"] += len(mensajes)
        resumen.update(
            publicados=len(mensajes), vehiculos=len({r.vehicle_key for r in registros}),
            sin_ruta_gtfs=sin_ruta,
            banderas=dict(Counter(b for r in registros for b in r.quality_flags)),
            simulado_desde=reloj.a_simulado(desde).isoformat(),
            simulado_hasta=reloj.a_simulado(hasta).isoformat())
        if any(QualityFlag.OUT_OF_ORDER in r.quality_flags for r in registros):
            resumen["fuera_de_orden"] = sum(QualityFlag.OUT_OF_ORDER in r.quality_flags
                                            for r in registros)

    if salto:
        ckpt["saltos"] = (ckpt["saltos"] + [{"en": ahora.isoformat(), "de": cursor.isoformat(),
                                             "a": desde.isoformat()}])[-20:]
    ckpt["cursor_fuente"] = max(cursor, hasta).isoformat()
    ckpt["actualizado"] = ahora.isoformat()
    trabajo.escribir(_ruta_checkpoint(cfg), json.dumps(ckpt, indent=2).encode("utf-8"))
    resumen["publicados_total"] = ckpt["publicados_total"]
    return resumen
