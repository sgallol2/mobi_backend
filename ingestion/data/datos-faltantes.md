# Datos faltantes y supuestos

Que datos de transporte faltan, donde conseguirlos y con que supuesto se cubren mientras tanto.
Estado al 2026-12-22. El detalle por ruta esta en
[rutas-por-conseguir.csv](../../poc/routing/viajes/rutas-por-conseguir.csv).

**Alcance:** barrios de la zona piloto (a 400 m de las alimentadoras 022, 023, 024, 041 y 042) mas las
rutas que conectan con los destinos de los 26 viajes: 52 rutas. Es una propuesta de trabajo; el
proyecto no tiene un territorio de cobertura definido.

## Que falta y donde conseguirlo

| Dato | Rutas | Donde conseguirlo | Estado |
|---|---|---|---|
| Horario y frecuencia de buses colectivos | 26 | Telemetria de las demas empresas (Secretaria de Movilidad); si no, las resoluciones de abajo, que dan intervalos maximos legales | Sin pedir |
| Horario y frecuencia de alimentadoras C6 | 18 | Metro de Medellin (GTFS actualizado u horarios) | Sin pedir |
| Horario de 255A y una 37-39, sin acto conocido | 2 | Secretaria de Movilidad | Sin pedir |
| Recorrido, paradas y horario de las integradas del sur | 2 | AMVA, Alcaldia de Envigado o las empresas Cootrasenvi, Santra y Sotrames | Sin pedir |
| Recorrido, paradas y horario del bus de Bello | 1 | Alcaldia de Bello o las empresas Bellanita y Hatoviejo | Sin pedir |
| 130i: permiso de uso y horario vigente | 1 | Autobuses El Poblado Laureles (publica recorrido y paradas en autopobla.com.co) | Sin pedir |
| Operacion de sabados, domingos y festivos | todas las de bus | La misma telemetria o resoluciones (la muestra actual tiene 1 sabado y 2 domingos o festivos) | Sin pedir |
| Accesibilidad de paraderos | todas las de bus | Secretaria de Movilidad o levantamiento en campo | Sin pedir |
| Accesibilidad de los buses | todas las de bus | Empresas operadoras (hay 44 placas por confirmar en `raw/flota/`) | Sin confirmar |
| Accesibilidad de los trenes y cables (`wheelchair_accessible`) | lineas del Metro | Metro de Medellin | Sin pedir |

La 041D y la 24 (Playon de los Comuneros) no estan en la tabla: tienen recorrido oficial y horario
observado.

### Resoluciones por buscar en la Gaceta Oficial

Las cita el feed de ColombiaTransit; no se han leido los actos.

| Acto | Rutas |
|---|---|
| Res. 202550088689 de 2025 | 250M, 260BR, 260C, 260CL, 260T, 260i |
| Res. 202550076162 de 2025 | 254i, 254iB, 263, 263i, 270i, 283i |
| Res. 202650052364 de 2026 (Gaceta 5871) | 056, 057, 060, 069 |
| Res. 202550079848 de 2025 | 225i |
| Res. 202650052363 de 2026 (Gaceta 5859) | 006 |
| Res. 202550076150 de 2025 | 309 |
| Res. 1043 de 2015 | 031 P-C, 031 P-F, 51-52 CV-O |
| Gaceta 4325 | 37-39 Ferrocarril Minorista, 51-52 CV-C, 51-52 CV-F |
| Res. 539 de 2015 (Gaceta 4317) | 300 |
| Res. 2601 de 2015 (Gaceta 4344) | 130i |

## Supuestos propuestos

Aun no estan aplicados. Cada uno debe quedar como `ASSUMED` en `provenance.json` y se reemplaza cuando
llegue el dato. No se toma ningun horario de ColombiaTransit.

| Dato | Supuesto | De donde sale |
|---|---|---|
| Horario de servicio | 04:00 a 21:00 | Mediana de las 8 variantes con telemetria (marzo de 2026) |
| Frecuencia | Cada 9 min hasta las 09:00, 10 min hasta las 19:00 y 18 min hasta el cierre | Mediana de las mismas 8 variantes, redondeada hacia arriba |
| Velocidad comercial | 8 km/h, paradas incluidas | Mediana observada (7,9 a 8,9; sin la 024 Barrial, que tiene 38 despachos aptos). El generador usa hoy 15 km/h mas 20 s por parada |
| Dias de operacion | Todos, con la operacion laboral | Igual que en el feed actual |
| Accesibilidad de paradas y buses | Desconocida (`0`), nunca accesible | Regla del proyecto: lo desconocido se penaliza y se informa |
| Integradas del sur y bus de Bello | No se incluyen | Sin recorrido oficial no se inventa uno |
| 130i | No se incluye hasta tener permiso | El recorrido es del operador |

**Limite:** las 8 variantes son de una sola empresa. Los supuestos sirven para saber si existe una ruta
entre dos puntos, no para prometer tiempos de espera o llegada.
