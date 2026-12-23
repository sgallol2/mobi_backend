"""
Evalua la prueba T1 (perfiles de accesibilidad por solicitud o fijos en el servidor) contra OTP
en local.

Por cada variante de router-config de fixtures/t1/perfil-otp.json (base, costos, pendiente-5)
levanta OTP con el grafo real (OSM, DEM, Metro y alimentadoras), mide cuanto tarda en cargar y
cuanta memoria usa, y corre los casos de fixtures/t1/diseno.json que usan esa variante con
queries/t1-plan.graphql:

  A1-A4  un parametro del perfil enviado por solicitud cambia el resultado como se espera
  A5     consultas con perfiles distintos en paralelo dan lo mismo que una a una
  B1     los parametros del servidor (costos de accesibilidad, pendiente) se rechazan por solicitud
  B2-B3  esos parametros solo cambian el resultado reiniciando con otro router-config

Salidas:
  resultados/t1.md                       resumen por caso, arranque y memoria (versionado)
  resultados/crudo/t1-<variante>.json    respuestas de OTP (no versionado)

Sale con 1 si algun caso no cumple.

Uso (desde mobi_backend; Docker iniciado):
  py poc\\routing\\scripts\\evaluar_t1.py
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[3]  # scripts -> routing -> poc -> mobi_backend
ROUTING = REPO_DIR / "poc" / "routing"
FIXTURE = ROUTING / "fixtures" / "t1"
PERFIL = FIXTURE / "perfil-otp.json"
QUERY = ROUTING / "queries" / "t1-plan.graphql"
RESULTADOS = ROUTING / "resultados"
OTP_LOCAL = REPO_DIR / "ingestion" / "tools" / "routing_data" / "otp_local.py"
VERSIONS_JSON = REPO_DIR / "infra" / "otp" / "versions.json"
CONTENEDOR = "mobi-otp-t1"
ZONA = "-05:00"
PUERTO = 8091
ITINERARIOS = 5
MEMORIA = "4g"
TRANSPORTE = {"BUS", "RAIL", "SUBWAY", "TRAM", "GONDOLA", "CABLE_CAR", "TROLLEYBUS", "FUNICULAR"}


# ---------------------------------------------------------------- OTP

def otp_local(*args: str) -> None:
    r = subprocess.run([sys.executable, str(OTP_LOCAL), *args], cwd=REPO_DIR)
    if r.returncode != 0:
        raise SystemExit(f"otp_local.py {' '.join(args)} fallo (codigo {r.returncode})")


def memoria_mb() -> float | None:
    r = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", CONTENEDOR],
                       capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    usado = r.stdout.split("/")[0].strip()
    for sufijo, factor in (("GiB", 1024), ("MiB", 1), ("KiB", 1 / 1024)):
        if usado.endswith(sufijo):
            return round(float(usado[: -len(sufijo)]) * factor)
    return None


def post(puerto: int, query: str, variables: dict | None = None) -> dict:
    cuerpo = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
    req = urllib.request.Request(f"http://localhost:{puerto}/otp/gtfs/v1", data=cuerpo,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:  # OTP responde 4xx con el error de GraphQL en el cuerpo
        return json.load(e)


# ---------------------------------------------------------------- consultas y resumen

def variables_de(consulta: dict, diseno: dict) -> dict:
    lugar = lambda n: {"coordinate": {"latitude": diseno["lugares"][n]["lat"], "longitude": diseno["lugares"][n]["lon"]}}
    preferencias = json.loads(json.dumps(consulta.get("preferencias") or {}))
    if consulta.get("silla"):
        preferencias.setdefault("accessibility", {})["wheelchair"] = {"enabled": True}
    modos = {"directOnly": True} if consulta.get("solo_a_pie") else None
    variables = {"origen": lugar(consulta["origen"]), "destino": lugar(consulta["destino"]),
                 "salida": f"{diseno['fecha_consulta']}T{diseno['hora']}:00{ZONA}",
                 "modos": modos, "preferencias": preferencias or None, "itinerarios": ITINERARIOS}
    # Sin valor se omite (no null): OTP 2.8.1 falla con modes = null
    return {k: v for k, v in variables.items() if v is not None}


def segundos(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()


def resumir(plan: dict) -> list[dict]:
    its = []
    for edge in plan["edges"]:
        n = edge["node"]
        legs = n["legs"]
        tp = [l for l in legs if l["mode"] in TRANSPORTE]
        caminata = [l for l in legs if l["mode"] == "WALK"]
        dist = sum(l["distance"] for l in caminata)
        dur = sum(l["duration"] for l in caminata)
        esperas = [segundos(b["start"]["scheduledTime"]) - segundos(a["end"]["scheduledTime"])
                   for a, b in zip(tp, tp[1:])]
        its.append({
            "salida": n["start"][11:16], "llegada": n["end"][11:16],
            "tramos_transporte": len(tp),
            "transporte": [f"{l['route']['gtfsId']}" for l in tp],
            "caminata_m": round(dist), "caminata_s": round(dur),
            "velocidad_caminata": round(dist / dur, 2) if dur else None,
            "esperas_transbordo_s": [round(e) for e in esperas],
            "firma": [(l["mode"], (l["trip"] or {}).get("gtfsId"), l["start"]["scheduledTime"], l["legGeometry"]["points"])
                      for l in legs],
        })
    return its


def texto(its: list[dict]) -> str:
    if not its:
        return "sin itinerarios"
    partes = []
    for it in its:
        modo = " + ".join(it["transporte"]) if it["transporte"] else "a pie"
        vel = f", {it['velocidad_caminata']} m/s" if it["velocidad_caminata"] else ""
        esp = f", espera {'/'.join(str(e // 60) for e in it['esperas_transbordo_s'])} min" if it["esperas_transbordo_s"] else ""
        partes.append(f"{it['salida']}-{it['llegada']} {modo} (camina {it['caminata_m']} m{vel}{esp})")
    return "; ".join(partes)


def evaluar(esperado: dict | None, its: list[dict]) -> list[tuple[str, bool, str]]:
    if esperado is None:
        return []
    checks = []
    caminantes = [it for it in its if it["velocidad_caminata"]]
    vels = [it["velocidad_caminata"] for it in caminantes]
    if "velocidad_caminata_max" in esperado:
        v = esperado["velocidad_caminata_max"]
        checks.append((f"velocidad <= {v}", bool(vels) and max(vels) <= v, f"velocidades {vels}"))
    if "velocidad_caminata_min" in esperado:
        v = esperado["velocidad_caminata_min"]
        checks.append((f"velocidad >= {v}", bool(vels) and min(vels) >= v, f"velocidades {vels}"))
    if "max_tramos_transporte" in esperado:
        v = esperado["max_tramos_transporte"]
        m = max((it["tramos_transporte"] for it in its), default=0)
        checks.append((f"tramos de transporte <= {v}", bool(its) and m <= v, f"maximo {m} en {len(its)} itinerarios"))
    if "algun_transbordo" in esperado:
        hay = any(it["tramos_transporte"] >= 2 for it in its)
        checks.append(("algun transbordo", hay == esperado["algun_transbordo"],
                       f"{sum(1 for it in its if it['tramos_transporte'] >= 2)} itinerarios con transbordo"))
    if "min_espera_transbordo_s" in esperado:
        v = esperado["min_espera_transbordo_s"]
        esperas = [e for it in its for e in it["esperas_transbordo_s"]]
        # Como dice el vocabulario de diseno.json: "en todos los transbordos"; sin transbordos se cumple
        checks.append((f"espera en transbordo >= {v} s", all(e >= v for e in esperas),
                       f"esperas {sorted(esperas)} s" if esperas else "ningun itinerario con transbordo (se cumple sin casos)"))
    if "con_transporte" in esperado:
        hay = any(it["tramos_transporte"] for it in its)
        checks.append((f"con_transporte={str(esperado['con_transporte']).lower()}", hay == esperado["con_transporte"],
                       f"{sum(1 for it in its if it['tramos_transporte'])} de {len(its)} itinerarios con transporte"))
    return checks


# ---------------------------------------------------------------- casos

def variantes_de(caso: dict) -> list[str]:
    return caso["variante"] if isinstance(caso["variante"], list) else [caso["variante"]]


def correr_caso(caso: dict, variante: str, diseno: dict, query: str, puerto: int, previos: dict) -> dict:
    res = {"consultas": {}, "checks": [], "crudo": {}}
    if "consultas" in caso:
        for nombre, c in caso["consultas"].items():
            variables = variables_de(c, diseno)
            r = post(puerto, query, variables)
            if r.get("errors"):
                raise SystemExit(f"{caso['id']}/{nombre}: error de GraphQL {r['errors']}")
            plan = r["data"]["planConnection"]
            its = resumir(plan)
            checks = evaluar((caso["esperado"] or {}).get(nombre), its)
            res["consultas"][nombre] = {"itinerarios": its, "errores": plan["routingErrors"], "variables": variables}
            res["checks"] += [(f"{nombre}: {regla}", ok, det) for regla, ok, det in checks]
            res["crudo"][nombre] = {"variables": variables, "respuesta": plan}
    if "consultas_crudas" in caso:
        for nombre, prefs in caso["consultas_crudas"].items():
            q = ("{ planConnection(origin:{location:{coordinate:{latitude:6.285937,longitude:-75.550006}}}, "
                 "destination:{location:{coordinate:{latitude:6.2499,longitude:-75.5684}}}, "
                 f"{prefs}) {{ edges {{ node {{ start }} }} }} }}")
            r = post(puerto, q)
            errores = [e.get("message", "") for e in r.get("errors") or []]
            ok = bool(errores) == caso["esperado"]["error_graphql"]
            res["checks"].append((f"{nombre}: rechazado", ok, "..." + errores[0][-150:] if errores else "OTP lo acepto"))
            res["crudo"][nombre] = r
    if "paralelo" in caso:
        trabajos = []
        for cid in caso["paralelo"]["de"]:
            for nombre, cons in previos[cid]["consultas"].items():
                trabajos.append((cid, nombre, cons["variables"], [it["firma"] for it in cons["itinerarios"]]))
        trabajos = trabajos * caso["paralelo"]["repeticiones"]
        with ThreadPoolExecutor(max_workers=len(trabajos)) as ex:
            respuestas = list(ex.map(lambda t: post(puerto, query, t[2]), trabajos))
        distintas = [f"{cid}/{nombre}" for (cid, nombre, _, firma), r in zip(trabajos, respuestas)
                     if r.get("errors") or [it["firma"] for it in resumir(r["data"]["planConnection"])] != firma]
        res["checks"].append(("igual a secuencial", not distintas,
                              f"{len(trabajos)} consultas en paralelo; distintas: {sorted(set(distintas)) or 'ninguna'}"))
    res["cumple"] = all(ok for _, ok, _ in res["checks"])
    return res


# ---------------------------------------------------------------- informe

def escribir_informe(diseno: dict, resultados: dict, arranques: dict) -> Path:
    versiones = json.loads(VERSIONS_JSON.read_text(encoding="utf-8"))
    gtfs = {g["id"]: g for g in versiones["gtfs"]}
    perfil = json.loads(PERFIL.read_text(encoding="utf-8"))
    l = [
        "# Resultado de T1: perfiles de accesibilidad por solicitud o fijos en el servidor",
        "",
        "Generado por `scripts/evaluar_t1.py`; no editar a mano. Diseno en",
        "[fixtures/t1](../fixtures/t1/README.md).",
        "",
        f"- Corrida: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC",
        f"- OTP: `{versiones['otp']['image']}:{versiones['otp']['tag']}`, heap {MEMORIA}",
        f"- OSM: {versiones['osm']['date']}; DEM: `{versiones['dem']['tile']}`" if "tile" in versiones["dem"]
        else f"- OSM: {versiones['osm']['date']}; DEM incluido",
        "- GTFS: " + ", ".join(f"`{g['version']}` (`{gtfs[g['version']]['sha256'][:12]}`)" for g in perfil["gtfs"]),
        f"- Consulta: {diseno['fecha_consulta']} {diseno['hora']}, {ITINERARIOS} itinerarios",
        "",
        "## Casos",
        "",
        "| Caso | Variante | Que prueba | Resultado |",
        "|---|---|---|---|",
    ]
    total = fallas = 0
    for caso in diseno["casos"]:
        for v in variantes_de(caso):
            r = resultados[v][caso["id"]]
            if r["checks"]:
                total += 1
                fallas += not r["cumple"]
                estado = "**cumple**" if r["cumple"] else "**FALLA**: " + "; ".join(
                    f"{regla} ({det})" for regla, ok, det in r["checks"] if not ok)
            else:
                estado = "sin exigencia (observado abajo)"
            l.append(f"| {caso['id']} | {v} | {caso['descripcion']} | {estado} |")
    l += ["", f"**{total - fallas} de {total} evaluaciones cumplen.**", "",
          "## Arranque por variante de router-config", "",
          "Cambiar un parametro del servidor exige reiniciar OTP con otro `router-config` (o tener otra instancia).",
          "", "| Variante | Carga del grafo hasta responder | Memoria tras las consultas |", "|---|---|---|"]
    for v, a in arranques.items():
        mem = f"{a['memoria_mb']} MB" if a["memoria_mb"] else "sin dato"
        l.append(f"| {v} | {a['carga_s']} s | {mem} |")
    l += ["", "## Detalle", ""]
    for caso in diseno["casos"]:
        for v in variantes_de(caso):
            r = resultados[v][caso["id"]]
            l += [f"### {caso['id']} ({v})", ""]
            for nombre, c in r["consultas"].items():
                errores = "; ".join(e["code"] for e in c["errores"])
                l.append(f"- `{nombre}`: {texto(c['itinerarios'])}{' — errores: ' + errores if errores else ''}")
            for regla, ok, det in r["checks"]:
                l.append(f"- {'cumple' if ok else 'FALLA'} · {regla}: {det}")
            l.append("")
    salida = RESULTADOS / "t1.md"
    salida.write_text("\n".join(l), encoding="utf-8", newline="\n")
    return salida


# ---------------------------------------------------------------- main

def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--puerto", type=int, default=PUERTO)
    a = p.parse_args()
    sys.stdout.reconfigure(line_buffering=True)

    diseno = json.loads((FIXTURE / "diseno.json").read_text(encoding="utf-8"))
    perfil = json.loads(PERFIL.read_text(encoding="utf-8"))
    query = QUERY.read_text(encoding="utf-8")
    orden = [v for v in perfil["router_config"] if any(v in variantes_de(c) for c in diseno["casos"])]

    resultados, arranques = {}, {}
    otp_local("construir", str(PERFIL), "--memoria", MEMORIA)  # fuera de la medicion de arranque
    try:
        for v in orden:
            print(f"== {v}")
            inicio = time.monotonic()
            otp_local("servir", str(PERFIL), "--variante", v, "--puerto", str(a.puerto), "--memoria", MEMORIA)
            carga = round(time.monotonic() - inicio)
            resultados[v], crudo = {}, {}
            for caso in diseno["casos"]:
                if v not in variantes_de(caso):
                    continue
                r = correr_caso(caso, v, diseno, query, a.puerto, resultados[v])
                resultados[v][caso["id"]] = r
                crudo[caso["id"]] = r.pop("crudo")
                estado = "sin exigencia" if not r["checks"] else ("cumple" if r["cumple"] else "FALLA")
                print(f"  {caso['id']:<3} {estado}")
                for nombre, c in r["consultas"].items():
                    print(f"        {nombre}: {texto(c['itinerarios'])}")
                for regla, ok, det in r["checks"]:
                    if not ok:
                        print(f"        - {regla}: {det}")
            arranques[v] = {"carga_s": carga, "memoria_mb": memoria_mb()}
            (RESULTADOS / "crudo").mkdir(parents=True, exist_ok=True)
            (RESULTADOS / "crudo" / f"t1-{v}.json").write_text(
                json.dumps(crudo, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    finally:
        otp_local("detener", str(PERFIL))

    informe = escribir_informe(diseno, resultados, arranques)
    print(f"\nInforme: {informe.relative_to(REPO_DIR)}")
    for v, a_ in arranques.items():
        print(f"  {v}: carga {a_['carga_s']} s, memoria {a_['memoria_mb']} MB")
    fallas = [f"{c} ({v})" for v in resultados for c, r in resultados[v].items() if r["checks"] and not r["cumple"]]
    if fallas:
        print("No cumplen: " + ", ".join(fallas))
        sys.exit(1)
    print("T1: todos los casos cumplen")


if __name__ == "__main__":
    main()
