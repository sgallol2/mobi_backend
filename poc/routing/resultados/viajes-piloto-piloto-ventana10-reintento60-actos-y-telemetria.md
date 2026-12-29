# Resultado del grupo 2: viajes de la zona piloto (T14, cobertura de T11, p95)

Generado por `scripts/evaluar_viajes.py`; no editar a mano. Viajes y criterio en
[viajes/README.md](../viajes/README.md). De Google solo se guarda si cubre el viaje, no su respuesta.

- Corrida: 2026-12-28 17:09 UTC; viajes del 2027-01-13 (miercoles)
- OTP `2.8.1`, perfil `piloto`, router-config `piloto`, ventana de busqueda 10 min: OSM 2026-12-01, DEM, GTFS `metro-2025-ext-2026.12.1` (`9a2c862bd358`), `alimentadoras-2026.12.1` (`d34848b33bce`), `integrados-2024-ext-2026.12.1` (`587b5b53f18d`), `buses-oficiales-2026.12.2` (`f85604b1b1dc`)
- Google: no consultado (`--sin-google`)

## Cobertura (niveles 1 y 2, antes de la revision humana)

| Categoria | Viajes | OTP | OTP con silla | Google | Consenso |
|---|---|---|---|---|---|
| local | 6 | 6/6 | 6/6 | — | — |
| metro_a_sur | 5 | 2/5 | 1/5 | — | — |
| metro_a_norte | 2 | 0/2 | 0/2 | — | — |
| metro_b | 4 | 4/4 | 2/4 | — | — |
| metrocable | 4 | 4/4 | 4/4 | — | — |
| fuera_de_gtfs | 3 | 3/3 | 3/3 | — | — |
| a_pie_y_metro | 2 | 0/2 | 0/2 | — | — |
| **total** | 26 | 19/26 | 16/26 | — | — |

Tiempo de respuesta de OTP (local; solo el motor, sin post-proceso ni red; la meta del §3, 3 s, es del total):

| Consulta | Consultas | Mediana | p95 | Maximo | Sin respuesta en 60 s |
|---|---|---|---|---|---|
| sin silla | 26 | 0.19 s | **0.67 s** | 0.78 s | 0 |
| con silla | 26 | 0.76 s | **12.27 s** | 12.44 s | 0 |

## Segundo intento con 60 min

Solo los viajes sin itinerario dentro de los limites. Los tiempos de arriba suman los dos intentos.

| Consulta | Viajes que reintentan | Encontro ruta | Segundo intento, mediana | Maximo |
|---|---|---|---|---|
| sin silla | 12 | 5 (V03, V05, V07, V15, V23) | 0.30 s | 0.67 s |
| con silla | 12 | 2 (V05, V23); cortados: V07, V13, V16 | 8.18 s | 11.21 s |

## Por viaje

Mejor itinerario plausible de OTP (— si ninguno lo es); de Google, solo si cubre el viaje.

