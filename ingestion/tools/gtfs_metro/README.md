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
py derivar_gtfs_metro.py config\integrados_2024.json
```

El zip es determinista: regenerarlo da el mismo SHA-256, asi que quien tenga el feed oficial
puede reconstruirlo en lugar de recibirlo.

## Que cambia respecto al oficial

| Archivo | Cambio | `data_class` |
|---|---|---|
| `calendar.txt` | `end_date` de `Laboral`, `Sabado` y `Domingo-Festivo`: 2025-12-31 → 2027-12-31 | ASSUMED |
| `calendar_dates.txt` | Festivos de 2026 y 2027 (ley Emiliani, `festivos_colombia.py`) con la regla del oficial: sin `Laboral` (o `Sabado` si cae en sabado) y con `Domingo-Festivo`. Se quitan filas vacias | ASSUMED |
| `feed_info.txt` | Nuevo (el oficial no lo trae): version, vigencia, idioma | — |
| `stop_times.txt` | Desde 2026.12.1, `correcciones` de la configuracion: linea A a 44 min de punta a punta (metro) y parada final de C6011, C6012 y C6012A (integrados). Motivo y fuentes en `config/`; detalle en `reporte.json` | ASSUMED |
| `shapes.txt` | Desde 2026.12.2 (metro): sin el punto 225 de `L1_iti05` (linea 1 de Metroplus), que caia a mas de 7 km de sus vecinos | ASSUMED |
| Demas archivos | Sin cambios (bytes del oficial) | OFFICIAL |

Supuesto principal: el Metro mantiene en 2026-2027 los horarios de 2025. Reemplazar este feed en
cuanto el Metro publique uno vigente.

## Resultado actual (`metro-2025-ext-2026.12.2`)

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

## Rutas integradas del GTFS 2024 (`integrados-2024-ext-2026.12.1`)

El GTFS 2025 ya no trae las rutas integradas del Metro: buses de Masivo de Occidente (`C3xxx`,
occidente) y del Sistema Alimentador Oriental (`C6xxx`, nororiente). El de 2024 si, con
calendario hasta 2024-12-31. `config/integrados_2024.json` usa la opcion `filtro` para
conservar solo esas dos agencias y lo que usan sus rutas, y extiende el calendario igual que
arriba. Las filas conservadas no se modifican, salvo la parada final que se agrega a tres rutas.

- 45 rutas, 30.723 viajes, 1.424 paradas, 86 trazados. Sin transbordos (los del feed son del
  Metro). Las paradas no se comparten con el feed 2025: el cambio a pie entre bus y estacion lo
  calcula OTP por la calle.
- Accesibilidad: las 1.424 paradas vienen con `wheelchair_boarding=1` y ningun viaje con
  `wheelchair_accessible`. Parece un valor por defecto del feed, no un dato relevado.
- En `trips.txt` los `shape_id` traen espacios al final y en `shapes.txt` no; el filtro compara
  sin espacios.
- Validador de MobilityData: **0 errores**. Advertencias heredadas: 52 `duplicate_trips`, 581
  `stops_too_close`, `non_ascii_or_non_printable_char` (ids con tilde), 2
  `stop_too_far_from_shape`, entre otras.
- **Supuesto fuerte:** que las rutas sigan operando en 2026-2027 con los recorridos y horarios de
  2024. Confirmarlo con el Metro antes de usarlo fuera de la PoC. Por eso solo esta en el perfil
  `local-integrados`, no en `local`.

## Licencia

El feed oficial no tiene licencia asignada ("solicitar permiso"). Por eso `gtfs.zip` no se
versiona (`ingestion/data/.gitignore`): se versionan `provenance.json` y `reporte.json`, y el zip
se comparte por la ubicacion interna o se regenera. Pedir permiso al Metro antes de
redistribuirlo.
