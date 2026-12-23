"""
Calibra la operacion de las rutas alimentadoras con la telemetria de la Secretaria de Movilidad.

Lee los pings (PASAJEROS) y los despachos (RECORRIDOS) y escribe, por ID_GFLOTA, lo que el KML
no trae y hoy es un supuesto: horario de servicio, frecuencias por franja y duracion de la vuelta.
construir_gtfs.py usa esos valores (data_class OBSERVED, method CALIBRATED_FROM_AVL) para las rutas
que aparecen en el archivo; las demas conservan sus supuestos. Trazados y paraderos siguen saliendo
solo del KML.

Reglas en config/calibracion.json. La salida es determinista (sin marcas de tiempo).

Uso (desde esta carpeta, o en Docker como construir_gtfs.py):
    python calibrar_con_telemetria.py config/calibracion.json

Salida:
    data/<salida de la config>   calibracion por ID_GFLOTA (se versiona: el GTFS depende de ella)
"""

from __future__ import annotations

import json
import math
import sys
from datetime import time
from pathlib import Path

import numpy as np
import pandas as pd

from common import DATA_DIR, leer_pasajeros, leer_recorridos

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gtfs_metro"))
from festivos_colombia import festivos  # noqa: E402

LAT, LON = (6.0, 6.5), (-75.8, -75.3)


def segundos(hhmmss: str) -> int:
    h, m, s = map(int, hhmmss.split(":"))
    return h * 3600 + m * 60 + s


def hhmmss(s: int) -> str:
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def segundos_del_dia(t: pd.Series) -> pd.Series:
    return t.dt.hour * 3600 + t.dt.minute * 60 + t.dt.second


def tipo_de_dia(fechas: pd.Series) -> pd.Series:
    anios = {d.year for d in fechas}
    feriados = {d for a in anios for d in festivos(a)}
    return fechas.map(lambda d: "domingo_festivo" if d in feriados or d.weekday() == 6
                      else ("sabado" if d.weekday() == 5 else "laboral"))


# ---------------------------------------------------------------- despachos

