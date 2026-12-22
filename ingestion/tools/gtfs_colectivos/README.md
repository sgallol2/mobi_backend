# GTFS derivado de los buses colectivos de Medellin (PoC)

Herramienta de la ingesta que adapta para OTP el GTFS comunitario de los buses colectivos de
Medellin, [ColombiaTransit/gtfs-medellin-colectivos](https://github.com/ColombiaTransit/gtfs-medellin-colectivos)
(feed unificado de la release `latest`). No hay un GTFS oficial de estos buses.

**Solo para la PoC.** El feed no es oficial ni tiene licencia; varias frecuencias son provisionales,
de fichas de 2015 o intervalos maximos legales, y 88 rutas solo tienen recorrido. Sirve para medir
cuanto suben la cobertura los buses urbanos, no para produccion.

## Principio

Igual que `tools/gtfs_metro`: **el feed fuente no se modifica.** Queda tal cual en
`ingestion/data/raw/gtfs/` (registrado en `infra/otp/versions.json` con
`routing_data/registrar_gtfs.py`). El derivado va en `ingestion/data/gtfs/<version>/`.

## Uso

```cmd
py ..\routing_data\registrar_gtfs.py colectivos-colombiatransit <zip descargado> --fecha 2026-12-21 --fuente "..."
py derivar_gtfs_colectivos.py config\colectivos_colombiatransit.json
```

El zip derivado es determinista (mismo SHA-256 al regenerarlo).

## Que cambia respecto al fuente

| Cambio | Por que |
|---|---|
| Se quitan nuestras alimentadoras (022, 023, 024 Oriental, 041 izquierda, 042), reconocidas por el id de ArcGIS al final del `route_id` (`aranjuez_90210`), con sus viajes, frecuencias y tarifas | Ya estan en `alimentadoras-*` calibradas con telemetria; el fuente usa intervalos maximos legales |
| Se quitan las paradas sin viajes | El fuente las trae (551) por las rutas solo espaciales |
| `feed_info.txt`: version y publicador del derivado | La version del fuente queda en `provenance.json` |

## Resultado actual (`colectivos-ct-2026.12.0`)

- Fuente: `feed_version` 2026-12-21, 37 agencias, 305 rutas. Derivado: 36 agencias, 300 rutas
  (212 con viajes), 4.602 paradas. Calendario 2026-01-01 a 2027-12-31 (no hace falta
  extenderlo), con festivos.
- Trae las rutas integradas C3 y C6 de las capas del Metro de 2026 (agencias `mdo` y `sao6`): por
  eso el perfil `local-colectivos` no usa `integrados-2024-ext`.
- No trae: rutas integradas del sur (`C5xxx`), buses de otros municipios (Bello, Envigado,
  Itagui).
- Sin datos de accesibilidad (`wheelchair_boarding` y `wheelchair_accessible` ausentes).
- Validador de MobilityData: **0 errores**. Advertencias: 2.133 `missing_recommended_field`,
  112 `stops_too_close`, 28 `stop_too_far_from_shape`, 24 `route_short_name_too_long`, entre otras.

## Licencia

El repositorio fuente no declara licencia. `gtfs.zip` no se versiona (`ingestion/data/.gitignore`):
se versionan `provenance.json` y `reporte.json`. Antes de cualquier uso fuera de la PoC hay que
pedir permiso a ColombiaTransit o rehacerlo desde las fuentes oficiales que usa (capas ArcGIS de
la Secretaria de Movilidad y del Metro, resoluciones en la Gaceta Oficial).
