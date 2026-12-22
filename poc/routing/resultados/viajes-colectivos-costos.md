# Resultado del grupo 2: viajes de la zona piloto (T14, cobertura de T11, p95)

Generado por `scripts/evaluar_viajes.py`; no editar a mano. Viajes y criterio en
[viajes/README.md](../viajes/README.md). De Google solo se guarda si cubre el viaje, no su respuesta.

- Corrida: 2026-12-21 20:44 UTC; viajes del 2027-01-13 (miercoles)
- OTP `2.8.1`, perfil `local-colectivos`, router-config `costos`: OSM 2026-12-01, DEM, GTFS `metro-2025-ext-2026.12.0` (`95f4e1b666e0`), `alimentadoras-2026.12.1` (`d34848b33bce`), `colectivos-ct-2026.12.0` (`08a6499f6cea`)
- Google: no consultado (`--sin-google`)

## Cobertura (niveles 1 y 2, antes de la revision humana)

| Categoria | Viajes | OTP | OTP con silla | Google | Consenso |
|---|---|---|---|---|---|
| local | 6 | 6/6 | 6/6 | — | — |
| metro_a_sur | 5 | 3/5 | 3/5 | — | — |
| metro_a_norte | 2 | 0/2 | 0/2 | — | — |
| metro_b | 4 | 4/4 | 2/4 | — | — |
| metrocable | 4 | 4/4 | 3/4 | — | — |
| fuera_de_gtfs | 3 | 3/3 | 2/3 | — | — |
| a_pie_y_metro | 2 | 1/2 | 1/2 | — | — |
| **total** | 26 | 21/26 | 17/26 | — | — |

Tiempo de respuesta de OTP (local; solo el motor, sin post-proceso ni red; la meta del §3, 3 s, es del total):

| Consulta | Consultas | Mediana | p95 | Maximo | Sin respuesta en 60 s |
|---|---|---|---|---|---|
| sin silla | 26 | 0.50 s | **2.16 s** | 4.51 s | 0 |
| con silla | 26 | 4.47 s | **60.03 s** | 60.03 s | 6 |

## Por viaje

Mejor itinerario plausible de cada motor (— si ninguno lo es).