| Viaje | Categoria | Hora | OTP | OTP con silla | Google | Consenso |
|---|---|---|---|---|---|---|
| V01 Santa Cruz (CL 120 46-80) → Centro (CR 47 52-77) | local | 06:30 | bus C6011 + A (38 min, camina 900 m) | bus 023 (56 min, camina 142 m) | — | no |
| V02 Aranjuez (CL 92 50D-36) → Parque San Antonio | local | 07:30 | Metroplus 2 (31 min, camina 750 m) | bus C6021 + Metroplus 2 (33 min, camina 512 m) | — | no |
| V03 Aranjuez alto (CR 42B 94-57) → Aranjuez bajo (CL 88A 51B-62) | local | 12:30 | bus C6015A + bus C6003 (25 min, camina 539 m) | bus C6015A + bus C6003 (25 min, camina 539 m) | — | no |
| V04 Popular (CR 46 116-28) → Centro (CR 46 56-23) | local | 17:30 | bus C6011 + A (41 min, camina 1173 m) | bus 023 (59 min, camina 420 m) | — | no |
| V05 Santa Cruz (CR 50B 123-32) → Aranjuez (CR 52 82A-85) | local | 20:30 | bus 6 (22 min, camina 0 m) | bus 6 (22 min, camina 0 m) | — | no |
| V06 Aranjuez (CL 99 47-22) → Universidad de Antioquia | local | 07:00 | Metroplus 1 (30 min, camina 933 m) | bus C6012 + Metroplus 1 (33 min, camina 505 m) | — | no |
| V07 Santa Cruz (CL 120 46-80) → Centro Comercial Santafe | metro_a_sur | 06:30 | bus 023 + K + A (70 min, camina 1478 m) | — | — | no |
| V08 Aranjuez (CL 92 50D-36) → Hospital General de Medellin | metro_a_sur | 07:30 | bus 023 + A (36 min, camina 807 m) | bus C6021 + Metroplus 2 (42 min, camina 809 m) | — | no |
| V09 Popular (CR 46 116-28) → Clinica Las Americas del Sur | metro_a_sur | 12:30 | — | — | — | no |
| V10 Aranjuez (CR 49A x CL 94) → Parque de Envigado | metro_a_sur | 17:30 | — | — | — | no |
| V11 Aranjuez alto (CR 42B 94-57) → Centro Comercial Santafe | metro_a_sur | 20:30 | — | — | — | no |
| V12 Aranjuez (CL 92 50D-36) → Centro Comercial Puerta del Norte | metro_a_norte | 07:30 | — | — | — | no |
| V13 Santa Cruz (CR 50B 123-32) → Politecnico Colombiano sede Bello | metro_a_norte | 17:30 | — (WALKING_BETTER_THAN_TRANSIT) | — | — | no |
| V14 Aranjuez (CR 49A x CL 94) → Estadio Atanasio Girardot | metro_b | 17:30 | Metroplus 1 + B (40 min, camina 1024 m) | Metroplus 1 + bus 255A (59 min, camina 1223 m) | — | no |
| V15 Santa Cruz (CL 120 46-80) → Unidad Hospitalaria San Javier | metro_b | 07:30 | bus 023 + K + A + B (67 min, camina 1375 m) | — | — | no |
| V16 Aranjuez alto (CR 42B 94-57) → Mirador de la Comuna 13 | metro_b | 12:30 | bus C6015A + Metroplus 1 + B + bus 225i-1 (81 min, camina 1315 m) | — | — | no |
| V17 Aranjuez (CR 52 82A-85) → Unicentro Medellin | metro_b | 12:30 | bus 023 + Metroplus 1 (46 min, camina 1338 m) | bus 023 + Metroplus 1 (46 min, camina 1340 m) | — | no |
| V18 Santa Cruz (CL 120 46-80) → Estacion Santo Domingo (K) | metrocable | 07:30 | bus C6011 + K (19 min, camina 631 m) | bus 6 + A + K (67 min, camina 784 m) | — | no |
| V19 Aranjuez (CL 92 50D-36) → Estacion Doce de Octubre (P) | metrocable | 17:30 | A + P (29 min, camina 1128 m) | bus 6 + A + P (46 min, camina 634 m) | — | no |
| V20 Popular (CR 46 116-28) → Estacion Juan XXIII (J) | metrocable | 12:30 | K + A + B + J (52 min, camina 1049 m) | bus 023 + bus 250M + bus 255A + J (141 min, camina 604 m) | — | no |
| V21 Aranjuez (CR 49A x CL 94) → Estacion Villa Sierra (H) | metrocable | 07:30 | Metroplus 2 + T-A + H (43 min, camina 593 m) | Metroplus 2 + T-A + H (43 min, camina 593 m) | — | no |
| V22 Aranjuez (CL 92 50D-36) → Universidad de Medellin | fuera_de_gtfs | 07:30 | Metroplus 1 (55 min, camina 794 m) | bus 023 + Metroplus 1 (50 min, camina 353 m) | — | no |
| V23 Santa Cruz (CR 50B 123-32) → Hospital Pablo Tobon Uribe | fuera_de_gtfs | 12:30 | bus 6 + A + Metroplus O (45 min, camina 1254 m) | bus 6 + bus 309 (58 min, camina 106 m) | — | no |
| V24 Aranjuez alto (CR 42B 94-57) → Parque Biblioteca La Quintana | fuera_de_gtfs | 17:30 | Metroplus 1 + bus 260T (66 min, camina 1431 m) | bus C6015A + bus 260T (69 min, camina 1003 m) | — | no |
| V25 Aranjuez (CR 52 82A-85) → Centro Comercial Santafe | a_pie_y_metro | 17:30 | — | — | — | no |
| V26 Sevilla (CR 55 65-108) → Clinica Las Americas del Sur | a_pie_y_metro | 07:30 | — | — | — | no |

Sin Google no se aplica el limite de duracion (doble del otro motor); los demas criterios si.
