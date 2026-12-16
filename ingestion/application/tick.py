"""
Caso de uso: un tick del receptor de replay (agencia simulada; lo repite el proceso `replay`,
p. ej. cada minuto).

1. Calcula hasta donde de la fuente se debe haber publicado "ahora" (reloj de replay).
2. Lee de la zona de trabajo los registros entre el checkpoint y ese punto.
3. Corre sus instantes al reloj simulado (el original queda en original_event_ts) y publica cada
   registro como JSON en telemetry.raw (RawTelemetry REPLAY, clave = source_id).
4. Solo si Kafka confirmo el lote completo, avanza el checkpoint.

No valida, no empareja con el GTFS ni codifica GTFS-RT: eso lo hace el normalizador, igual que
con cualquier agencia. Si el tick falla despues de publicar parte del lote, el siguiente reintenta
el mismo tramo con los mismos raw_id e instantes, asi que el normalizador produce los mismos
event_id y Monitoreo descarta los repetidos (processed_event).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from ..domain.replay_clock import RelojReplay, tramo_a_publicar
from ..domain.telemetry import TelemetryRecord
from .config import Config
from .ports import Almacen, CodificadorRecepcion, Publicador, Recepcion, TipoReceptor
from .prepare import leer_particion, prefijo_replay, ruta_particion

UN_MICRO = timedelta(microseconds=1)
NS_RAW = uuid.UUID("6f1c2d8e-3b7a-4c5e-9a1f-0d2e4b6c8a10")
CONTENT_TYPE_JSON = "application/json"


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


def a_reloj_simulado(r: TelemetryRecord, reloj: RelojReplay) -> TelemetryRecord:
    """El registro tal como lo enviaria una agencia hoy: instantes en reloj simulado."""
    return replace(
        r, event_ts=reloj.a_simulado(r.event_ts),
        trip_start_ts=reloj.a_simulado(r.trip_start_ts) if r.trip_start_ts else None,
        original_event_ts=r.event_ts)


def recepcion_replay(cfg: Config, r: TelemetryRecord, reloj: RelojReplay,
                     ahora: datetime) -> Recepcion:
    simulado = a_reloj_simulado(r, reloj)
    return Recepcion(
        # Deterministico: un reintento del mismo tramo produce el mismo raw_id.
        raw_id=str(uuid.uuid5(NS_RAW, "|".join([
            cfg.replay.run_id, reloj.ancla_simulada.isoformat(), r.source_record_ref]))),
        source_id=cfg.source_id,
        receiver_type=TipoReceptor.REPLAY,
        receiver_id=f"replay:{cfg.replay.run_id}",
        received_at=ahora,
        content_type=CONTENT_TYPE_JSON,
        payload=json.dumps(simulado.a_dict(), ensure_ascii=False).encode("utf-8"),
        request_id=f"{cfg.replay.run_id}:{ahora.isoformat(timespec='seconds')}",
        attributes={"replay_run_id": cfg.replay.run_id, "formato": cfg.formato},
    )


def ejecutar_tick(cfg: Config, trabajo: Almacen, codificador: CodificadorRecepcion,
                  publicador: Publicador, ahora: datetime | None = None) -> dict:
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
                "publicados_total": (ckpt or {}).get("publicados_total", 0),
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

        mensajes = [codificador.codificar(recepcion_replay(cfg, r, reloj, ahora), cfg.topic)
                    for r in registros]
        if mensajes:
            publicador.publicar(mensajes)  # si falla, el checkpoint no avanza

        ckpt["publicados_total"] += len(mensajes)
        resumen.update(
            publicados=len(mensajes), vehiculos=len({r.vehicle_key for r in registros}),
            simulado_desde=reloj.a_simulado(desde).isoformat(),
            simulado_hasta=reloj.a_simulado(hasta).isoformat())

    if salto:
        ckpt["saltos"] = (ckpt["saltos"] + [{"en": ahora.isoformat(), "de": cursor.isoformat(),
                                             "a": desde.isoformat()}])[-20:]
    ckpt["cursor_fuente"] = max(cursor, hasta).isoformat()
    ckpt["actualizado"] = ahora.isoformat()
    trabajo.escribir(_ruta_checkpoint(cfg), json.dumps(ckpt, indent=2).encode("utf-8"))
    resumen["publicados_total"] = ckpt["publicados_total"]
    return resumen
