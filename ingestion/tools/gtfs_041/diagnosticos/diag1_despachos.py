"""
Diagnostico AVL 1 (opcional, no alimenta el GTFS): despachos y pings limpios de la ruta 041.

Entrada: CSV de PASAJEROS (pings) y RECORRIDOS (despachos) de la Secretaria.
Salida:
  data/diagnosticos/gtfs_041/pings_041.csv      un ping por fila, con banderas de calidad
  data/diagnosticos/gtfs_041/despachos_041.csv  un despacho por fila (nombrearchivo), con metricas y
                         la bandera apto_calibracion

Un despacho es apto para calibrar (shapes, stop_times, frecuencias) si termino,
tiene pings suficientes y una duracion razonable. Los no aptos se conservan:
sirven para el replay de telemetria.
"""

import numpy as np
import pandas as pd

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # common.py del constructor

from common import OUT_DIR, SENTIDOS, leer_pasajeros, leer_recorridos

# Caja amplia del Valle de Aburra: fuera de ella la coordenada es invalida.
LAT_MIN, LAT_MAX = 6.0, 6.5
LON_MIN, LON_MAX = -75.8, -75.3
MIN_PINGS = 10
DUR_MIN, DUR_MAX = 40, 150  # minutos, segun el rango observado del despacho
VEL_MAX_KMH = 90             # salto entre pings mas rapido que esto: ping sospechoso


def banderas_pings(p: pd.DataFrame) -> pd.DataFrame:
    p = p.sort_values(["nombrearchivo", "t", "consecutivo"]).copy()
    flags = pd.Series("", index=p.index)

    invalida = (p.lat.isna() | p.lon.isna() | ~p.lat.between(LAT_MIN, LAT_MAX)
                | ~p.lon.between(LON_MIN, LON_MAX))
    flags[invalida] += "INVALID_COORD|"
    flags[p.t.isna()] += "INVALID_TS|"

    dup = p.duplicated(["nombrearchivo", "t", "lat", "lon"], keep="first")
    flags[dup] += "DUPLICATE|"

    # Velocidad implicita respecto al ping anterior del mismo despacho.
    g = p.groupby("nombrearchivo")
    dlat = np.radians(p.lat - g.lat.shift())
    dlon = np.radians(p.lon - g.lon.shift())
    a = (np.sin(dlat / 2) ** 2 + np.cos(np.radians(p.lat)) * np.cos(np.radians(g.lat.shift()))
         * np.sin(dlon / 2) ** 2)
    dist_m = 2 * 6371000 * np.arcsin(np.sqrt(a))
    dt_s = (p.t - g.t.shift()).dt.total_seconds()
    vel = dist_m / dt_s.where(dt_s > 0) * 3.6
    flags[(vel > VEL_MAX_KMH)] += "SPEED_JUMP|"
    flags[(dt_s == 0) & (dist_m > 50)] += "SPEED_JUMP|"

    p["dist_prev_m"] = dist_m.round(1)
    p["dt_prev_s"] = dt_s
    p["quality_flags"] = flags.str.rstrip("|")
    p["valido"] = p.quality_flags.eq("") | p.quality_flags.eq("SPEED_JUMP")
    # SPEED_JUMP se conserva como valido para el replay, pero no se usa al calibrar.
    p["usable_calibracion"] = p.quality_flags.eq("")
    return p


def main():
    pas = leer_pasajeros()
    rec = leer_recorridos()
    pas = pas[pas.rutaot.isin(SENTIDOS)]
    rec = rec[rec.codigo_ruta.isin(SENTIDOS)]

    pings = banderas_pings(pas)
    pings["placa"] = pings.nombrearchivo.str[10:16]
    cols = ["nombrearchivo", "rutaot", "descripcion", "placa", "t", "lat", "lon", "velocidad",
            "passuben", "pasbajan", "consecutivo", "dist_prev_m", "dt_prev_s",
            "quality_flags", "valido", "usable_calibracion"]
    pings = pings[cols].rename(columns={"rutaot": "sentido"})

    rec = rec.rename(columns={"codigo_ruta": "sentido_recorrido"})
    rec_cols = ["nombrearchivo", "sentido_recorrido", "idvehiculo", "placavehiculo", "inicio",
                "fin", "recorridofinalizado", "recorridoincumplido", "distanciarecorrido",
                "cantidadregistros"]
    rec = rec[rec_cols]

    met = (pings[pings.usable_calibracion].groupby("nombrearchivo")
           .agg(sentido=("sentido", "first"), placa=("placa", "first"),
                n_pings=("t", "size"), t_primero=("t", "min"), t_ultimo=("t", "max"),
                suben=("passuben", "sum"), bajan=("pasbajan", "sum"))
           .reset_index())
    desp = met.merge(rec, on="nombrearchivo", how="outer", indicator="origen")
    desp["origen"] = desp.origen.map({"both": "AMBOS", "left_only": "SOLO_PINGS",
                                      "right_only": "SOLO_RECORRIDOS"})
    desp["sentido"] = desp.sentido.fillna(desp.sentido_recorrido)
    desp["placa"] = desp.placa.fillna(desp.placavehiculo)
    desp["dur_despacho_min"] = (desp.fin - desp.inicio).dt.total_seconds() / 60
    desp["dur_pings_min"] = (desp.t_ultimo - desp.t_primero).dt.total_seconds() / 60
    desp["n_pings"] = desp.n_pings.fillna(0).astype(int)

    motivos = pd.Series("", index=desp.index)
    motivos[desp.origen != "AMBOS"] += "SIN_CRUCE|"
    motivos[desp.recorridofinalizado != "S"] += "NO_FINALIZADO|"
    motivos[desp.n_pings < MIN_PINGS] += "POCOS_PINGS|"
    motivos[~desp.dur_despacho_min.between(DUR_MIN, DUR_MAX)] += "DURACION|"
    ambos = desp.origen == "AMBOS"
    motivos[ambos & (desp.sentido != desp.sentido_recorrido)] += "SENTIDO_INCONSISTENTE|"
    desp["motivo_descarte"] = motivos.str.rstrip("|")
    desp["apto_calibracion"] = desp.motivo_descarte.eq("")

    pings.to_csv(OUT_DIR / "pings_041.csv", index=False)
    desp.sort_values(["sentido", "inicio"]).to_csv(OUT_DIR / "despachos_041.csv", index=False)

    print(f"Pings 041: {len(pings)} | validos {pings.valido.mean():.1%} | "
          f"usables para calibrar {pings.usable_calibracion.mean():.1%}")
    print("Banderas:", pings.quality_flags.replace("", "OK").value_counts().to_dict())
    print("Despachos por origen:", desp.origen.value_counts().to_dict())
    for s, g in desp.groupby("sentido"):
        apt = g[g.apto_calibracion]
        print(f"{s}: {len(g)} despachos, {len(apt)} aptos ({len(apt) / len(g):.0%}), "
              f"{apt.n_pings.sum()} pings aptos, {apt.placa.nunique()} placas")
    print("Motivos de descarte:",
          desp.motivo_descarte[~desp.apto_calibracion].str.split("|").explode()
          .value_counts().to_dict())


if __name__ == "__main__":
    main()
