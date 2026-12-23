# Prueba T1: perfiles de accesibilidad por solicitud o fijos en el servidor

**Que valida:** si OTP acepta perfiles de accesibilidad distintos en cada solicitud o solo uno fijo
en el servidor (`router-config`).

**Criterio de decision (documento de alternativas, seccion 6):** si hace falta mas de un perfil
de servidor, varias instancias o MOTIS.

## Archivos

| Archivo | Contenido |
|---|---|
| `diseno.json` | Mapa de cada campo de `users.accessibility_profile` a OTP, lugares, casos y resultados esperados (escritos antes de correr OTP) |
| `perfil-otp.json` | Grafo real (OSM, DEM, Metro y alimentadoras) y tres variantes de `router-config` |
| `router-config.base.json` | Igual a [`infra/otp/config/router-config.json`](../../../../infra/otp/config/router-config.json): accesibilidad por defecto de OTP (estricto, `maxSlope` 8,3 %) |
| `router-config.costos.json` | Lo desconocido y lo no accesible se penaliza (600 s y 3600 s) en vez de excluirse |
| `router-config.pendiente-5.json` | `maxSlope` 5 % |

La consulta esta en [`queries/t1-plan.graphql`](../../queries/t1-plan.graphql). Para correrla
(construye el grafo la primera vez, ~4 min; levanta y detiene OTP en el puerto 8091):

```cmd
py poc\routing\scripts\evaluar_t1.py
```

## Que acepta OTP 2.8.1 por solicitud

Revisado en el esquema de la API GTFS GraphQL (`planConnection`), de la API Transmodel (`trip`)
y del `plan` obsoleto; los casos lo comprueban en la practica.

| Campo del perfil (`accessibility_profile`) | En OTP | Por solicitud | Caso |
|---|---|---|---|
| `mobility_aid`, `step_free_required` | `preferences.accessibility.wheelchair.enabled` | Si, solo activar o desactivar | A4 |
| (que tan estricto es el filtro) | `wheelchairAccessibility.trip/stop`: `onlyConsiderAccessible`, `unknownCost`, `inaccessibleCost` | **No**, `router-config` | B1, B2 |
| `max_slope_pct` | `wheelchairAccessibility.maxSlope` | **No**, `router-config` | B1, B3 |
| `max_walk_m` | No hay limite por distancia (`maxWalkDistance` "Does nothing"). Se aproxima con `walk.speed` y `walk.reluctance` | Aproximado | A1 |
| `max_transfers` | `transit.transfer.maximumTransfers` | Si | A2 |
| `transfer_time_factor` | `transit.transfer.slack` (el factor se traduce a una duracion) | Si | A3 |
| `avoid_crowding` | Sin equivalente (no hay datos de ocupacion) | — | — |
| `needs_audio_guidance` | No afecta la ruta (presentacion en la app) | — | — |

La API Transmodel tampoco acepta costos ni pendiente; su `wheelchairAccessible` dice "not
implemented for the transit yet".

## Resultado (2026-12-18, OTP 2.8.1)

[Detalle](../../resultados/t1.md). **6 de 7 evaluaciones cumplen**; la que falla es un error del
diseno, no de OTP:

- **A1 (velocidad de caminata):** OTP aplica la velocidad enviada: con 0,65 m/s la caminata
  efectiva baja a 0,31-0,45 m/s y OTP cambia de ruta (la 041 con 454 m a pie en vez del Metroplus
  con 1,3-1,5 km). **Falla el umbral del diseno**, no el parametro: con el DEM, a 1,3 m/s en
  plano la caminata efectiva es 0,98-1,17 m/s por las pendientes, y el umbral esperado (>= 1,1)
  no lo considero. Se deja como esta (los esperados no se corrigen despues de correr).
- **A2, A3:** `maximumTransfers = 0` deja solo itinerarios directos. Con `slack` de 10 min
  desaparecen los transbordos L1 + LA de 7-8 min de espera.
- **A5:** 32 consultas en paralelo con perfiles distintos devuelven lo mismo que una a una: un
  servidor atiende perfiles distintos en lo que se envia por solicitud.
- **B1:** `unknownCost`, `maxSlope` y `onlyConsiderAccessible` por solicitud se rechazan ("contains
  a field not in 'WheelchairPreferencesInput'").
- **B2, B3:** solo cambian reiniciando con otro `router-config` (11-15 s de carga del grafo; 0,9 a
  1,7 GB de memoria tras las consultas). Con `maxSlope` 5 % la ruta a pie en silla cambia (2.805 m
  frente a 2.973 m); el sentido del cambio no se evaluo (observado).

Hallazgos:

1. **Con los datos actuales, una persona en silla no recibe transporte publico con el filtro por
   defecto (A4)**: los viajes del Metro no declaran `wheelchair_accessible` y las paradas de las
   alimentadoras son desconocidas, asi que el filtro estricto los excluye y solo queda ir a pie
   (5,9 km). Con costos (B2) vuelven a aparecer la 041 y la linea A, penalizadas. Hay que completar
   `wheelchair_accessible` del Metro (con fuente) o usar costos.
2. **La pendiente maxima es por usuario en nuestro modelo (`max_slope_pct`) pero por servidor en
   OTP.** Opciones: una sola instancia con la pendiente por defecto y el limite personal en el
   post-proceso de journeys (con la elevacion de los tramos a pie); una instancia por rango de
   pendiente (cada una con su memoria); o MOTIS.
3. **`max_walk_m` no tiene equivalente exacto**: se envian `walk.speed`/`walk.reluctance` y el
   limite de distancia se aplica en el post-proceso.