def despachos(pas: pd.DataFrame, rec: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Un despacho por fila con su ruta (CODIGO_ID), inicio, tipo de dia y metricas de pings."""
    apto = cfg["despacho_apto"]
    p = pas.dropna(subset=["t"]).sort_values(["nombrearchivo", "t", "consecutivo"]).copy()
    p = p[p.lat.between(*LAT) & p.lon.between(*LON)].drop_duplicates(["nombrearchivo", "t", "lat", "lon"])
    g = p.groupby("nombrearchivo")
    x0, y0 = np.radians(p.lon), np.radians(p.lat)
    dx = (x0 - g.lon.shift().pipe(np.radians)) * np.cos(y0)
    dy = y0 - g.lat.shift().pipe(np.radians)
    p["dist_m"] = np.hypot(dx, dy) * 6371000
    dt = (p.t - g.t.shift()).dt.total_seconds()
    salto = (p.dist_m / dt.where(dt > 0) * 3.6 > apto["velocidad_salto_kmh"]) | ((dt == 0) & (p.dist_m > 50))
    p = p[~salto]
    p["dist_m"] = p.dist_m.fillna(0)

    met = (p.groupby("nombrearchivo")
           .agg(rutaot=("rutaot", "first"), n_pings=("t", "size"), t0=("t", "min"), t1=("t", "max"),
                dist_m=("dist_m", "sum"))
           .reset_index())
    r = rec[["nombrearchivo", "codigo_id", "inicio"]].copy()
    r["codigo_id"] = r.codigo_id.fillna("").str.strip()
    d = met.merge(r, on="nombrearchivo", how="left")

    # Ruta: CODIGO_ID; si falta, inferida de RUTAOT cuando corresponde a un unico CODIGO_ID
    cruzados = d[d.codigo_id.fillna("") != ""]
    unicos = cruzados.groupby("rutaot").codigo_id.nunique()
    mapa = {k: cruzados[cruzados.rutaot == k].codigo_id.iloc[0] for k, n in unicos.items() if n == 1}
    sin_ruta = d.codigo_id.fillna("") == ""
    d.loc[sin_ruta, "codigo_id"] = d.loc[sin_ruta, "rutaot"].map(mapa)
    d["ruta_inferida"] = sin_ruta & d.codigo_id.notna()
    descartados = d[d.codigo_id.isna()]
    d = d[d.codigo_id.notna()].copy()

    d["inicio"] = d.inicio.fillna(d.t0)
    d["fecha"] = d.inicio.dt.date
    d["tipo_dia"] = tipo_de_dia(d.fecha)
    d["dur_min"] = (d.t1 - d.t0).dt.total_seconds() / 60
    d["apto_velocidad"] = (d.n_pings >= apto["pings_min"]) & d.dur_min.between(apto["duracion_min"], apto["duracion_max"])
    d["vel_kmh"] = (d.dist_m / 1000) / (d.dur_min / 60)
    resumen = {"despachos_con_pings": int(len(met)), "con_ruta_de_recorridos": int((~sin_ruta).sum()),
               "ruta_inferida_de_rutaot": int(d.ruta_inferida.sum()),
               "descartados_sin_ruta": descartados.rutaot.value_counts().sort_index().to_dict()}
    return d, descartados, resumen


# ---------------------------------------------------------------- una ruta

def calibrar_ruta(d: pd.DataFrame, cfg: dict) -> dict | None:
    dias = sorted(d.fecha.unique())
    if len(dias) < cfg["dias_min"]:
        return None
    paso_h = cfg["redondeo_horario_min"] * 60
    seg = segundos_del_dia(d.inicio)
    por_dia = seg.groupby(d.fecha)
    inicio = int(math.floor(por_dia.min().median() / paso_h) * paso_h)
    fin = int(math.ceil((por_dia.max().median() + 60) / paso_h) * paso_h)  # end_time excluye la ultima salida

    cortes = [inicio] + [c for c in map(segundos, cfg["franjas"]) if inicio < c < fin] + [fin]
    frecuencias, franjas = [], []
    for a, b in zip(cortes, cortes[1:]):
        en = (seg >= a) & (seg < b)
        conteo = en.groupby(d.fecha).sum().reindex(dias, fill_value=0)
        n = float(conteo.median())
        franja = {"desde": hhmmss(a), "hasta": hhmmss(b), "despachos_mediana_dia": n}
        if n > 0:
            paso = cfg["redondeo_intervalo_s"]
            headway = max(paso, int(round((b - a) / n / paso) * paso))
            frecuencias.append({"start_time": hhmmss(a), "end_time": hhmmss(b), "headway_secs": headway})
            franja["headway_secs"] = headway
        aptos = d[en & d.apto_velocidad]
        if len(aptos):
            franja["velocidad_kmh_mediana"] = round(float(aptos.vel_kmh.median()), 1)
            franja["vuelta_min_mediana"] = round(float(aptos.dur_min.median()), 1)
            franja["despachos_aptos"] = int(len(aptos))
        franjas.append(franja)

    aptos = d[d.apto_velocidad]
    v = aptos.vel_kmh
    return {
        "rutaot": sorted(d.rutaot.unique()),
        "dias": [str(x) for x in dias],
        "despachos": int(len(d)),
        "despachos_ruta_inferida": int(d.ruta_inferida.sum()),
        "despachos_aptos_velocidad": int(len(aptos)),
        "servicio": {"inicio": hhmmss(inicio), "fin": hhmmss(fin)},
        "frecuencias": frecuencias,
        "velocidad_comercial_kmh": round(float(v.median()), 1),
        "velocidad_comercial_kmh_p25_p75": [round(float(v.quantile(.25)), 1), round(float(v.quantile(.75)), 1)],
        "vuelta_observada_min_mediana": round(float(aptos.dur_min.median()), 1),
        "franjas": franjas,
    }


# ---------------------------------------------------------------- main

def main() -> None:
    ruta_cfg = Path(sys.argv[1] if len(sys.argv) > 1 else "config/calibracion.json")
    cfg = json.loads(ruta_cfg.read_text(encoding="utf-8"))
    pas, rec = leer_pasajeros(), leer_recorridos()
    rec["codigo_id"] = rec["codigo_id"].astype("string")
    d, _, resumen = despachos(pas, rec, cfg)

    usados = d[d.tipo_dia == cfg["tipo_dia"]]
    rutas, omitidas = {}, {}
    for cid, g in sorted(usados.groupby("codigo_id"), key=lambda x: x[0]):
        r = calibrar_ruta(g, cfg)
        if r is None:
            omitidas[cid] = f"{g.fecha.nunique()} dias {cfg['tipo_dia']} (minimo {cfg['dias_min']})"
        else:
            rutas[cid] = r

    fechas = sorted(d.fecha.unique())
    salida = {
        "id": cfg["id"],
        "fuente": cfg["fuente"],
        "periodo": {"desde": str(fechas[0]), "hasta": str(fechas[-1]),
                    "dias_por_tipo": {k: int(v) for k, v in d.groupby("tipo_dia").fecha.nunique().items()}},
        "tipo_dia": cfg["tipo_dia"],
        "reglas": "config/calibracion.json",
        "despachos": resumen,
        "rutas_omitidas": omitidas,
        "rutas": rutas,
    }
    destino = DATA_DIR / cfg["salida"]
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(salida, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    print(f"Calibracion {cfg['id']} -> {destino}")
    print(f"Periodo {salida['periodo']}; despachos {resumen}")
    for cid, r in rutas.items():
        frec = ", ".join(f"{f['start_time'][:5]}-{f['end_time'][:5]} cada {f['headway_secs'] // 60} min" for f in r["frecuencias"])
        print(f"  {cid} {'/'.join(r['rutaot'])}: {len(r['dias'])} dias, {r['despachos']} despachos, "
              f"{r['velocidad_comercial_kmh']} km/h, vuelta {r['vuelta_observada_min_mediana']} min; {frec}")
    for cid, motivo in omitidas.items():
        print(f"  {cid}: omitida ({motivo})")


if __name__ == "__main__":
    main()
