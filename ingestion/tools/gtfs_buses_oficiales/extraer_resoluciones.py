"""
Extrae de los actos de la Secretaria de Movilidad (normograma ASTREA) el horario de servicio y el
intervalo maximo de despacho de las rutas de config/resoluciones.json.

Cada acto trae, por codigo de ruta, una fila de horario (laboral, sabado, domingo y festivo) y tres
de intervalos (una por tipo de dia: periodo pico, valle extremo y valle meridiano). El script exige
encontrarlas todas y no corrige ningun valor.

Son MAXIMOS LEGALES, no la operacion observada. El acto no dice a que horas es el periodo pico: se
guarda el valor, pero no se usa.

Salida: ingestion/data/operacion/resoluciones-2025.json

Uso:
  py extraer_resoluciones.py config\\resoluciones.json
"""

from __future__ import annotations

import html
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "routing_data"))
from comun import DATA_DIR, ErrorDatos, ejecutar, hoy  # noqa: E402

SALIDA = DATA_DIR / "operacion" / "resoluciones-2025.json"
DIAS = ("laboral", "sabado", "domingo_festivo")


def filas(pagina: str) -> list[list[str]]:
    def texto(celda: str) -> str:
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", celda))).strip()
    return [[texto(c) for c in re.findall(r"<t[dh].*?</t[dh]>", f, re.S | re.I)]
            for f in re.findall(r"<tr.*?</tr>", pagina, re.S | re.I)]


def hora(valor: str) -> str:
    h, m = valor.split(":")
    return f"{int(h):02d}:{m}:00"


def leer_acto(url: str, acto: dict) -> dict:
    direccion = url.format(numero=acto["numero"], anio=acto["anio"])
    pedido = urllib.request.Request(direccion, headers={"User-Agent": "Mozilla/5.0"})
    crudo = urllib.request.urlopen(pedido, timeout=60).read()
    try:
        pagina = crudo.decode("utf-8")
    except UnicodeDecodeError:
        pagina = crudo.decode("cp1252")
    todas, rutas = filas(pagina), {}
    for id_ruta, r in acto["rutas"].items():
        propias = [f for f in todas if len(f) > 3 and f[1] == r["codigo"]]
        horarios = [f[3:9] for f in propias if len(f) >= 9 and all(re.fullmatch(r"\d{1,2}:\d\d", c) for c in f[3:9])]
        intervalos = [f[3:6] for f in propias if len(f) == 6 and all(c.isdigit() for c in f[3:6])]
        if len(horarios) != 1 or len(intervalos) != 3:
            raise ErrorDatos(f"{acto['acto']}, {r['codigo']}: {len(horarios)} filas de horario y {len(intervalos)} de intervalos (se esperaban 1 y 3)")
        rutas[id_ruta] = {**r, "acto": acto["acto"], "nombre_en_acto": propias[0][2] if propias[0][2] not in ("Urbana", "Integrada", "Integrada urbana") else propias[0][3],
                          "dias": {d: {"inicio": hora(horarios[0][2 * i]), "fin": hora(horarios[0][2 * i + 1]),
                                       "intervalo_max_min": dict(zip(("pico", "valle_extremo", "valle_meridiano"), map(int, intervalos[i])))}
                                   for i, d in enumerate(DIAS)}}
    return {"acto": acto["acto"], "empresa": acto["empresa"], "url": direccion, "rutas": rutas}


def main() -> None:
    cfg = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    with ThreadPoolExecutor(4) as ex:
        actos = list(ex.map(lambda a: leer_acto(cfg["url"], a), cfg["actos"]))
    salida = {"id": "resoluciones-2025", "consultado": hoy(), "que_es": "Horario e intervalo maximo legal de despacho; no es operacion observada",
              "franja_meridiana": cfg["franja_meridiana"],
              "actos": [{k: a[k] for k in ("acto", "empresa", "url")} for a in actos],
              "rutas": {i: r for a in actos for i, r in sorted(a["rutas"].items())}}
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(salida, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(salida['rutas'])} rutas de {len(actos)} actos -> {SALIDA}")
    for i, r in salida["rutas"].items():
        print(f"  {i} {r['codigo']} ({r['equivalencia']}): " + "; ".join(
            f"{d} {v['inicio'][:5]}-{v['fin'][:5]} " + "/".join(map(str, v["intervalo_max_min"].values())) for d, v in r["dias"].items()))


if __name__ == "__main__":
    ejecutar(main)
