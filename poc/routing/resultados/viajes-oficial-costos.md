# Resultado del grupo 2: viajes de la zona piloto (T14, cobertura de T11, p95)

Generado por `scripts/evaluar_viajes.py`; no editar a mano. Viajes y criterio en
[viajes/README.md](../viajes/README.md). De Google solo se guarda si cubre el viaje, no su respuesta.

- Corrida: 2026-12-22 17:14 UTC; viajes del 2027-01-13 (miercoles)
- OTP `2.8.1`, perfil `local-oficial`, router-config `costos`, ventana de busqueda elegida por OTP: OSM 2026-12-01, DEM, GTFS `metro-2025-ext-2026.12.0` (`95f4e1b666e0`), `alimentadoras-2026.12.1` (`d34848b33bce`), `integrados-2024-ext-2026.12.0` (`67f7392da0c1`), `buses-oficiales-2026.12.1` (`a41edb49256c`)
- Google: no consultado (`--sin-google`)

## Cobertura (niveles 1 y 2, antes de la revision humana)

| Categoria | Viajes | OTP | OTP con silla | Google | Consenso |
|---|---|---|---|---|---|
| local | 6 | 6/6 | 6/6 | — | — |
| metro_a_sur | 5 | 2/5 | 1/5 | — | — |
| metro_a_norte | 2 | 0/2 | 0/2 | — | — |
| metro_b | 4 | 4/4 | 2/4 | — | — |
| metrocable | 4 | 4/4 | 4/4 | — | — |
| fuera_de_gtfs | 3 | 2/3 | 3/3 | — | — |
| a_pie_y_metro | 2 | 0/2 | 0/2 | — | — |
| **total** | 26 | 18/26 | 16/26 | — | — |

Tiempo de respuesta de OTP (local; solo el motor, sin post-proceso ni red; la meta del §3, 3 s, es del total):

| Consulta | Consultas | Mediana | p95 | Maximo | Sin respuesta en 60 s |
|---|---|---|---|---|---|
| sin silla | 26 | 0.32 s | **0.91 s** | 1.20 s | 0 |
| con silla | 26 | 2.40 s | **39.21 s** | 43.38 s | 0 |

## Por viaje

Mejor itinerario plausible de cada motor (— si ninguno lo es).

