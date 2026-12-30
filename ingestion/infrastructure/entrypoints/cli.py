"""
CLI de la ingesta (desde la raiz del backend). Salida: kafka | memoria | jsonl:<ruta>, y en el
replay tambien http(s)://<receptor> (API key en INGESTION_API_KEY).

  python -m ingestion recibir    --config ingestion/config/receptor.local.json [--puerto 8081]
        receptor HTTP: POST /telemetry/v1/positions -> telemetry.raw (KAFKA_BOOTSTRAP)
  python -m ingestion crear-clave --source-id secretaria_aranjuez [--nombre "..."]
        API key nueva para una agencia: la clave va a la agencia; la entrada, al archivo de
        credenciales
  python -m ingestion preparar   --config ingestion/config/replay_041.local.json
  python -m ingestion replay     --config ... [--cada 60] [--salida http://localhost:8081]
        receptor de replay (agencia simulada): un tick por intervalo de reloj real
  python -m ingestion normalizar --config ingestion/config/normalizador.local.json [--salida kafka]
        consume telemetry.raw (KAFKA_BOOTSTRAP) y publica en telemetry.vehicle-position
  python -m ingestion lake-sink  --config ingestion/config/lake_sink.local.json [--cada 120]
        copia los topics de telemetria al lago (S3 Raw y Trusted, o una carpeta local)
  python -m ingestion historico  --config ingestion/config/historico.local.json [--lago s3://...]
        carga los CSV historicos en Trusted, un archivo por dia; se puede repetir
  python -m ingestion compactar  --config ingestion/config/lake_sink.local.json [--lago s3://...]
        [--simular]  une los archivos pequenos de Trusted en uno por dia (solo dias cerrados)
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
import dataclasses
import json
import logging
import signal
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..credentials import nueva_clave
from .wiring import (PublicadorNormalizando, armar_normalizador, armar_receptor, bucle_lake_sink,
                     bucle_normalizar, bucle_replay, cargar, cargar_lake_sink, cargar_normalizador,
                     cargar_historico_config, cargar_receptor, correr_compactar,
                     correr_historico, correr_preparar, correr_tick, publicador, publicador_receptor, salida_replay)


def _instante(texto: str | None) -> datetime | None:
    if not texto:
        return None
    dt = datetime.fromisoformat(texto)
    if dt.tzinfo is None:
        raise SystemExit(f"Incluya la zona horaria en {texto} (p. ej. -05:00)")
    return dt.astimezone(timezone.utc)


def _cerrar(pub) -> None:
    """Cierra el productor de Kafka con limite de tiempo (al salir, entrega lo pendiente)."""
    if pub is not None and hasattr(pub, "cerrar"):
        pub.cerrar()
        logging.info("productor cerrado")


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # En un contenedor el proceso es PID 1 e ignora SIGTERM por defecto: sin esto, `docker stop`
    # lo mata a los 10 s. Salir a mitad de un lote es seguro: no se confirmo y se relee.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    ap = argparse.ArgumentParser(prog="ingestion")
    sub = ap.add_subparsers(dest="cmd", required=True)
    clave = sub.add_parser("crear-clave")
    clave.add_argument("--source-id", required=True)
    clave.add_argument("--nombre", default="")
    lago = sub.add_parser("lake-sink")
    lago.add_argument("--config", required=True)
    lago.add_argument("--cada", type=int, help="segundos maximos entre escrituras (anula cada_s)")
    for nombre in ("historico", "compactar"):
        p = sub.add_parser(nombre)
        p.add_argument("--config", required=True)
        p.add_argument("--lago", help="raiz del lago: s3://bucket o carpeta (anula lago_uri)")
        if nombre == "compactar":
            p.add_argument("--simular", action="store_true", help="informa sin escribir ni borrar")
    for nombre in ("recibir", "preparar", "replay", "normalizar", "tick", "simular"):
        p = sub.add_parser(nombre)
        p.add_argument("--config", required=True)
        if nombre == "recibir":
            p.add_argument("--puerto", type=int, default=8081)
            p.add_argument("--salida", default="kafka", help="kafka | memoria | jsonl:<ruta>")
        elif nombre != "preparar":
            p.add_argument("--salida", default="memoria",
                           help="kafka | memoria | jsonl:<ruta> | http(s)://<receptor> (replay)")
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

    if a.cmd == "crear-clave":
        texto, sha = nueva_clave()
        print(f"Clave para la agencia (se muestra una sola vez):\n  {texto}\n")
        print("Entrada para el archivo de credenciales:")
        print(json.dumps({"source_id": a.source_id, "sha256": sha, "nombre": a.nombre,
                          "activa": True}, ensure_ascii=False))
        return

    if a.cmd == "lake-sink":
        cfg_lago = cargar_lake_sink(a.config)
        if a.cada:
            cfg_lago = dataclasses.replace(cfg_lago, cada_s=a.cada)
        bucle_lake_sink(cfg_lago)
        return

    if a.cmd in ("historico", "compactar"):
        cfg_lote = (cargar_historico_config if a.cmd == "historico" else cargar_lake_sink)(a.config)
        if a.lago:
            # Una carpeta es relativa a donde se ejecuta, no al archivo de configuracion.
            uri = a.lago if a.lago.startswith("s3://") else str(Path(a.lago).resolve())
            cfg_lote = dataclasses.replace(cfg_lote, lago_uri=uri)
        r = (correr_historico(cfg_lote) if a.cmd == "historico"
             else {"simulado": a.simular, "particiones": correr_compactar(cfg_lote, a.simular)})
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return

    if a.cmd == "recibir":
        import uvicorn

        from ..http_receiver import crear_app

        pub = publicador_receptor(a.salida)
        receptor, metricas = armar_receptor(cargar_receptor(a.config), pub)
        try:
            uvicorn.run(crear_app(receptor, metricas), host="0.0.0.0", port=a.puerto,
                        proxy_headers=True, log_level="info")
        finally:
            _cerrar(pub)
        return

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

    if a.cmd == "replay":
        salida = salida_replay(cfg, a.salida)
        try:
            bucle_replay(cfg, salida, a.cada)
        finally:
            _cerrar(getattr(salida, "publicador", None))
        return

    if a.salida.startswith(("http://", "https://")):
        if a.normalizador:
            raise SystemExit("--normalizador solo con salida directa (kafka, memoria o jsonl)")
        pub = salida_replay(cfg, a.salida)
    else:
        pub = publicador(a.salida, client_id="mobi-ingestion-replay")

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
