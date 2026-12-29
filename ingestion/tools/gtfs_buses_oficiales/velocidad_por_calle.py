"""
Estima el tiempo de recorrido de una ruta sin telemetria con los buses que pasan por las mismas calles.

1. Ubica los registros de cada despacho laboral sobre el recorrido de su ruta (7 rutas de Transportes
   Aranjuez Santa Cruz, marzo de 2026) y saca los segundos por metro de cada tramo de 50 m (media
   recortada de los despachos).
2. A cada tramo de otra ruta le asigna el ritmo de los tramos medidos a menos de 25 m y en el mismo
   sentido. Lo que ningun bus medido recorre queda sin valor.
3. Valida: esconde cada ruta medida, la estima con las otras seis y compara, contra la velocidad
   supuesta, el error en trayectos del largo que recorre un pasajero.

Salida: el archivo 'salida' de la configuracion (determinista). Tarda cerca de un minuto.

Uso (entorno de gtfs_alimentadoras):
  ..\\gtfs_alimentadoras\\.venv\\Scripts\\python velocidad_por_calle.py config\\velocidad_por_calle.json
"""

from __future__ import annotations

import csv
import io
import json
import re
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import shapely

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "gtfs_alimentadoras"), str(HERE.parent / "routing_data")]
from comun import DATA_DIR, ejecutar  # noqa: E402
from construir_gtfs_buses import A_METROS, ubicar  # noqa: E402


def recorridos(version: str) -> dict[str, shapely.LineString]:
    """shape_id -> linea en metros."""
    with zipfile.ZipFile(DATA_DIR / "gtfs" / version / "gtfs.zip") as z:
        filas = list(csv.DictReader(io.TextIOWrapper(z.open("shapes.txt"), "utf-8-sig")))
    puntos: dict[str, list] = {}
    for f in sorted(filas, key=lambda f: (f["shape_id"], int(f["shape_pt_sequence"]))):
        puntos.setdefault(f["shape_id"], []).append((float(f["shape_pt_lon"]), float(f["shape_pt_lat"])))
    return {k: shapely.LineString(np.column_stack(A_METROS.transform(*np.array(v).T))) for k, v in puntos.items()}


