"""
Prueba de carga del receptor HTTP (resultados en docs/pruebas-ingesta.md). Solo biblioteca estandar.

Lazo cerrado: abre `conexiones` conexiones keep-alive y cada una envia un POST con `posiciones`
posiciones en mobi_json_v1 (con Idempotency-Key unica) y espera la respuesta antes del siguiente.
Descarta los primeros 3 s y mide `segundos`. Imprime una linea JSON: solicitudes/s, posiciones/s,
latencia p50/p95/p99 y codigos de respuesta.

La fuente debe ser mobi_json_v1 y tener un limite_por_minuto alto, o se medira el 429:

  python ingestion/scripts/carga_receptor.py <host> <puerto> <api key> <conexiones> <segundos> <posiciones>

Para no medir la red de Windows, correrlo en un contenedor de la red de Compose, p. ej.:

  docker run --rm --network mobi_backend_default -v %CD%/ingestion/scripts:/s:ro \
    --entrypoint python mobi-ingestion:local /s/carga_receptor.py ingestion-receiver 8081 <clave> 10 20 25
"""

from __future__ import annotations

import asyncio
import collections
import json
import sys
import time
import uuid

CALENTAR_S = 3.0


def cuerpo(n: int) -> bytes:
    ts = time.strftime("%Y-%m-%dT%H:%M:%S-05:00", time.gmtime(time.time() - 5 * 3600))
    posiciones = [{"vehicle_id": f"bus-{i % 500}", "timestamp": ts, "lat": 6.285937 + i * 1e-5,
                   "lon": -75.550006, "plate": "EQR887", "speed_mps": 5.0, "route_code": "041 I",
                   "trip_ref": "despacho-123"} for i in range(n)]
    return json.dumps({"positions": posiciones}).encode()


async def trabajador(host, puerto, clave, body, inicio, fin, latencias, codigos):
    lector, escritor = await asyncio.open_connection(host, puerto)
    while time.perf_counter() < fin:
        cabecera = (f"POST /telemetry/v1/positions HTTP/1.1\r\nHost: {host}\r\n"
                    f"Authorization: Bearer {clave}\r\nContent-Type: application/json\r\n"
                    f"Idempotency-Key: {uuid.uuid4().hex}\r\nContent-Length: {len(body)}\r\n\r\n")
        t0 = time.perf_counter()
        escritor.write(cabecera.encode() + body)
        await escritor.drain()
        cab = await lector.readuntil(b"\r\n\r\n")
        largo = next((int(l.split(b":")[1]) for l in cab.split(b"\r\n")
                      if l.lower().startswith(b"content-length:")), 0)
        await lector.readexactly(largo)
        if t0 >= inicio:
            latencias.append(time.perf_counter() - t0)
            codigos[int(cab.split(b" ", 2)[1])] += 1
    escritor.close()


async def medir(host, puerto, clave, conexiones, segundos, posiciones) -> dict:
    body = cuerpo(posiciones)
    latencias, codigos = [], collections.Counter()
    inicio = time.perf_counter() + CALENTAR_S
    await asyncio.gather(*(trabajador(host, puerto, clave, body, inicio, inicio + segundos,
                                      latencias, codigos) for _ in range(conexiones)))
    latencias.sort()

    def p(q):
        return round(latencias[min(len(latencias) - 1, int(q * len(latencias)))] * 1000, 1)

    return {"conexiones": conexiones, "posiciones_por_solicitud": posiciones, "bytes": len(body),
            "solicitudes": len(latencias), "req_s": round(len(latencias) / segundos, 1),
            "pos_s": round(codigos.get(202, 0) * posiciones / segundos, 1),
            "p50_ms": p(.5), "p95_ms": p(.95), "p99_ms": p(.99), "codigos": dict(codigos)}


if __name__ == "__main__":
    h, pu, k, c, s, n = sys.argv[1:7]
    print(json.dumps(asyncio.run(medir(h, int(pu), k, int(c), float(s), int(n)))))
