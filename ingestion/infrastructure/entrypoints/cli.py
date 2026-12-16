"""
CLI de la ingesta (desde la raiz del backend). Salida: kafka | memoria | jsonl:<ruta>.

  python -m ingestion preparar   --config ingestion/config/replay_041.local.json
  python -m ingestion replay     --config ... [--cada 60] [--salida kafka]
        receptor de replay: un tick por minuto de reloj real hacia telemetry.raw
  python -m ingestion normalizar --config ingestion/config/normalizador.local.json [--salida kafka]
        consume telemetry.raw (KAFKA_BOOTSTRAP) y publica en telemetry.vehicle-position
  python -m ingestion tick       --config ... [--ahora 2026-12-09T07:30:00-05:00] [--salida ...]
  python -m ingestion simular    --config ... --desde 2026-12-09T06:00:00-05:00 \\
        --hasta 2026-12-09T07:00:00-05:00 [--cada 60] [--salida jsonl:out/eventos.jsonl]

`simular` ejecuta un tick cada `--cada` segundos de tiempo simulado sin esperar en tiempo real.
En `tick` y `simular`, `--normalizador <config>` pasa lo que el replay publicaria en
telemetry.raw por el normalizador (sin Kafka), y la salida recibe telemetry.vehicle-position y
telemetry.raw.rejected.
"""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
from datetime import datetime, timedelta, timezone

from .wiring import (PublicadorNormalizando, armar_normalizador, bucle_normalizar, bucle_replay,
                     cargar, cargar_normalizador, correr_preparar, correr_tick, publicador)


def _instante(texto: str | None) -> datetime | None:
    if not texto:
        return None
    dt = datetime.fromisoformat(texto)
    if dt.tzinfo is None:
        raise SystemExit(f"Incluya la zona horaria en {texto} (p. ej. -05:00)")
    return dt.astimezone(timezone.utc)


def _cerrar(pub) -> None:
    """Cierra el productor de Kafka con limite de tiempo (al salir, entrega lo pendiente)."""
    if hasattr(pub, "cerrar"):
        pub.cerrar()
        logging.info("productor cerrado")


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # En un contenedor el proceso es PID 1 e ignora SIGTERM por defecto: sin esto, `docker stop`
    # lo mata a los 10 s. Salir a mitad de un lote es seguro: no se confirmo y se relee.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    ap = argparse.ArgumentParser(prog="ingestion")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for nombre in ("preparar", "replay", "normalizar", "tick", "simular"):
        p = sub.add_parser(nombre)
        p.add_argument("--config", required=True)
        if nombre != "preparar":
            p.add_argument("--salida", default="memoria", help="kafka | memoria | jsonl:<ruta>")
        if nombre in ("tick", "simular"):
            p.add_argument("--normalizador", help="config del normalizador: normaliza sin Kafka")
        if nombre == "tick":
            p.add_argument("--ahora")
        if nombre in ("replay", "simular"):
            p.add_argument("--cada", type=int, default=60, help="segundos entre ticks")
        if nombre == "simular":
            p.add_argument("--desde", required=True)
            p.add_argument("--hasta", required=True)
    a = ap.parse_args(argv)

    if a.cmd == "normalizar":
        pub = publicador(a.salida, client_id="mobi-ingestion-normalizer")
        try:
            bucle_normalizar(cargar_normalizador(a.config), pub)
        finally:
            _cerrar(pub)
        return

    cfg = cargar(a.config)
    if a.cmd == "preparar":
        m = correr_preparar(cfg)
        print(json.dumps({k: v for k, v in m.items() if k != "particiones"}, ensure_ascii=False,
                         indent=2))
        print(f"Particiones: {len(m['particiones'])}")
        return

    pub = publicador(a.salida, client_id="mobi-ingestion-replay")
    if a.cmd == "replay":
        try:
            bucle_replay(cfg, pub, a.cada)
        finally:
            _cerrar(pub)
        return

    norm = None
    if a.normalizador:
        norm = PublicadorNormalizando(armar_normalizador(cargar_normalizador(a.normalizador)), pub)
        pub = norm

    if a.cmd == "tick":
        r = correr_tick(cfg, pub, _instante(a.ahora))
        if norm and norm.ultimo:
            r["normalizador"] = norm.ultimo.resumen()
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return

    t, fin = _instante(a.desde), _instante(a.hasta)
    total = ticks = rechazados = 0
    while t <= fin:
        if norm:
            norm.ultimo = None
        r = correr_tick(cfg, pub, t)
        total += r["publicados"]
        ticks += 1
        n = norm.ultimo.resumen() if norm and norm.ultimo else None
        rechazados += n["rechazados"] if n else 0
        if r["publicados"] or r.get("salto_por_atraso") or r.get("nueva_vuelta"):
            print(f"{t.isoformat(timespec='seconds')}  +{r['publicados']:4d}  "
                  f"veh {r.get('vehiculos', 0):3d}"
                  + (f"  sin_ruta {n['sin_ruta_gtfs']:3d}  rech {n['rechazados']:3d}" if n else "")
                  + f"{'  SALTO' if r['salto_por_atraso'] else ''}"
                  f"{'  NUEVA_VUELTA' if r['nueva_vuelta'] else ''}")
        t += timedelta(seconds=a.cada)
    print(f"Ticks: {ticks}, publicados en telemetry.raw: {total}"
          + (f", rechazados por el normalizador: {rechazados}" if norm else ""))


if __name__ == "__main__":
    main()
