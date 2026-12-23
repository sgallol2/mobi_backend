"""
Prueba puntos intermedios (via) y exclusiones por solicitud contra un OTP ya levantado (docker-compose,
perfil routing), y simula una parada fuera de servicio en los viajes de la zona piloto.

Simulacion: se cierra, una por una, cada parada donde sube o baja el mejor itinerario con transporte de cada
viaje. Como OTP no excluye paradas, se aplica lo que propone docs/motor-rutas-gtfs.md, seccion 3:
  1. descartar los itinerarios que suben o bajan en la parada (pasar de largo es valido);
  2. si no queda ninguno con transporte, consultar otra vez excluyendo las rutas que usaban esa parada.

  py poc\\routing\\scripts\\evaluar_via_exclusion.py            # http://127.0.0.1:8090

Escribe resultados/via-exclusion.md. Sale con 1 si falla un caso de via o de exclusion que OTP dice admitir.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from evaluar_viajes import FECHA, RESULTADOS, ROUTING, VIAJES, ZONA, percentil

QUERY = ROUTING / "queries" / "via-exclusion.graphql"
ITINERARIOS = 10  # el diseno pide 8 a 10 para mostrar 3 a 5
PARALELO = 2
BERRIO = (6.25033, -75.56826)  # Parque Berrio, a pie de la linea A
URL = "http://127.0.0.1:8090"


def post(api: str, query: str, variables: dict | None = None) -> tuple[dict, float]:
    req = urllib.request.Request(f"{URL}/otp/{api}", json.dumps({"query": query, "variables": variables or {}}).encode(),
                                 {"Content-Type": "application/json"})
    inicio = time.perf_counter()
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r), time.perf_counter() - inicio


def lugar(lat, lon) -> dict:
    return {"location": {"coordinate": {"latitude": float(lat), "longitude": float(lon)}}}


def planificar(v: dict, silla: bool, via=None, excluir=None, itinerarios=ITINERARIOS, ventana=10) -> tuple[list[dict], float, str]:
    pref = {"accessibility": {"wheelchair": {"enabled": silla}}}
    if excluir:
        pref["transit"] = {"filters": [{"exclude": [excluir]}]}
    d, t = post("gtfs/v1", QUERY.read_text(encoding="utf-8"), {
        "origen": lugar(v["origen_lat"], v["origen_lon"]), "destino": lugar(v["destino_lat"], v["destino_lon"]),
        "salida": f"{FECHA}T{v['hora']}:00{ZONA}", "via": via, "preferencias": pref,
        "itinerarios": itinerarios, "ventana": f"PT{ventana}M"})
    if d.get("errors"):
        return [], t, d["errors"][0]["message"][:150]
    pc = d["data"]["planConnection"]
    return [e["node"] for e in pc["edges"]], t, ", ".join(x["code"] for x in pc["routingErrors"])


def tramos(it: dict) -> list[dict]:
    return [x for x in it["legs"] if x["route"]]


def usadas(it: dict) -> list[str]:
    """Paradas donde sube o baja, en orden."""
    return [x[p]["stop"]["gtfsId"] for x in tramos(it) for p in ("from", "to")]


def pasa(it: dict) -> set[str]:
    return set(usadas(it)) | {s["gtfsId"] for x in tramos(it) for s in x["intermediateStops"] or []}


def rutas(it: dict) -> set[str]:
    return {x["route"]["gtfsId"] for x in tramos(it)}


def hora(s: str) -> datetime:
    return datetime.fromisoformat(s)


def espera_en(it: dict, punto: tuple[float, float]) -> float:
    """Minutos libres entre llegar al punto y el siguiente vehiculo, sin contar la caminata. -1 si no pasa por alli.
    OTP no pone la espera en el punto sino en la parada donde se sigue el viaje."""
    minutos = lambda a, b: (hora(b["departure"]["scheduledTime"]) - hora(a["arrival"]["scheduledTime"])).total_seconds() / 60
    for n, x in enumerate(it["legs"]):
        if math.hypot((x["to"]["lat"] - punto[0]) * 110_600, (x["to"]["lon"] - punto[1]) * 110_700) < 5:
            camina = 0.0
            for y in it["legs"][n + 1:]:
                if y["route"]:
                    return minutos(x["to"], y["from"]) - camina
                camina -= minutos(y["to"], y["from"])
    return -1


def casos_via(viajes: dict) -> list[tuple]:
    visita = lambda *ids: {"visit": {"stopLocationIds": list(ids)}}
    todos = lambda f: lambda its: bool(its) and all(f(i) for i in its)
    def en_orden(it, *ids):
        u = usadas(it)
        return all(i in u for i in ids) and [u.index(i) for i in ids] == sorted(u.index(i) for i in ids)
    v = viajes["V25"]
    return [
        ("Subir o bajar en San Antonio A", v, [visita("metro:SAA")], todos(lambda i: "metro:SAA" in usadas(i))),
        ("Solo pasar por San Antonio A", v, [{"passThrough": {"stopLocationIds": ["metro:SAA"]}}], todos(lambda i: "metro:SAA" in pasa(i))),
        ("Hospital y luego San Antonio A", viajes["V07"], [visita("metro:HOS"), visita("metro:SAA")],
         todos(lambda i: en_orden(i, "metro:HOS", "metro:SAA"))),
        ("Parque Berrio por coordenada, 15 min de parada", v,
         [{"visit": {"coordinate": {"latitude": BERRIO[0], "longitude": BERRIO[1]}, "minimumWaitTime": "PT15M"}}],
         todos(lambda i: espera_en(i, BERRIO) >= 14.9)),
        ("Control: el mismo punto sin parada (debe esperar menos)", v,
         [{"visit": {"coordinate": {"latitude": BERRIO[0], "longitude": BERRIO[1]}}}],
         lambda its: bool(its) and 0 <= min(espera_en(i, BERRIO) for i in its) < 14.9),
    ]


TRANSMODEL = """query($from: Location!, $to: Location!, $t: DateTime!, $banned: InputBanned, $filters: [TripFilterInput!], $silla: Boolean) {
  trip(from: $from, to: $to, dateTime: $t, searchWindow: 10, numTripPatterns: 5, banned: $banned, filters: $filters, wheelchairAccessible: $silla) {
    tripPatterns { legs { line { id } serviceJourney { id } fromPlace { quay { id } } toPlace { quay { id } } } } } }"""


def transmodel(v: dict, **extra) -> list[dict]:
    p = lambda a: {"coordinates": {"latitude": float(v[a + "_lat"]), "longitude": float(v[a + "_lon"])}}
    d, _ = post("transmodel/v3", TRANSMODEL, {"from": p("origen"), "to": p("destino"), "t": f"{FECHA}T{v['hora']}:00{ZONA}", **extra})
    if d.get("errors"):
        raise SystemExit(d["errors"][0]["message"])
    return [[x for x in t["legs"] if x["line"]] for t in d["data"]["trip"]["tripPatterns"]]


def casos_exclusion(v: dict) -> list[tuple[str, str, bool, bool]]:
    """(que se excluye, API, se cumple, OTP dice admitirlo)"""
    base = [i for i in planificar(v, False)[0] if tramos(i)]
    t0 = tramos(base[0])[0]
    r, ag = t0["route"]["gtfsId"], t0["route"]["agency"]["gtfsId"]
    sale = []
    its, _, err = planificar(v, False, excluir={"routes": [r]})
    sale.append((f"Ruta `{r}`", "GTFS", not err.startswith("Val") and all(r not in rutas(i) for i in its), True))
    its, _, _ = planificar(v, False, excluir={"agencies": [ag]})
    sale.append((f"Agencia `{ag}`", "GTFS", all(x["route"]["agency"]["gtfsId"] != ag for i in its for x in tramos(i)), True))
    tb = [t for t in transmodel(v) if t]
    viaje, parada = tb[0][0]["serviceJourney"]["id"], tb[0][0]["fromPlace"]["quay"]["id"]
    sin = transmodel(v, banned={"serviceJourneys": [viaje]})
    sale.append(("Un viaje concreto (`banned.serviceJourneys`)", "Transmodel", any(sin) and all(x["serviceJourney"]["id"] != viaje for t in sin for x in t), True))
    for campo in ("quays", "quaysHard"):
        sin = transmodel(v, banned={campo: [parada]})
        sale.append((f"Parada `{parada}` (`banned.{campo}`)", "Transmodel",
                     all(parada not in (x["fromPlace"]["quay"]["id"], x["toPlace"]["quay"]["id"]) for t in sin for x in t), False))
    return sale


def simular(v: dict, silla: bool) -> list[dict]:
    its, t1, _ = planificar(v, silla)
    con = [i for i in its if tramos(i)]
    if not con:
        return []
    mejor = min(con, key=lambda i: hora(i["end"]))
    sale = []
    for parada in dict.fromkeys(usadas(mejor)):
        quedan = [i for i in con if parada not in usadas(i)]
        caso = {"viaje": v["id"], "parada": parada, "t2": None}
        if quedan:
            caso["como"] = "alternativas"
        else:
            malas = {x["route"]["gtfsId"] for i in con for x in tramos(i) if parada in (x["from"]["stop"]["gtfsId"], x["to"]["stop"]["gtfsId"])}
            nuevos, caso["t2"], _ = planificar(v, silla, excluir={"routes": sorted(malas)})
            quedan = [i for i in nuevos if tramos(i) and parada not in usadas(i)]
            caso["como"] = "segunda" if quedan else "sin transporte"
            if not quedan:
                nuevos, _, _ = planificar(v, silla, excluir={"routes": sorted(malas)}, ventana=60)
                caso["amplia"] = any(tramos(i) and parada not in usadas(i) for i in nuevos)
            caso["rutas"] = sorted(malas)
        if quedan:
            caso["extra"] = (min(hora(i["end"]) for i in quedan) - hora(mejor["end"])).total_seconds() / 60
        sale.append(caso)
    return sale


def main() -> None:
    global URL
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default=URL)
    URL = p.parse_args().url.rstrip("/").replace("//localhost", "//127.0.0.1")
    viajes = {v["id"]: v for v in csv.DictReader(VIAJES.open(encoding="utf-8"))}
    planificar(viajes["V25"], True)  # calentamiento

    L = ["# Puntos intermedios y exclusiones en OTP 2.8.1", "",
         f"Generado por `scripts/evaluar_via_exclusion.py`. Fecha de consulta {FECHA}, grafo de `infra/otp/grafo.json`.", "",
         "## Puntos intermedios (`via`)", "", "| Caso | Sin silla | En silla |", "|---|---|---|"]
    falla = False
    for nombre, v, via, regla in casos_via(viajes):
        celdas = []
        for silla in (False, True):
            its, t, err = planificar(v, silla, via=via, itinerarios=5)
            ok = regla(its)
            falla |= not ok
            celdas.append(f"{'OK' if ok else 'FALLA'}, {len(its)} itinerarios, {t:.1f} s" + (f" ({err})" if err else ""))
        L.append(f"| {nombre} ({v['id']}) | {celdas[0]} | {celdas[1]} |")
    L += ["", "## Exclusiones por solicitud", "", "| Que se excluye | API | OTP dice admitirlo | Se cumple |", "|---|---|---|---|"]
    for que, api, ok, admite in casos_exclusion(viajes["V25"]):
        falla |= admite and not ok
        L.append(f"| {que} | {api} | {'si' if admite else 'no'} | {'si' if ok else '**no**'} |")
    L += ["", "## Parada fuera de servicio", "",
          "| | Casos | Resuelto con las alternativas ya pedidas | Resuelto con la segunda consulta | Sin transporte | Minutos extra (mediana / p95) | p95 segunda consulta |",
          "|---|---|---|---|---|---|---|"]
    detalle = []
    for silla in (False, True):
        with ThreadPoolExecutor(PARALELO) as ex:
            casos = [c for cs in ex.map(lambda v: simular(v, silla), viajes.values()) for c in cs]
        n, k = len(casos), Counter(c["como"] for c in casos)
        ex_, t2 = [c["extra"] for c in casos if "extra" in c], [c["t2"] for c in casos if c["t2"] is not None]
        L.append(f"| {'En silla' if silla else 'Sin silla'} | {n} | {k['alternativas']} | {k['segunda']} | {k['sin transporte']} | "
                 f"{percentil(ex_, .5):.0f} / {percentil(ex_, .95):.0f} | {percentil(t2, .95):.1f} s |")
        detalle += [f"| {c['viaje']} | {'si' if silla else 'no'} | `{c['parada']}` | {', '.join(c['rutas'])} | {'si' if c['amplia'] else 'no'} |" for c in casos if c["como"] == "sin transporte"]
    L += ["", "Cuenta como resuelto cualquier itinerario con transporte que no suba ni baje en la parada, aunque sea mucho mas",
          "largo: mide si hay salida, no si es comoda. Subir y bajar en paradas distintas de una misma estacion son casos aparte."]
    L += ["", "Casos sin transporte tras excluir las rutas:", "", "| Viaje | Silla | Parada cerrada | Rutas excluidas | Aparece con ventana de 60 min |", "|---|---|---|---|---|", *detalle, ""]
    (RESULTADOS / "via-exclusion.md").write_text("\n".join(L), encoding="utf-8", newline="\n")
    print("\n".join(L[:L.index("Casos sin transporte tras excluir las rutas:")]))
    print(f"{len(detalle)} casos sin transporte; informe en resultados/via-exclusion.md")
    sys.exit(falla)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