| Viaje | Categoria | Hora | OTP | OTP con silla | Google | Consenso |
|---|---|---|---|---|---|---|
| V01 Santa Cruz (CL 120 46-80) → Centro (CR 47 52-77) | local | 06:30 | bus 011 + A (41 min, camina 1112 m) | bus 023 (56 min, camina 142 m) | — | no |
| V02 Aranjuez (CL 92 50D-36) → Parque San Antonio | local | 07:30 | bus 041D (29 min, camina 245 m) | bus 041D (29 min, camina 245 m) | — | no |
| V03 Aranjuez alto (CR 42B 94-57) → Aranjuez bajo (CL 88A 51B-62) | local | 12:30 | bus 041D (29 min, camina 576 m) | bus 041D (29 min, camina 576 m) | — | no |
| V04 Popular (CR 46 116-28) → Centro (CR 46 56-23) | local | 17:30 | bus 011 + A (42 min, camina 1385 m) | bus 023 (59 min, camina 420 m) | — | no |
| V05 Santa Cruz (CR 50B 123-32) → Aranjuez (CR 52 82A-85) | local | 20:30 | bus 6 (18 min, camina 0 m) | bus 6 (18 min, camina 0 m) | — | no |
| V06 Aranjuez (CL 99 47-22) → Universidad de Antioquia | local | 07:00 | Metroplus 1 (30 min, camina 933 m) | bus 023 + Metroplus 1 (34 min, camina 553 m) | — | no |
| V07 Santa Cruz (CL 120 46-80) → Centro Comercial Santafe | metro_a_sur | 06:30 | bus 011 + A + bus 130i (61 min, camina 1043 m) | bus 023 + Metroplus 1 + bus 304 (107 min, camina 717 m) | — | no |
| V08 Aranjuez (CL 92 50D-36) → Hospital General de Medellin | metro_a_sur | 07:30 | bus 023 + A (32 min, camina 807 m) | bus 023 + bus 255A + A (37 min, camina 1175 m) | — | no |
| V09 Popular (CR 46 116-28) → Clinica Las Americas del Sur | metro_a_sur | 12:30 | — | — (TIEMPO_AGOTADO) | — | no |
| V10 Aranjuez (CR 49A x CL 94) → Parque de Envigado | metro_a_sur | 17:30 | — | — | — | no |
| V11 Aranjuez alto (CR 42B 94-57) → Centro Comercial Santafe | metro_a_sur | 20:30 | bus 37 - 39 + A + bus 130i (66 min, camina 1071 m) | bus 041 + Metroplus 2 + bus 130 (91 min, camina 881 m) | — | no |
| V12 Aranjuez (CL 92 50D-36) → Centro Comercial Puerta del Norte | metro_a_norte | 07:30 | — | — | — | no |
| V13 Santa Cruz (CR 50B 123-32) → Politecnico Colombiano sede Bello | metro_a_norte | 17:30 | — (WALKING_BETTER_THAN_TRANSIT) | — (TIEMPO_AGOTADO) | — | no |
| V14 Aranjuez (CR 49A x CL 94) → Estadio Atanasio Girardot | metro_b | 17:30 | Metroplus 1 + B (40 min, camina 1024 m) | Metroplus 1 + bus 315 (47 min, camina 1245 m) | — | no |
| V15 Santa Cruz (CL 120 46-80) → Unidad Hospitalaria San Javier | metro_b | 07:30 | bus 023 + K + A + B (62 min, camina 1375 m) | — | — | no |
| V16 Aranjuez alto (CR 42B 94-57) → Mirador de la Comuna 13 | metro_b | 12:30 | bus 015A + A + B + bus 225i-1 (70 min, camina 1225 m) | — (TIEMPO_AGOTADO) | — | no |
| V17 Aranjuez (CR 52 82A-85) → Unicentro Medellin | metro_b | 12:30 | bus 041D + A + bus 195 (33 min, camina 272 m) | bus 041D + bus 195 (39 min, camina 275 m) | — | no |
| V18 Santa Cruz (CL 120 46-80) → Estacion Santo Domingo (K) | metrocable | 07:30 | K (23 min, camina 1076 m) | bus 6 + A + K (59 min, camina 784 m) | — | no |
| V19 Aranjuez (CL 92 50D-36) → Estacion Doce de Octubre (P) | metrocable | 17:30 | A + P (28 min, camina 1128 m) | bus 6 + A + P (41 min, camina 634 m) | — | no |
| V20 Popular (CR 46 116-28) → Estacion Juan XXIII (J) | metrocable | 12:30 | K + A + B + J (47 min, camina 1049 m) | — (TIEMPO_AGOTADO) | — | no |
| V21 Aranjuez (CR 49A x CL 94) → Estacion Villa Sierra (H) | metrocable | 07:30 | Metroplus 2 + T-A + H (43 min, camina 593 m) | Metroplus 2 + T-A + H (43 min, camina 593 m) | — | no |
| V22 Aranjuez (CL 92 50D-36) → Universidad de Medellin | fuera_de_gtfs | 07:30 | Metroplus 1 (55 min, camina 794 m) | bus 023 + Metroplus 1 (50 min, camina 353 m) | — | no |
| V23 Santa Cruz (CR 50B 123-32) → Hospital Pablo Tobon Uribe | fuera_de_gtfs | 12:30 | bus 6 + bus 260i (52 min, camina 1298 m) | bus 6 + bus 260i (52 min, camina 1298 m) | — | no |
| V24 Aranjuez alto (CR 42B 94-57) → Parque Biblioteca La Quintana | fuera_de_gtfs | 17:30 | bus 015A + bus 254iB_TV 73 (62 min, camina 856 m) | — (TIEMPO_AGOTADO) | — | no |
| V25 Aranjuez (CR 52 82A-85) → Centro Comercial Santafe | a_pie_y_metro | 17:30 | bus 041D + A + bus 130i (40 min, camina 472 m) | bus 041D + Metroplus 1 + bus 304 (76 min, camina 711 m) | — | no |
| V26 Sevilla (CR 55 65-108) → Clinica Las Americas del Sur | a_pie_y_metro | 07:30 | — | — (TIEMPO_AGOTADO) | — | no |

Sin Google no se aplica el limite de duracion (doble del otro motor); los demas criterios si.