| Viaje | Categoria | Hora | OTP | OTP con silla | Google | Consenso |
|---|---|---|---|---|---|---|
| V01 Santa Cruz (CL 120 46-80) → Centro (CR 47 52-77) | local | 06:30 | bus C6011 + A (38 min, camina 1112 m) | bus 023 (56 min, camina 142 m) | — | no |
| V02 Aranjuez (CL 92 50D-36) → Parque San Antonio | local | 07:30 | bus 023 + A (29 min, camina 590 m) | bus C6021 + Metroplus 2 (33 min, camina 512 m) | — | no |
| V03 Aranjuez alto (CR 42B 94-57) → Aranjuez bajo (CL 88A 51B-62) | local | 12:30 | bus C6018 (26 min, camina 1125 m) | bus C6015A + bus C6003 (25 min, camina 539 m) | — | no |
| V04 Popular (CR 46 116-28) → Centro (CR 46 56-23) | local | 17:30 | bus C6011 + A (38 min, camina 1385 m) | bus 023 (59 min, camina 420 m) | — | no |
| V05 Santa Cruz (CR 50B 123-32) → Aranjuez (CR 52 82A-85) | local | 20:30 | bus 6 (26 min, camina 0 m) | bus 6 (26 min, camina 0 m) | — | no |
| V06 Aranjuez (CL 99 47-22) → Universidad de Antioquia | local | 07:00 | Metroplus 1 (30 min, camina 933 m) | bus C6012 + Metroplus 1 (32 min, camina 505 m) | — | no |
| V07 Santa Cruz (CL 120 46-80) → Centro Comercial Santafe | metro_a_sur | 06:30 | bus 023 + K + A (62 min, camina 1478 m) | — | — | no |
| V08 Aranjuez (CL 92 50D-36) → Hospital General de Medellin | metro_a_sur | 07:30 | bus 023 + A (33 min, camina 807 m) | bus C6021 + Metroplus 2 (42 min, camina 809 m) | — | no |
| V09 Popular (CR 46 116-28) → Clinica Las Americas del Sur | metro_a_sur | 12:30 | — | — | — | no |
| V10 Aranjuez (CR 49A x CL 94) → Parque de Envigado | metro_a_sur | 17:30 | — | — | — | no |
| V11 Aranjuez alto (CR 42B 94-57) → Centro Comercial Santafe | metro_a_sur | 20:30 | — | — | — | no |
| V12 Aranjuez (CL 92 50D-36) → Centro Comercial Puerta del Norte | metro_a_norte | 07:30 | — | — | — | no |
| V13 Santa Cruz (CR 50B 123-32) → Politecnico Colombiano sede Bello | metro_a_norte | 17:30 | — (WALKING_BETTER_THAN_TRANSIT) | — | — | no |
| V14 Aranjuez (CR 49A x CL 94) → Estadio Atanasio Girardot | metro_b | 17:30 | Metroplus 1 + B (40 min, camina 1024 m) | Metroplus 1 + bus 255A (59 min, camina 1223 m) | — | no |
| V15 Santa Cruz (CL 120 46-80) → Unidad Hospitalaria San Javier | metro_b | 07:30 | bus 023 + K + A + B (63 min, camina 1375 m) | — | — | no |
| V16 Aranjuez alto (CR 42B 94-57) → Mirador de la Comuna 13 | metro_b | 12:30 | bus C6015A + Metroplus 1 + B + bus 225i-1 (81 min, camina 1315 m) | — | — | no |
| V17 Aranjuez (CR 52 82A-85) → Unicentro Medellin | metro_b | 12:30 | bus 023 + Metroplus 1 (46 min, camina 1338 m) | bus 023 + Metroplus 1 (46 min, camina 1340 m) | — | no |
| V18 Santa Cruz (CL 120 46-80) → Estacion Santo Domingo (K) | metrocable | 07:30 | bus C6011 + K (19 min, camina 631 m) | bus 023 + A + K (64 min, camina 856 m) | — | no |
| V19 Aranjuez (CL 92 50D-36) → Estacion Doce de Octubre (P) | metrocable | 17:30 | A + P (28 min, camina 1128 m) | bus 6 + A + P (47 min, camina 875 m) | — | no |
| V20 Popular (CR 46 116-28) → Estacion Juan XXIII (J) | metrocable | 12:30 | K + A + B + J (47 min, camina 1049 m) | bus 023 + bus 250M + bus 255A + J (140 min, camina 372 m) | — | no |
| V21 Aranjuez (CR 49A x CL 94) → Estacion Villa Sierra (H) | metrocable | 07:30 | Metroplus 2 + T-A + H (43 min, camina 593 m) | Metroplus 2 + T-A + H (43 min, camina 593 m) | — | no |
| V22 Aranjuez (CL 92 50D-36) → Universidad de Medellin | fuera_de_gtfs | 07:30 | Metroplus 1 (55 min, camina 794 m) | bus 023 + Metroplus 1 (50 min, camina 353 m) | — | no |
| V23 Santa Cruz (CR 50B 123-32) → Hospital Pablo Tobon Uribe | fuera_de_gtfs | 12:30 | — | bus 6 + bus 309 (64 min, camina 106 m) | — | no |
| V24 Aranjuez alto (CR 42B 94-57) → Parque Biblioteca La Quintana | fuera_de_gtfs | 17:30 | Metroplus 1 + bus 260T (66 min, camina 1431 m) | bus C6015A + bus 260T (69 min, camina 1003 m) | — | no |
| V25 Aranjuez (CR 52 82A-85) → Centro Comercial Santafe | a_pie_y_metro | 17:30 | — | — | — | no |
| V26 Sevilla (CR 55 65-108) → Clinica Las Americas del Sur | a_pie_y_metro | 07:30 | — | — | — | no |

Sin Google no se aplica el limite de duracion (doble del otro motor); los demas criterios si.
