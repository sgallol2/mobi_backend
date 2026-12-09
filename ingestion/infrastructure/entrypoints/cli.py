"""
CLI local: mismos casos de uso que la Lambda, con salida a Kafka, memoria o JSONL.

  (desde la raiz del backend)
  python -m ingestion preparar --config ingestion/config/replay_041.local.json
  python -m ingestion tick     --config ... [--ahora 2026-12-09T07:30:00-05:00] [--salida kafka]
  python -m ingestion simular  --config ... --desde 2026-12-09T06:00:00-05:00 \\
                                    --hasta 2026-12-09T07:00:00-05:00 [--cada 60] [--salida jsonl:out/eventos.jsonl]

`simular` emula EventBridge con un reloj ficticio: ejecuta un tick cada `--cada` segundos de
tiempo simulado sin esperar en tiempo real.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone

from .wiring import cargar, correr_preparar, correr_tick, publicador


def _instante(texto: str | None) -> datetime | None:
    if not texto:
        return None
    dt = datetime.fromisoformat(texto)
    if dt.tzinfo is None:
        raise SystemExit(f"Incluya la zona horaria en {texto} (p. ej. -05:00)")
    return dt.astimezone(timezone.utc)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ingestion")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for nombre in ("preparar", "tick", "simular"):
        p = sub.add_parser(nombre)
        p.add_argument("--config", required=True)
        if nombre != "preparar":
            p.add_argument("--salida", default="memoria", help="kafka | memoria | jsonl:<ruta>")
        if nombre == "tick":
            p.add_argument("--ahora")
        if nombre == "simular":
            p.add_argument("--desde", required=True)
            p.add_argument("--hasta", required=True)
            p.add_argument("--cada", type=int, default=60, help="segundos entre ticks")
    a = ap.parse_args(argv)
    cfg = cargar(a.config)

    if a.cmd == "preparar":
        m = correr_preparar(cfg)
        print(json.dumps({k: v for k, v in m.items() if k != "particiones"}, ensure_ascii=False,
                         indent=2))
        print(f"Particiones: {len(m['particiones'])}")
        return

    pub = publicador(a.salida)
    if a.cmd == "tick":
        print(json.dumps(correr_tick(cfg, pub, _instante(a.ahora)), ensure_ascii=False, indent=2))
        return

    t, fin = _instante(a.desde), _instante(a.hasta)
    total = ticks = 0
    while t <= fin:
        r = correr_tick(cfg, pub, t)
        total += r["publicados"]
        ticks += 1
        if r["publicados"] or r.get("salto_por_atraso") or r.get("nueva_vuelta"):
            print(f"{t.isoformat(timespec='seconds')}  +{r['publicados']:4d}  "
                  f"veh {r.get('vehiculos', 0):3d}  sin_ruta {r.get('sin_ruta_gtfs', 0):3d}"
                  f"{'  SALTO' if r['salto_por_atraso'] else ''}"
                  f"{'  NUEVA_VUELTA' if r['nueva_vuelta'] else ''}")
        t += timedelta(seconds=a.cada)
    print(f"Ticks: {ticks}, eventos publicados: {total}")


if __name__ == "__main__":
    main()
