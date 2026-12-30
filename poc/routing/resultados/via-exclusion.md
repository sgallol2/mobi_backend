# Puntos intermedios y exclusiones en OTP 2.8.1

Generado por `scripts/evaluar_via_exclusion.py`. Fecha de consulta 2027-01-13, grafo de `infra/otp/grafo.json`.

## Puntos intermedios (`via`)

| Caso | Sin silla | En silla |
|---|---|---|
| Subir o bajar en San Antonio A (V25) | OK, 3 itinerarios, 0.3 s | OK, 5 itinerarios, 1.0 s |
| Solo pasar por San Antonio A (V25) | OK, 4 itinerarios, 0.1 s | OK, 5 itinerarios, 1.4 s |
| Hospital y luego San Antonio A (V07) | OK, 5 itinerarios, 0.6 s | OK, 5 itinerarios, 6.0 s |
| Parque Berrio por coordenada, 15 min de parada (V25) | OK, 3 itinerarios, 0.3 s | OK, 5 itinerarios, 1.1 s |
| Control: el mismo punto sin parada (debe esperar menos) (V25) | OK, 3 itinerarios, 0.4 s | OK, 5 itinerarios, 1.0 s |

## Exclusiones por solicitud

| Que se excluye | API | OTP dice admitirlo | Se cumple |
|---|---|---|---|
| Ruta `metro:LA` | GTFS | si | si |
| Agencia `metro:MTRO_MED` | GTFS | si | si |
| Un viaje concreto (`banned.serviceJourneys`) | Transmodel | si | si |
| Parada `metro:CAR` (`banned.quays`) | Transmodel | no | **no** |
| Parada `metro:CAR` (`banned.quaysHard`) | Transmodel | no | **no** |

## Parada fuera de servicio

| | Casos | Resuelto con las alternativas ya pedidas | Resuelto con la segunda consulta | Sin transporte | Minutos extra (mediana / p95) | p95 segunda consulta |
|---|---|---|---|---|---|---|
| Sin silla | 90 | 51 | 32 | 7 | 9 / 53 | 0.3 s |
| En silla | 105 | 65 | 31 | 9 | 6 / 32 | 2.9 s |

Cuenta como resuelto cualquier itinerario con transporte que no suba ni baje en la parada, aunque sea mucho mas
largo: mide si hay salida, no si es comoda. Subir y bajar en paradas distintas de una misma estacion son casos aparte.

Casos sin transporte tras excluir las rutas:

| Viaje | Silla | Parada cerrada | Rutas excluidas | Aparece con ventana de 60 min |
|---|---|---|---|---|
| V05 | no | `metro:ACE` | metro:LA | si |
| V05 | no | `metro:CAR` | metro:LA | si |
| V11 | no | `integrados:S174BA` | integrados:C6015A | si |
| V11 | no | `integrados:SPDA` | integrados:C6015A | si |
| V12 | no | `metro:TRI` | metro:LA | no |
| V12 | no | `metro:NIQ` | metro:LA | no |
| V23 | no | `metro:ACE` | metro:LA | si |
| V03 | si | `integrados:S174BA` | integrados:C6015A | si |
| V03 | si | `integrados:S493A` | integrados:C6015A | si |
| V03 | si | `integrados:S371` | integrados:C6003 | si |
| V03 | si | `integrados:COMF` | integrados:C6003 | si |
| V07 | si | `metro:ARA` | metro:L1 | no |
| V09 | si | `metro:ARA` | metro:L1 | no |
| V10 | si | `metro:ITA` | metro:LA | no |
| V12 | si | `metro:NIQ` | metro:LA | no |
| V14 | si | `metro:ARA` | metro:L1 | si |
