# GTFS derivado del Metro de Medellin

Herramienta de la ingesta que vuelve utilizable el GTFS oficial del Metro para el motor de rutas.
El feed oficial mas reciente (2025, Datos Abiertos Metro de Medellin) tiene el calendario hasta
el 2025-12-31: sin extenderlo, OTP no encuentra servicios para fechas actuales.

## Principio

Igual que `tools/gtfs_alimentadoras`: **el feed oficial no se modifica.** Queda tal cual en
`ingestion/data/raw/gtfs/` (registrado en `infra/otp/versions.json`). El derivado va en
`ingestion/data/gtfs/<version>/` y todo lo que cambia queda como `ASSUMED` en `provenance.json`.

## Uso

Solo biblioteca estandar de Python (3.10 o superior). Requiere el feed fuente en la ruta de
`versions.json` (`py ..\routing_data\verificar_versiones.py`).

```cmd
py derivar_gtfs_metro.py config\metro_2025.json
```

El zip es determinista: regenerarlo da el mismo SHA-256, asi que quien tenga el feed oficial
puede reconstruirlo en lugar de recibirlo.

## Que cambia respecto al oficial

| Archivo | Cambio | `data_class` |
|---|---|---|
| `calendar.txt` | `end_date` de `Laboral`, `Sabado` y `Domingo-Festivo`: 2025-12-31 → 2027-12-31 | ASSUMED |
| `calendar_dates.txt` | Festivos de 2026 y 2027 (ley Emiliani, `festivos_colombia.py`) con la regla del oficial: sin `Laboral` (o `Sabado` si cae en sabado) y con `Domingo-Festivo`. Se quitan filas vacias | ASSUMED |
| `feed_info.txt` | Nuevo (el oficial no lo trae): version, vigencia, idioma | — |
| Demas archivos | Sin cambios (bytes del oficial) | OFFICIAL |

Supuesto principal: el Metro mantiene en 2026-2027 los horarios de 2025. Reemplazar este feed en
cuanto el Metro publique uno vigente.

## Resultado actual (`metro-2025-ext-2026.12.0`)

- 12 rutas del Metro (lineas A y B, tranvia, Metroplus 1, 2 y O, seis metrocables) y 110
  paradas. **No trae alimentadoras** (el GTFS 2024 si, pero con calendario hasta 2024-12-31) ni
  `pathways.txt` / `levels.txt`.
- Accesibilidad poco informativa: todas las paradas `wheelchair_boarding=1` y ningun viaje con
  `wheelchair_accessible`.
- Festivos: los calculados coinciden con los del feed oficial en 2018-2025 salvo `2022-03-22`
  (el oficial lo corre un dia; el festivo fue el 21) y `2024-11-08` (dia especial del feed, no
  festivo nacional). Ver `reporte.json`.
- Validador oficial de MobilityData (Docker `ghcr.io/mobilitydata/gtfs-validator`, 9.0.2):
  **0 errores**. Advertencias heredadas del oficial: 10 `duplicate_trips`, `stop_too_far_from_shape`
  (Cementerio Universal, linea O), `mixed_case_recommended_field` (`agency_name`),
  `missing_feed_contact_email_and_url`, y 2 `unsorted_stop_times` (informativo).

## Licencia

El feed oficial no tiene licencia asignada ("solicitar permiso"). Por eso `gtfs.zip` no se
versiona (`ingestion/data/.gitignore`): se versionan `provenance.json` y `reporte.json`, y el zip
se comparte por la ubicacion interna o se regenera. Pedir permiso al Metro antes de
redistribuirlo.
