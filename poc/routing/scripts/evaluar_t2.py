"""
Evalua la prueba T2 (filtro de accesibilidad de OTP en transporte publico) contra OTP en local.

Por cada variante de router-config (estricto, costos) levanta OTP con el grafo de T2
(ingestion/tools/routing_data/otp_local.py), corre los casos de fixtures/gtfs-t2/diseno.json con
queries/t2-plan.graphql y compara cada itinerario con lo esperado (vocabulario en diseno.json).

Cada caso se consulta de dos modos:
  coordenada  origen y destino en la posicion de la parada, como consulta un usuario. Es el modo
              que decide la prueba (codigo de salida)
  parada      origen y destino como la parada misma (stopLocation). Se registra para ver como
              trata OTP una parada no accesible usada como extremo del viaje

Reglas:

  hay_bus                     algun itinerario usa el bus (true) o ninguno (false)
  clases_permitidas           todos los tramos de bus son viajes de esas clases (ACC, NOACC, UNK)
  aborda_en / baja_en         algun tramo de bus aborda / baja en esa parada
  no_aborda_en / no_baja_en   ningun tramo de bus aborda / baja en esa parada
  null                        el perfil no exige nada (se registra lo observado)

Salidas:
  resultados/t2.md                       resumen por caso y variante (versionado)
  resultados/crudo/t2-<variante>.json    respuestas de OTP (no versionado)

Sale con 1 si algun caso no cumple en modo coordenada.

Uso (desde mobi_backend; Docker iniciado):
  py poc\\routing\\scripts\\evaluar_t2.py
  py poc\\routing\\scripts\\evaluar_t2.py --variante costos
  py poc\\routing\\scripts\\evaluar_t2.py --sin-servir --puerto 8091   # OTP ya levantado
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import csv
import io
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[3]  # scripts -> routing -> poc -> mobi_backend
ROUTING = REPO_DIR / "poc" / "routing"
FIXTURE = ROUTING / "fixtures" / "gtfs-t2"
PERFIL = FIXTURE / "perfil-otp.json"
QUERY = ROUTING / "queries" / "t2-plan.graphql"
RESULTADOS = ROUTING / "resultados"
OTP_LOCAL = REPO_DIR / "ingestion" / "tools" / "routing_data" / "otp_local.py"
VERSIONS_JSON = REPO_DIR / "infra" / "otp" / "versions.json"
FEED = "t2"
ZONA = "-05:00"
PUERTO = 8091
ITINERARIOS = 5
MODOS = ("coordenada", "parada")
DECISIVO = "coordenada"


# ---------------------------------------------------------------- OTP

def otp_local(*args: str) -> None:
    r = subprocess.run([sys.executable, str(OTP_LOCAL), *args], cwd=REPO_DIR)
    if r.returncode != 0:
        raise SystemExit(f"otp_local.py {' '.join(args)} fallo (codigo {r.returncode})")


def consultar(puerto: int, query: str, variables: dict) -> dict:
    cuerpo = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(f"http://localhost:{puerto}/otp/gtfs/v1", data=cuerpo,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        respuesta = json.load(r)
    if respuesta.get("errors"):
        raise SystemExit(f"Error de GraphQL: {respuesta['errors']}")
    return respuesta["data"]["planConnection"]


# ---------------------------------------------------------------- evaluacion

def sin_feed(gtfs_id: str | None) -> str | None:
    return gtfs_id.split(":", 1)[1] if gtfs_id else None


def resumir(plan: dict, clase_de: dict[str, str]) -> list[dict]:
    """Itinerarios reducidos a lo que se evalua: tramos de bus con parada de abordaje y bajada."""
    itinerarios = []
    for edge in plan["edges"]:
        n = edge["node"]
        buses = [{"trip": sin_feed(l["trip"]["gtfsId"]),
                  "clase": clase_de.get(sin_feed(l["trip"]["gtfsId"]), "?"),
                  "aborda": sin_feed(l["from"]["stop"]["gtfsId"]),
                  "baja": sin_feed(l["to"]["stop"]["gtfsId"])}
                 for l in n["legs"] if l["mode"] == "BUS"]
        caminata_s = sum(l["duration"] for l in n["legs"] if l["mode"] == "WALK")
        itinerarios.append({"salida": n["start"][11:16], "llegada": n["end"][11:16],
                            "caminata_min": round(caminata_s / 60), "buses": buses})
    return itinerarios


def evaluar(esperado: dict | None, itinerarios: list[dict]) -> list[tuple[str, bool, str]]:
    """(regla, cumple, detalle) por cada exigencia del caso."""
    if esperado is None:
        return []
    buses = [b for it in itinerarios for b in it["buses"]]
    checks = []
    if "hay_bus" in esperado:
        hay = bool(buses)
        checks.append((f"hay_bus={str(esperado['hay_bus']).lower()}", hay == esperado["hay_bus"],
                       f"{sum(1 for it in itinerarios if it['buses'])} de {len(itinerarios)} itinerarios con bus"))
    if "clases_permitidas" in esperado:
        fuera = sorted({b["clase"] for b in buses} - set(esperado["clases_permitidas"]))
        checks.append((f"clases {'/'.join(esperado['clases_permitidas'])}", not fuera,
                       f"aparecen {', '.join(fuera)}" if fuera else "sin clases fuera de lo permitido"))
    for regla, campo, debe in (("aborda_en", "aborda", True), ("baja_en", "baja", True),
                               ("no_aborda_en", "aborda", False), ("no_baja_en", "baja", False)):
        if regla in esperado:
            parada = esperado[regla]
            usa = any(b[campo] == parada for b in buses)
            checks.append((f"{regla} {parada}", usa == debe,
                           f"{'algun' if usa else 'ningun'} tramo {'aborda' if campo == 'aborda' else 'baja'} en {parada}"))
    return checks


def texto_itinerarios(itinerarios: list[dict]) -> str:
    if not itinerarios:
        return "sin itinerarios"
    partes = []
    for it in itinerarios:
        if it["buses"]:
            bus = ", ".join(f"{b['clase']} {b['aborda']}->{b['baja']}" for b in it["buses"])
            partes.append(f"{it['salida']} bus {bus} (camina {it['caminata_min']} min)")
        else:
            partes.append(f"{it['salida']} a pie ({it['caminata_min']} min)")
    return "; ".join(partes)


# ---------------------------------------------------------------- informe

def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def escribir_informe(diseno: dict, resultados: dict, variantes: list[str]) -> Path:
    versiones = json.loads(VERSIONS_JSON.read_text(encoding="utf-8"))
    lineas = [
        "# Resultado de T2: filtro de accesibilidad de OTP en transporte publico",
        "",
        "Generado por `scripts/evaluar_t2.py`; no editar a mano. Diseno y criterio en",
        "[fixtures/gtfs-t2](../fixtures/gtfs-t2/README.md).",
        "",
        f"- Corrida: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC",
        f"- OTP: `{versiones['otp']['image']}:{versiones['otp']['tag']}`",
        f"- OSM: {versiones['osm']['date']} (`{versiones['osm']['sha256'][:12]}`), sin DEM",
        f"- GTFS: `{diseno['version']}` (`{sha256(FIXTURE / 'gtfs.zip')[:12]}`), fecha de consulta {diseno['fecha_consulta']}",
        "",
    ]
    for modo in MODOS:
        titulo = ("Origen y destino por coordenada (decide la prueba)" if modo == DECISIVO
                  else "Origen y destino como parada (stopLocation)")
        lineas += [f"## {titulo}", "",
                   "| Caso | Consulta | " + " | ".join(f"{v.capitalize()}" for v in variantes) + " |",
                   "|---|---|" + "---|" * len(variantes)]
        for caso in diseno["casos"]:
            consulta = f"{caso['origen']} → {caso['destino']}, {caso['hora']}, {'con' if caso['silla'] else 'sin'} silla"
            celdas = []
            for v in variantes:
                r = resultados[v][modo][caso["id"]]
                if not r["checks"]:
                    celdas.append("sin exigencia")
                else:
                    celdas.append("**cumple**" if r["cumple"] else "**FALLA**: " + "; ".join(
                        f"{regla} ({detalle})" for regla, ok, detalle in r["checks"] if not ok))
            lineas.append(f"| {caso['id']} | {consulta} | " + " | ".join(celdas) + " |")
        total = sum(1 for v in variantes for r in resultados[v][modo].values() if r["checks"])
        fallas = sum(1 for v in variantes for r in resultados[v][modo].values() if r["checks"] and not r["cumple"])
        lineas += ["", f"**{total - fallas} de {total} evaluaciones cumplen.**", ""]

    lineas += ["## Itinerarios observados", ""]
    for modo in MODOS:
        for v in variantes:
            lineas += [f"### {v.capitalize()}, por {modo}", "", "| Caso | Itinerarios |", "|---|---|"]
            for caso in diseno["casos"]:
                r = resultados[v][modo][caso["id"]]
                errores = "; ".join(e["code"] for e in r["errores"])
                lineas.append(f"| {caso['id']} | {texto_itinerarios(r['itinerarios'])}"
                              f"{' — errores: ' + errores if errores else ''} |")
            lineas.append("")
    salida = RESULTADOS / "t2.md"
    salida.write_text("\n".join(lineas), encoding="utf-8", newline="\n")
    return salida


# ---------------------------------------------------------------- main

def coordenadas_paradas() -> dict[str, tuple[float, float]]:
    with zipfile.ZipFile(FIXTURE / "gtfs.zip") as z:
        filas = csv.DictReader(io.TextIOWrapper(z.open("stops.txt"), encoding="utf-8-sig"))
        return {f["stop_id"]: (float(f["stop_lat"]), float(f["stop_lon"])) for f in filas}


def ubicacion(stop_id: str, modo: str, coords: dict) -> dict:
    if modo == "parada":
        return {"stopLocation": {"stopLocationId": f"{FEED}:{stop_id}"}}
    lat, lon = coords[stop_id]
    return {"coordinate": {"latitude": lat, "longitude": lon}}


def correr(diseno: dict, variante: str, modo: str, puerto: int, itinerarios: int, clase_de: dict,
           coords: dict) -> tuple[dict, dict]:
    query = QUERY.read_text(encoding="utf-8")
    resultados, crudo = {}, {}
    print(f"  -- por {modo}")
    for caso in diseno["casos"]:
        variables = {"origen": ubicacion(caso["origen"], modo, coords),
                     "destino": ubicacion(caso["destino"], modo, coords),
                     "salida": f"{diseno['fecha_consulta']}T{caso['hora']}:00{ZONA}",
                     "silla": caso["silla"], "itinerarios": itinerarios}
        plan = consultar(puerto, query, variables)
        its = resumir(plan, clase_de)
        checks = evaluar(caso["esperado"][variante], its)
        resultados[caso["id"]] = {"checks": checks, "cumple": all(ok for _, ok, _ in checks),
                                  "itinerarios": its, "errores": plan["routingErrors"]}
        crudo[caso["id"]] = {"variables": variables, "respuesta": plan}
        estado = "sin exigencia" if not checks else ("cumple" if resultados[caso["id"]]["cumple"] else "FALLA")
        print(f"  {caso['id']:<3} {estado:<14} {texto_itinerarios(its)}")
        for regla, ok, detalle in checks:
            if not ok:
                print(f"        - {regla}: {detalle}")
    return resultados, crudo


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--variante", action="append", help="estricto o costos (defecto: las dos)")
    p.add_argument("--puerto", type=int, default=PUERTO)
    p.add_argument("--itinerarios", type=int, default=ITINERARIOS, help=f"itinerarios por consulta (defecto {ITINERARIOS})")
    p.add_argument("--sin-servir", action="store_true", help="usar el OTP que ya corre en --puerto (una sola variante)")
    a = p.parse_args()
    sys.stdout.reconfigure(line_buffering=True)

    diseno = json.loads((FIXTURE / "diseno.json").read_text(encoding="utf-8"))
    clase_de = json.loads((FIXTURE / "viajes.json").read_text(encoding="utf-8"))
    todas = [k for k in diseno["perfiles_router"] if not k.startswith("_")]
    variantes = a.variante or todas
    if set(variantes) - set(todas):
        raise SystemExit(f"Variantes validas: {', '.join(todas)}")
    if a.sin_servir and len(variantes) != 1:
        raise SystemExit("--sin-servir evalua una sola variante: indica --variante")

    coords = coordenadas_paradas()
    resultados = {}
    try:
        for v in variantes:
            print(f"== {v}")
            if not a.sin_servir:
                otp_local("servir", str(PERFIL), "--variante", v, "--puerto", str(a.puerto))
            resultados[v], crudo = {}, {}
            for modo in MODOS:
                resultados[v][modo], crudo[modo] = correr(diseno, v, modo, a.puerto, a.itinerarios, clase_de, coords)
            (RESULTADOS / "crudo").mkdir(parents=True, exist_ok=True)
            (RESULTADOS / "crudo" / f"t2-{v}.json").write_text(
                json.dumps(crudo, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    finally:
        if not a.sin_servir:
            otp_local("detener", str(PERFIL))

    informe = escribir_informe(diseno, resultados, variantes)
    print(f"\nInforme: {informe.relative_to(REPO_DIR)}")
    for modo in MODOS:
        fallas = [(v, c) for v in variantes for c, r in resultados[v][modo].items() if r["checks"] and not r["cumple"]]
        print(f"Por {modo}: " + ("todos cumplen" if not fallas else "no cumplen " + ", ".join(f"{c} ({v})" for v, c in fallas)))
    if any(r["checks"] and not r["cumple"] for v in variantes for r in resultados[v][DECISIVO].values()):
        sys.exit(1)
    print(f"T2 cumple (modo {DECISIVO})")


if __name__ == "__main__":
    main()
