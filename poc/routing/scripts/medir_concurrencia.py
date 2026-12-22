"""
T5: tiempo de respuesta de OTP con varias consultas en silla a la vez y memoria estable. Usa los 26
viajes de viajes/viajes-zona-piloto.csv contra un OTP ya levantado (docker-compose o el tunel a la EC2).

  py poc\\routing\\scripts\\medir_concurrencia.py --url http://localhost:8090
  py poc\\routing\\scripts\\medir_concurrencia.py --url http://127.0.0.1:18090 --simultaneas 1 2 4 8
"""

import argparse
import csv
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from evaluar_viajes import FECHA, ITINERARIOS, QUERY, VIAJES, ZONA, percentil


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", required=True)
    p.add_argument("--simultaneas", type=int, nargs="+", default=[1, 2, 4, 8])
    p.add_argument("--ventana", type=int, default=10, help="minutos")
    a = p.parse_args()
    a.url = a.url.rstrip("/").replace("//localhost", "//127.0.0.1")  # en Windows, localhost prueba IPv6 y suma 2 s con el tunel
    query = QUERY.read_text(encoding="utf-8")
    lugar = lambda la, lo: {"coordinate": {"latitude": float(la), "longitude": float(lo)}}
    viajes = list(csv.DictReader(VIAJES.open(encoding="utf-8")))

    def consultar(v: dict) -> tuple[float, bool]:
        variables = {"origen": lugar(v["origen_lat"], v["origen_lon"]), "destino": lugar(v["destino_lat"], v["destino_lon"]),
                     "salida": f"{FECHA}T{v['hora']}:00{ZONA}", "itinerarios": ITINERARIOS, "ventana": f"PT{a.ventana}M",
                     "preferencias": {"accessibility": {"wheelchair": {"enabled": True}}}}
        req = urllib.request.Request(a.url + "/otp/gtfs/v1", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"query": query, "variables": variables}).encode())
        inicio = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                bien = not json.load(r).get("errors")
        except (urllib.error.URLError, TimeoutError):
            bien = False
        return time.perf_counter() - inicio, bien

    consultar(viajes[0])  # calentamiento
    print("| Simultaneas | Mediana | p95 | Maximo | Errores | Consultas por s |\n|---|---|---|---|---|---|")
    for n in a.simultaneas:
        inicio = time.perf_counter()
        with ThreadPoolExecutor(n) as ex:
            res = list(ex.map(consultar, viajes))
        total, ts = time.perf_counter() - inicio, [t for t, _ in res]
        print(f"| {n} | {percentil(ts, .5):.2f} s | {percentil(ts, .95):.2f} s | {max(ts):.2f} s | "
              f"{sum(not b for _, b in res)} | {len(res) / total:.1f} |")


if __name__ == "__main__":
    main()