def tramos(linea: shapely.LineString, paso: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Limites (m), punto medio y rumbo (vector unitario) de cada tramo."""
    lim = np.linspace(0, linea.length, max(2, int(round(linea.length / paso)) + 1))
    p = shapely.get_coordinates(shapely.line_interpolate_point(linea, lim))
    v = np.diff(p, axis=0)
    return lim, (p[1:] + p[:-1]) / 2, v / np.maximum(np.hypot(*v.T), 1e-6)[:, None]


def media_recortada(x: list[float], recorte: float) -> float:
    """Conserva la suma de los tiempos mejor que la mediana de cada tramo."""
    x = np.sort(x)
    k = int(len(x) * recorte)
    return float(np.mean(x[k:len(x) - k]))


def ritmo(despachos: list, linea: shapely.LineString, lim: np.ndarray, cfg: dict) -> np.ndarray:
    """Segundos por metro de cada tramo; nan si lo midieron pocos despachos."""
    por_tramo: list[list[float]] = [[] for _ in range(len(lim) - 1)]
    for seg, xy in despachos:
        m, dist = ubicar(linea, xy)
        ok = dist <= cfg["registro_a_recorrido_max_m"]
        m, t = m[ok], seg[ok]
        if len(m) < cfg["registros_min"] or m[-1] - m[0] < cfg["cobertura_min"] * linea.length:
            continue
        ultimo = np.r_[np.diff(m) > 0, True]   # una hora por posicion: la ultima
        m, t = m[ultimo], t[ultimo]
        dentro = (lim >= m[0]) & (lim <= m[-1])
        hora = np.interp(lim, m, t)
        for i in np.flatnonzero(dentro[:-1] & dentro[1:]):
            por_tramo[i].append((hora[i + 1] - hora[i]) / (lim[i + 1] - lim[i]))
    return np.array([media_recortada(x, cfg["recorte"]) if len(x) >= cfg["despachos_min"] else np.nan for x in por_tramo])


def medir(trabajo: tuple) -> tuple[str, dict]:
    flota, linea, despachos, cfg = trabajo
    lim, medio, rumbo = tramos(linea, cfg["tramo_m"])
    return flota, {"linea": linea, "medio": medio, "rumbo": rumbo, "ritmo": ritmo(despachos, linea, lim, cfg), "despachos": len(despachos)}


def asignar(linea: shapely.LineString, medidos: list[dict], cfg: dict) -> tuple[np.ndarray, np.ndarray]:
    """Largo y segundos por metro (nan sin medicion) de cada tramo de una ruta."""
    lim, medio, rumbo = tramos(linea, cfg["tramo_m"])
    pts = np.vstack([r["medio"] for r in medidos])
    dirs = np.vstack([r["rumbo"] for r in medidos])
    valor = np.concatenate([r["ritmo"] for r in medidos])
    salida = np.full(len(medio), np.nan)
    arbol = shapely.STRtree(shapely.points(pts))
    for i, (p, d) in enumerate(zip(medio, rumbo)):
        c = arbol.query(shapely.Point(p).buffer(cfg["misma_calle_m"] + cfg["tramo_m"] / 2))
        delta = pts[c] - p
        lateral = np.abs(delta[:, 0] * d[1] - delta[:, 1] * d[0])
        c = c[(lateral <= cfg["misma_calle_m"]) & (dirs[c] @ d >= cfg["coseno_rumbo_min"]) & ~np.isnan(valor[c])]
        if len(c):
            salida[i] = np.median(valor[c])
    return np.diff(lim), salida


def validar(medidos: dict, cfg: dict, base: float) -> list[dict]:
    """Error absoluto medio en trayectos de cada largo, con la ruta escondida y con la velocidad supuesta."""
    salida = []
    for flota, r in medidos.items():
        largo, est = asignar(r["linea"], [m for f, m in medidos.items() if f != flota], cfg)
        cub, mezcla = ~np.isnan(est), np.where(np.isnan(est), base, est)
        fila = {"ruta": cfg["medidas"][flota]["ruta"], "cubierto": round(float(largo[cub].sum() / largo.sum()), 2), "error_min": {}}
        for w in cfg["validacion_trayecto_m"]:
            k, e_calle, e_sup = int(w / cfg["tramo_m"]), [], []
            for i in range(0, len(largo) - k, k // 4):
                s = slice(i, i + k)
                if np.isnan(r["ritmo"][s]).any() or cub[s].mean() < cfg["validacion_cubierto_min"]:
                    continue
                real = np.sum(r["ritmo"][s] * largo[s])
                e_calle.append(abs(np.sum(mezcla[s] * largo[s]) - real) / 60)
                e_sup.append(abs(np.sum(largo[s]) * base - real) / 60)
            fila["error_min"][str(w)] = {"trayectos": len(e_calle), "por_calle": round(float(np.mean(e_calle)), 1),
                                         "supuesta": round(float(np.mean(e_sup)), 1)}
        salida.append(fila)
    return salida


def main() -> None:
    from calibrar_con_telemetria import LAT, LON, despachos, segundos_del_dia  # pandas: solo hace falta aqui
    from common import leer_pasajeros, leer_recorridos

    cfg = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    reglas = json.loads((HERE.parent / "gtfs_alimentadoras" / "config" / "calibracion.json").read_text(encoding="utf-8"))
    formas = {v: recorridos(v) for v in sorted({r["feed"] for r in cfg["medidas"].values()} | {cfg["feed_objetivo"]})}

    pas, rec = leer_pasajeros(), leer_recorridos()
    rec["codigo_id"] = rec["codigo_id"].astype("string")
    d, _, _ = despachos(pas, rec, reglas)
    d = d[(d.tipo_dia == reglas["tipo_dia"]) & d.apto_velocidad]
    p = pas.dropna(subset=["t", "lat", "lon"])
    p = p[p.lat.between(*LAT) & p.lon.between(*LON) & p.nombrearchivo.isin(set(d.nombrearchivo))]
    p = p.sort_values(["nombrearchivo", "t", "consecutivo"]).drop_duplicates(["nombrearchivo", "t"])
    x, y = A_METROS.transform(p.lon.to_numpy(), p.lat.to_numpy())
    p = p.assign(x=x, y=y, seg=segundos_del_dia(p.t))
    por_archivo = {k: (g.seg.to_numpy(float), g[["x", "y"]].to_numpy()) for k, g in p.groupby("nombrearchivo")}

    trabajos = []
    for flota, r in cfg["medidas"].items():
        linea = shapely.LineString(np.vstack([shapely.get_coordinates(formas[r["feed"]][s]) for s in r["shapes"]]))
        propios = [por_archivo[a] for a in sorted(d[d.codigo_id == flota].nombrearchivo) if a in por_archivo]
        trabajos.append((flota, linea, propios, cfg))
    with ProcessPoolExecutor(cfg["procesos"]) as ex:   # primero las rutas con mas despachos
        medidos = dict(ex.map(medir, sorted(trabajos, key=lambda t: -len(t[2]))))
    medidos = {f: medidos[f] for f in sorted(medidos)}

    validacion = validar(medidos, cfg, 3.6 / cfg["velocidad_supuesta_kmh"])
    rutas = {}
    for sid, linea in sorted(formas[cfg["feed_objetivo"]].items()):
        largo, est = asignar(linea, list(medidos.values()), cfg)
        cub = ~np.isnan(est)
        rutas[sid] = {"largo_m": round(linea.length, 1), "cubierto": round(float(largo[cub].sum() / largo.sum()), 2),
                      "kmh_en_cubierto": round(float(largo[cub].sum() / np.sum((largo * est)[cub]) * 3.6), 1) if cub.any() else None,
                      "segundos_por_metro": [None if np.isnan(e) else round(float(e), 3) for e in est]}
    salida = {"id": cfg["id"],
              "que_es": "Segundos por metro (paradas incluidas) de cada uno de los tramos iguales en que se parte el recorrido; null = sin medicion",
              "fuente": reglas["fuente"]["source_id"], "tipo_dia": reglas["tipo_dia"], "tramo_m": cfg["tramo_m"],
              "medidas": {cfg["medidas"][f]["ruta"]: {"despachos": m["despachos"], "medido": round(float(np.mean(~np.isnan(m["ritmo"]))), 2)}
                          for f, m in medidos.items()},
              "validacion": validacion, "rutas": rutas}
    texto = re.sub(r"\[[^\[\]{}]*\]", lambda m: json.dumps(json.loads(m[0])), json.dumps(salida, ensure_ascii=False, indent=2))
    (DATA_DIR / cfg["salida"]).write_text(texto + "\n", encoding="utf-8", newline="\n")

    for v in validacion:
        print(v)
    for w in map(str, cfg["validacion_trayecto_m"]):
        print(f"{w} m: error medio {np.mean([v['error_min'][w]['por_calle'] for v in validacion]):.1f} min por calle, "
              f"{np.mean([v['error_min'][w]['supuesta'] for v in validacion]):.1f} con {cfg['velocidad_supuesta_kmh']} km/h")
    print({k: (v["cubierto"], v["kmh_en_cubierto"]) for k, v in rutas.items() if v["cubierto"] >= 0.3})


if __name__ == "__main__":
    ejecutar(main)
