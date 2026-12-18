# Fixture de la prueba T2: filtro de accesibilidad en transporte publico

**Que valida:** que OTP respete `wheelchair_boarding` (paradas) y `wheelchair_accessible`
(viajes) cuando la consulta pide silla de ruedas, con los dos perfiles de `router-config`.

**Criterio de decision (documento de alternativas, seccion 6):** si no filtra, complementar con
reglas propias en el post-proceso de journeys o descartar.

## Archivos

| Archivo | Contenido | Se edita a mano |
|---|---|---|
| `diseno.json` | Paradas y viajes con su accesibilidad, casos y resultados esperados por perfil | Si |
| `router-config.estricto.json` | `onlyConsiderAccessible: true` en viajes y paradas (comportamiento por defecto de OTP) | Si |
| `router-config.costos.json` | `onlyConsiderAccessible: false`, `unknownCost` 600 s, `inaccessibleCost` 3600 s | Si |
| `build-config.json` | Sin DEM a proposito (ver abajo) | Si |
| `gtfs.zip`, `viajes.json` | Generados por `scripts/generar_gtfs_t2.py` (zip determinista) | No |

## Construccion del fixture

Toma la ruta de `diseno.json` (`ruta: 041`) del feed base (`base`: el GTFS de alimentadoras),
deja solo esa ruta y usa su geometria real (39 paradas y trazado sobre calles del OSM fijado);
solo cambia la accesibilidad:

| Elemento | Valor |
|---|---|
| Parada 4 (`54155`) | `wheelchair_boarding=2` (no accesible, casos de abordaje) |
| Parada 7 (`53826`) | `wheelchair_boarding=2` (no accesible, casos de bajada) |
| Parada 19 (`53663`) | `wheelchair_boarding=0` (desconocida) |
| Resto (36 paradas) | `1` |
| Viajes `T2_ACC_*` | `wheelchair_accessible=1`, salidas 06:00-08:40 cada 20 min |
| Viajes `T2_NOACC_*` | `2`, salidas 12:00-14:40 |
| Viajes `T2_UNK_*` | `0`, salidas 17:00-19:40 |

Las ventanas no se cruzan: la hora de la consulta decide que clase de viaje esta disponible.

```cmd
py poc\routing\scripts\generar_gtfs_t2.py
```

Validador oficial de MobilityData: 0 errores; dos advertencias heredadas de la 041
(`missing_feed_contact_email_and_url`, `same_name_and_description_for_stop`).

## Casos (fecha de consulta 2027-01-13)

| Caso | Consulta | Estricto | Costos |
|---|---|---|---|
| C1 | P3 → P8, 07:00, sin silla | bus ACC, aborda P3, baja P8 | igual |
| C2 | P3 → P8, 07:00, **con** silla (control) | igual que C1 | igual |
| C3 | P3 → P8, 12:10, sin silla | bus NOACC | igual |
| C4 | P3 → P8, 12:10, con silla | ningun NOACC | sin exigencia |
| C5 | P3 → P8, 17:10, con silla | ningun UNK | bus UNK |
| C6 | P4 (no accesible) → P8, 07:00, sin silla | aborda en P4 | igual |
| C7 | P4 → P8, 07:00, con silla | bus, no aborda en P4 | bus |
| C8 | P3 → P7 (no accesible), 07:00, con silla | bus, no baja en P7 | bus |
| C9 | P19 (desconocida) → P26, 07:00, con silla | bus, no aborda en P19 | bus |

## Correrla en OTP

Un solo grafo (OSM fijado + este GTFS, feed `t2`) y dos arranques, uno por variante de
`router-config` (ver [`otp_local.py`](../../../../ingestion/tools/routing_data/README.md)):

```cmd
py ingestion\tools\routing_data\otp_local.py servir poc\routing\fixtures\gtfs-t2\perfil-otp.json --variante estricto
py ingestion\tools\routing_data\otp_local.py servir poc\routing\fixtures\gtfs-t2\perfil-otp.json --variante costos
```

En OTP los ids llevan el prefijo del feed: paradas `t2:54321`, viajes `t2:T2_ACC_0700`. Si el
perfil `local` esta corriendo, agregar `--puerto 8091`.

## Cuidados al correrla

- **Sin DEM.** Aranjuez tiene calles empinadas: con elevacion, `maxSlope` (8,3 %) puede cortar la
  caminata hacia las paradas y el resultado mezclaria la pendiente con el filtro de transporte.
  La pendiente se prueba aparte en T7.
- **C2 es el control.** Si C2 falla, el problema esta en la red peatonal de OSM (aceras o cruces
  marcados `wheelchair=no`), no en el filtro de transporte: revisar antes de leer C4 a C9.
- **Grafo solo con este GTFS** (y el OSM fijado), sin la 041 real ni el Metro, para que ningun
  otro servicio compita.
- Un perfil por arranque de OTP: `router-config.json` se lee al iniciar el servidor (si el
  cambio de perfil exige reiniciar, eso mismo responde parte de T1).

Hallazgo de diseno que la prueba confirmara: con el perfil estricto (el de OTP por defecto),
**las paradas y viajes con accesibilidad desconocida (`0`) quedan excluidos**. Hoy toda la 041
real tiene `0`: con silla, OTP no la usaria nunca.
