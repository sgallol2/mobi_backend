"""
Evalua el grupo 2 de la PoC (T14, cobertura de T11 y p95 de OTP) con los viajes de
viajes/viajes-zona-piloto.csv y el criterio de viajes/README.md.

Por cada viaje consulta:
  - OTP local (perfil 'local': OSM, DEM, Metro y alimentadoras), sin y con silla de ruedas, y
    mide el tiempo de respuesta;
  - Google Routes API (computeRoutes, TRANSIT, con alternativas). La clave sale de
    GOOGLE_ROUTES_API_KEY o de mobi_backend/.env. De Google solo se versiona si cubre el
    viaje: sus terminos no permiten guardar lineas ni duraciones.

Luego aplica los niveles 1 y 2 del criterio (plausibilidad y consenso) y deja la planilla del nivel
3 (revision humana) con los viajes sin consenso y 5 con consenso elegidos al azar (semilla fija).

Salidas:
  resultados/viajes.md                 resumen por viaje y cobertura por motor (versionado)
  resultados/revision-viajes.csv       planilla de revision humana (local, ignorada por git; tiene
                                       contenido de Google: borrarla al terminar la revision)
  resultados/crudo/viajes-otp.json     respuestas de OTP (no versionado)
  resultados/viajes-<perfil>-<variante>.md  con otro perfil o variante

Uso (desde mobi_backend; Docker iniciado; la primera vez construye el grafo, ~4 min):
  py poc\\routing\\scripts\\evaluar_viajes.py
  py poc\\routing\\scripts\\evaluar_viajes.py --sin-google
  py poc\\routing\\scripts\\evaluar_viajes.py --variante costos --sin-google
  py poc\\routing\\scripts\\evaluar_viajes.py --perfil local-integrados
  py poc\\routing\\scripts\\evaluar_viajes.py --perfil local-colectivos --variante costos --ventana 5 --sin-google

--ventana limita el rango de horas de salida que explora OTP (searchWindow, en minutos); sin ella lo
elige OTP.

--reintento repite con una ventana mas amplia (en minutos) solo los viajes que en la primera consulta no
tienen ningun itinerario dentro de los limites de caminata y transbordos, como haria el backend. El tiempo
del viaje es la suma de las dos consultas.

Con otro perfil, una variante distinta de base, una ventana u otra --fecha las salidas llevan su nombre (viajes-costos.md,
viajes-integrados.md, crudo/viajes-otp-costos.json...) y no se reescribe la planilla de revision.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[3]
ROUTING = REPO_DIR / "poc" / "routing"
VIAJES = ROUTING / "viajes" / "viajes-zona-piloto.csv"
QUERY = ROUTING / "queries" / "viajes-plan.graphql"
RESULTADOS = ROUTING / "resultados"
OTP_LOCAL = REPO_DIR / "ingestion" / "tools" / "routing_data" / "otp_local.py"
VERSIONS_JSON = REPO_DIR / "infra" / "otp" / "versions.json"
PERFIL = "local"
PUERTO = 8091
BASE = f"http://localhost:{PUERTO}"
DIAS = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo")
FECHA = "2027-01-13"  # miercoles laboral fuera de la temporada navidena; igual para OTP y Google
ZONA = "-05:00"
ITINERARIOS = 5
ITINERARIOS_REINTENTO = 50  # con 5, OTP recorta la ventana amplia a las primeras salidas y no llega a las poco frecuentes
TIEMPO_MAX_S = 60  # una consulta que tarda mas cuenta como sin respuesta (20 veces la meta de 3 s)
TIEMPO_AGOTADO = "TIEMPO_AGOTADO"
GOOGLE_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
GOOGLE_CAMPOS = ",".join([
    "routes.duration", "routes.legs.steps.travelMode", "routes.legs.steps.distanceMeters",
    "routes.legs.steps.transitDetails.transitLine.nameShort", "routes.legs.steps.transitDetails.transitLine.name",
    "routes.legs.steps.transitDetails.transitLine.vehicle.type",
])

# Criterio (viajes/README.md), fijado antes de correr
CAMINATA_MAX_M = 1500
TRANSBORDOS_MAX = 3
DURACION_MAX_FACTOR = 2.0
CONSENSO_DIFERENCIA_MAX = 0.25
CONTROLES_CONSENSO = 5
SEMILLA = 14

# Lineas troncales (Metro, Metrocable, tranvia): las que se comparan para el consenso
TRONCALES_OTP = {"LA": "A", "LB": "B", "TA": "T-A", "LH": "H", "LJ": "J", "LK": "K", "LL": "L", "LM": "M", "LP": "P"}
TRONCALES = set(TRONCALES_OTP.values())
VEHICULOS_TRONCALES = {"SUBWAY", "HEAVY_RAIL", "METRO_RAIL", "RAIL", "COMMUTER_TRAIN", "TRAM", "MONORAIL",
                       "CABLE_CAR", "GONDOLA_LIFT", "FUNICULAR", "LIGHT_RAIL"}


# ---------------------------------------------------------------- OTP

def otp_local(*args: str) -> None:
    r = subprocess.run([sys.executable, str(OTP_LOCAL), *args], cwd=REPO_DIR)
    if r.returncode != 0:
        raise SystemExit(f"otp_local.py {' '.join(args)} fallo (codigo {r.returncode})")


def post_otp(query: str, variables: dict) -> tuple[dict, float]:
    cuerpo = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(f"{BASE}/otp/gtfs/v1", data=cuerpo,
                                 headers={"Content-Type": "application/json"})
    inicio = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=TIEMPO_MAX_S) as r:
            datos = json.load(r)
    except urllib.error.HTTPError as e:
        datos = json.load(e)
    except TimeoutError:
        datos = {"data": {"planConnection": {"routingErrors": [{"code": TIEMPO_AGOTADO}], "edges": []}}}
    return datos, time.perf_counter() - inicio


def linea_otp(leg: dict) -> str:
    gid = leg["route"]["gtfsId"]
    feed, rid = gid.split(":", 1)
    if feed == "metro" and rid in TRONCALES_OTP:
        return TRONCALES_OTP[rid]
    if feed == "metro":
        return f"Metroplus {leg['route']['shortName']}"
    return f"bus {leg['route']['shortName']}"


def resumir_otp(plan: dict) -> list[dict]:
    its = []
    for e in plan["edges"]:
        legs = e["node"]["legs"]
        tp = [l for l in legs if l["transitLeg"]]
        inicio, fin = (datetime.fromisoformat(e["node"][k]) for k in ("start", "end"))
        its.append({"lineas": [linea_otp(l) for l in tp],
                    "duracion_min": round((fin - inicio).total_seconds() / 60),
                    "caminata_m": round(sum(l["distance"] for l in legs if l["mode"] == "WALK"))})
    return its


# ---------------------------------------------------------------- Google

def leer_clave() -> str | None:
    clave = os.environ.get("GOOGLE_ROUTES_API_KEY")
    if clave:
        return clave.strip()
    env = REPO_DIR / ".env"
    if env.exists():
        for linea in env.read_text(encoding="utf-8").splitlines():
            if linea.strip().startswith("GOOGLE_ROUTES_API_KEY="):
                return linea.split("=", 1)[1].strip().strip('"')
    return None


def linea_google(td: dict) -> str:
    linea = td.get("transitLine", {})
    corto, nombre = linea.get("nameShort") or "", linea.get("name") or ""
    tipo = (linea.get("vehicle") or {}).get("type", "")
    if tipo == "TRAM":
        return "T-A"  # unico tranvia de Medellin (Ayacucho); Google lo llama "T"
    if tipo in VEHICULOS_TRONCALES:
        for texto in (corto, nombre):
            m = re.search(r"\b(T-A|[ABHJKLMP])\b", texto.upper().replace("LÍNEA", "LINEA"))
            if m:
                return m.group(1)
        return f"{tipo.lower()} {corto or nombre}"
    if "metropl" in nombre.lower():
        return f"Metroplus {corto}"
    return f"bus {corto or nombre}"


def consultar_google(clave: str, v: dict, salida: str) -> tuple[list[dict], str | None]:
    cuerpo = {
        "origin": {"location": {"latLng": {"latitude": float(v["origen_lat"]), "longitude": float(v["origen_lon"])}}},
        "destination": {"location": {"latLng": {"latitude": float(v["destino_lat"]), "longitude": float(v["destino_lon"])}}},
        "travelMode": "TRANSIT", "departureTime": salida, "computeAlternativeRoutes": True, "languageCode": "es",
    }
    req = urllib.request.Request(GOOGLE_URL, data=json.dumps(cuerpo).encode(), method="POST", headers={
        "Content-Type": "application/json", "X-Goog-Api-Key": clave, "X-Goog-FieldMask": GOOGLE_CAMPOS})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            datos = json.load(r)
    except urllib.error.HTTPError as e:
        err = json.load(e).get("error", {})
        return [], f"HTTP {e.code} {err.get('status')}: {err.get('message', '')[:120]}"
    its = []
    for ruta in datos.get("routes", []):
        pasos = [s for leg in ruta.get("legs", []) for s in leg.get("steps", [])]
        its.append({"lineas": [linea_google(s.get("transitDetails", {})) for s in pasos if s.get("travelMode") == "TRANSIT"],
                    "duracion_min": round(int(ruta["duration"].rstrip("s")) / 60),
                    "caminata_m": round(sum(s.get("distanceMeters", 0) for s in pasos if s.get("travelMode") == "WALK"))})
    return its, None


# ---------------------------------------------------------------- criterio

def transporte_opcional(v: dict) -> bool:
    return "o a pie" in v["esperado"]


def basicos(it: dict, v: dict) -> bool:
    """Plausibilidad sin comparar motores."""
    return ((bool(it["lineas"]) or transporte_opcional(v)) and it["caminata_m"] <= CAMINATA_MAX_M
            and len(it["lineas"]) - 1 <= TRANSBORDOS_MAX)


def plausibles(its: list[dict], v: dict, otros: list[dict]) -> list[dict]:
    ref = min((o["duracion_min"] for o in otros if basicos(o, v)), default=None)
    return [it for it in its if basicos(it, v) and (ref is None or it["duracion_min"] <= DURACION_MAX_FACTOR * ref)]


def mejor(its: list[dict]) -> dict | None:
    return min(its, key=lambda it: it["duracion_min"]) if its else None


def troncales(it: dict) -> frozenset:
    return frozenset(l for l in it["lineas"] if l in TRONCALES)


def consenso(o: dict | None, g: dict | None) -> bool:
    if not o or not g:
        return False
    misma_red = troncales(o) == troncales(g) and (bool(o["lineas"]) == bool(g["lineas"]))
    return misma_red and abs(o["duracion_min"] - g["duracion_min"]) <= CONSENSO_DIFERENCIA_MAX * max(o["duracion_min"], g["duracion_min"])


def texto(it: dict | None) -> str:
    if not it:
        return "—"
    return f"{' + '.join(it['lineas']) or 'a pie'} ({it['duracion_min']} min, camina {it['caminata_m']} m)"


def percentil(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, math.ceil(p * len(xs)) - 1)]


# ---------------------------------------------------------------- main

def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--fecha", default=FECHA)
    p.add_argument("--sin-google", action="store_true")
    p.add_argument("--perfil", default=PERFIL, help="perfil de OTP en infra/otp/perfiles (local, local-integrados, local-colectivos, local-oficial)")
    p.add_argument("--variante", default="base", help="variante de router-config del perfil local (base, costos)")
    p.add_argument("--ventana", type=int, help="ventana de busqueda de OTP en minutos (defecto: la elige OTP)")
    p.add_argument("--reintento", type=int, help="con --ventana: ventana en minutos del segundo intento si el primero no sirve")
    p.add_argument("--url", help="OTP ya levantado (docker-compose o el tunel a la EC2); no levanta ni detiene ninguno")
    p.add_argument("--etiqueta", help="con --url: nombre de la corrida en los archivos de salida, p. ej. aws-t3-medium")
    a = p.parse_args()
    if a.reintento and not (a.ventana and a.reintento > a.ventana):
        raise SystemExit("--reintento necesita --ventana y debe ser mayor")
    if a.url:
        if not a.etiqueta:
            raise SystemExit("--url necesita --etiqueta")
        global BASE
        BASE = a.url.rstrip("/").replace("//localhost", "//127.0.0.1")  # en Windows, localhost prueba IPv6 y suma 2 s con el tunel
    sys.stdout.reconfigure(line_buffering=True)

    viajes = list(csv.DictReader(VIAJES.open(encoding="utf-8")))
    query = QUERY.read_text(encoding="utf-8")
    clave = None if a.sin_google else leer_clave()
    if not a.sin_google and not clave:
        raise SystemExit("Falta la clave de Google (GOOGLE_ROUTES_API_KEY o .env); usa --sin-google para correr solo OTP")

    res, crudo, latencias = {}, {}, {"otp": [], "otp_silla": []}
    reintentos = {"otp": {}, "otp_silla": {}}  # viaje -> (segundos del segundo intento, resultado)
    if not a.url:
        otp_local("servir", a.perfil, "--variante", a.variante, "--puerto", str(PUERTO), "--memoria", "4g")
    try:
        lugar = lambda la, lo: {"coordinate": {"latitude": float(la), "longitude": float(lo)}}
        post_otp(query, {"origen": lugar(6.3, -75.55), "destino": lugar(6.25, -75.57),
                         "salida": f"{a.fecha}T07:00:00{ZONA}", "itinerarios": 1})  # calentamiento
        for v in viajes:
            salida = f"{a.fecha}T{v['hora']}:00{ZONA}"
            base = {"origen": lugar(v["origen_lat"], v["origen_lon"]), "destino": lugar(v["destino_lat"], v["destino_lon"]),
                    "salida": salida, "itinerarios": ITINERARIOS,
                    **({"ventana": f"PT{a.ventana}M"} if a.ventana else {})}
            r = {}
            for modo, prefs in (("otp", None), ("otp_silla", {"accessibility": {"wheelchair": {"enabled": True}}})):
                variables = {**base, **({"preferencias": prefs} if prefs else {})}
                datos, seg = post_otp(query, variables)
                if datos.get("errors"):
                    raise SystemExit(f"{v['id']} {modo}: error de GraphQL {datos['errors']}")
                plan = datos["data"]["planConnection"]
                if a.reintento and not any(basicos(it, v) for it in resumir_otp(plan)):
                    otra, seg2 = post_otp(query, {**variables, "ventana": f"PT{a.reintento}M", "itinerarios": ITINERARIOS_REINTENTO})
                    if otra.get("errors"):  # OTP corta a los 10 s (router-config.piloto): se queda con el primer intento
                        resultado = "OTP lo corto por tiempo" if "TIMEOUT" in json.dumps(otra["errors"]) else "error"
                    else:
                        plan = otra["data"]["planConnection"]
                        resultado = "encontro ruta" if any(basicos(it, v) for it in resumir_otp(plan)) else "sin ruta"
                    reintentos[modo][v["id"]] = (seg2, resultado)
                    seg += seg2
                latencias[modo].append(seg)
                r[modo] = resumir_otp(plan)
                r[modo + "_errores"] = [e["code"] for e in plan["routingErrors"]]
                crudo[f"{v['id']}-{modo}"] = {"variables": variables, "segundos": round(seg, 3), "respuesta": plan}
            if clave:
                r["google"], r["google_error"] = consultar_google(clave, v, salida)
            res[v["id"]] = r
            print(f"{v['id']} OTP: {texto(mejor(r['otp']))} | Google: {texto(mejor(r.get('google', [])))}")
    finally:
        if not a.url:
            otp_local("detener", a.perfil)

    # Niveles 1 y 2
    filas = []
    for v in viajes:
        r = res[v["id"]]
        g = r.get("google", [])
        po, pg, ps = plausibles(r["otp"], v, g), plausibles(g, v, r["otp"]), plausibles(r["otp_silla"], v, g)
        mo, mg = mejor(po), mejor(pg)
        filas.append({"v": v, "otp": mo, "google": mg, "silla": mejor(ps), "otp_cubre": bool(po),
                      "google_cubre": bool(pg), "silla_cubre": bool(ps), "consenso": consenso(mo, mg),
                      "google_error": r.get("google_error"), "otp_errores": r["otp_errores"],
                      "errores_otp": r["otp_errores"], "errores_otp_silla": r["otp_silla_errores"]})

    # Nivel 3: planilla de revision
    sin_consenso = [f for f in filas if not f["consenso"]]
    con = [f for f in filas if f["consenso"]]
    controles = random.Random(SEMILLA).sample(con, min(CONTROLES_CONSENSO, len(con)))
    revisar = sorted(sin_consenso + controles, key=lambda f: f["v"]["id"])
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    partes = ([a.perfil.removeprefix("local-")] if a.perfil != PERFIL else []) + ([a.variante] if a.variante != "base" else [])
    partes += [f"ventana{a.ventana}"] if a.ventana else []
    partes += [f"reintento{a.reintento}"] if a.reintento else []
    partes += [a.fecha] if a.fecha != FECHA else []
    partes += [a.etiqueta] if a.etiqueta else []
    sufijo = "".join(f"-{x}" for x in partes)
    if not sufijo:
        escribir_revision(revisar)

    (RESULTADOS / "crudo").mkdir(parents=True, exist_ok=True)
    (RESULTADOS / "crudo" / f"viajes-otp{sufijo}.json").write_text(json.dumps(crudo, indent=1, ensure_ascii=False) + "\n",
                                                          encoding="utf-8", newline="\n")
    informe = escribir_informe(a, filas, latencias, revisar, bool(clave), sufijo, reintentos)
    n = len(filas)
    print(f"\nInforme: {informe.relative_to(REPO_DIR)}")
    print(f"Cobertura: OTP {sum(f['otp_cubre'] for f in filas)}/{n}, OTP silla {sum(f['silla_cubre'] for f in filas)}/{n}"
          + (f", Google {sum(f['google_cubre'] for f in filas)}/{n}, consenso {len(con)}/{n}" if clave else ""))
    print("OTP p95: " + ", ".join(f"{m} {percentil(xs, .95):.2f} s" for m, xs in latencias.items()))


def escribir_revision(revisar: list[dict]) -> None:
    with (RESULTADOS / "revision-viajes.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["id", "motivo", "origen", "destino", "hora", "otp", "google",
                    "veredicto_otp (correcto|dudoso|incorrecto)", "veredicto_google (correcto|dudoso|incorrecto)", "nota"])
        for f in revisar:
            v = f["v"]
            w.writerow([v["id"], "control de consenso" if f["consenso"] else "sin consenso", v["origen"], v["destino"],
                        v["hora"], texto(f["otp"]), texto(f["google"]), "", "", ""])


def escribir_informe(a, filas, latencias, revisar, con_google: bool, sufijo: str, reintentos: dict) -> Path:
    versiones = json.loads(VERSIONS_JSON.read_text(encoding="utf-8"))
    perfil = json.loads((REPO_DIR / "infra" / "otp" / "perfiles" / f"{a.perfil}.json").read_text(encoding="utf-8"))
    gtfs = {g["id"]: g for g in versiones["gtfs"]}
    n = len(filas)
    l = [
        "# Resultado del grupo 2: viajes de la zona piloto (T14, cobertura de T11, p95)",
        "",
        "Generado por `scripts/evaluar_viajes.py`; no editar a mano. Viajes y criterio en",
        "[viajes/README.md](../viajes/README.md). De Google solo se guarda si cubre el viaje, no su respuesta.",
        "",
        f"- Corrida: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC; viajes del {a.fecha} ({DIAS[date.fromisoformat(a.fecha).weekday()]})",
        f"- OTP `{versiones['otp']['tag']}`, perfil `{a.perfil}`, router-config `{a.variante}`, ventana de busqueda {f'{a.ventana} min' if a.ventana else 'elegida por OTP'}: OSM {versiones['osm']['date']}, DEM, GTFS "
        + ", ".join(f"`{g['version']}` (`{gtfs[g['version']]['sha256'][:12]}`)" for g in perfil["gtfs"]),
        f"- Google Routes API `computeRoutes`, TRANSIT, con alternativas" if con_google else "- Google: no consultado (`--sin-google`)",
        "",
        "## Cobertura (niveles 1 y 2, antes de la revision humana)",
        "",
        "| Categoria | Viajes | OTP | OTP con silla | Google | Consenso |",
        "|---|---|---|---|---|---|",
    ]
    cats = []
    for f in filas:
        if f["v"]["categoria"] not in cats:
            cats.append(f["v"]["categoria"])
    for c in cats + ["**total**"]:
        fs = [f for f in filas if c == "**total**" or f["v"]["categoria"] == c]
        cuenta = lambda k: f"{sum(f[k] for f in fs)}/{len(fs)}"
        l.append(f"| {c} | {len(fs)} | {cuenta('otp_cubre')} | {cuenta('silla_cubre')} | "
                 f"{cuenta('google_cubre') if con_google else '—'} | {cuenta('consenso') if con_google else '—'} |")
    l += ["", "Tiempo de respuesta de OTP (local; solo el motor, sin post-proceso ni red; la meta del §3, 3 s, es del total):", "",
          f"| Consulta | Consultas | Mediana | p95 | Maximo | Sin respuesta en {TIEMPO_MAX_S} s |", "|---|---|---|---|---|---|"]
    for m, xs in latencias.items():
        agotadas = sum(TIEMPO_AGOTADO in f["errores_" + m] for f in filas)
        l.append(f"| {'con silla' if m == 'otp_silla' else 'sin silla'} | {len(xs)} | {percentil(xs, .5):.2f} s | "
                 f"**{percentil(xs, .95):.2f} s** | {max(xs):.2f} s | {agotadas} |")
    if a.reintento:
        l += ["", f"## Segundo intento con {a.reintento} min", "",
              "Solo los viajes sin itinerario dentro de los limites. Los tiempos de arriba suman los dos intentos.", "",
              "| Consulta | Viajes que reintentan | Encontro ruta | Segundo intento, mediana | Maximo |", "|---|---|---|---|---|"]
        for m, rs in reintentos.items():
            xs = [t for t, _ in rs.values()] or [0]
            hallados = [i for i, (_, x) in rs.items() if x == "encontro ruta"]
            cortados = [i for i, (_, x) in rs.items() if x not in ("encontro ruta", "sin ruta")]
            l.append(f"| {'con silla' if m == 'otp_silla' else 'sin silla'} | {len(rs)} | {len(hallados)} ({', '.join(hallados) or 'ninguno'})"
                     + (f"; cortados: {', '.join(cortados)}" if cortados else "") + f" | {percentil(xs, .5):.2f} s | {max(xs):.2f} s |")
    l += ["", "## Por viaje", "", "Mejor itinerario plausible de OTP (— si ninguno lo es); de Google, solo si cubre el viaje.", "",
          "| Viaje | Categoria | Hora | OTP | OTP con silla | Google | Consenso |", "|---|---|---|---|---|---|---|"]
    for f in filas:
        v = f["v"]
        nota_o = "" if f["otp"] else (f" ({', '.join(f['otp_errores'])})" if f["otp_errores"] else "")
        g = ("cubre" if f["google"] else "no cubre") if con_google else "—"
        if con_google and f["google_error"]:
            g = "error"
        nota_s = f" ({TIEMPO_AGOTADO})" if not f["silla"] and TIEMPO_AGOTADO in f["errores_otp_silla"] else ""
        l.append(f"| {v['id']} {v['origen']} → {v['destino']} | {v['categoria']} | {v['hora']} | {texto(f['otp'])}{nota_o} | "
                 f"{texto(f['silla'])}{nota_s} | {g} | {'si' if f['consenso'] else 'no'} |")
    if sufijo:
        l += ["", "Sin Google no se aplica el limite de duracion (doble del otro motor); los demas criterios si.", ""]
    else:
        l += ["", "## Revision humana (nivel 3)", "",
          f"`revision-viajes.csv` tiene {len(revisar)} viajes: los {sum(not f['consenso'] for f in revisar)} sin consenso y "
          f"{sum(f['consenso'] for f in revisar)} con consenso como control. Llenar `veredicto_otp`, `veredicto_google` y `nota` "
          "con la rubrica de viajes/README.md.", ""]
    salida = RESULTADOS / f"viajes{sufijo}.md"
    salida.write_text("\n".join(l), encoding="utf-8", newline="\n")
    return salida


if __name__ == "__main__":
    main()
