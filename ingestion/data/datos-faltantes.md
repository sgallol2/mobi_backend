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
| Horario y frecuencia reales de buses colectivos | 26 (14 ya tienen el maximo legal) | Telemetria de las demas empresas (Secretaria de Movilidad); si no, las resoluciones de abajo, que dan intervalos maximos legales | Sin pedir |
| Horario vigente de alimentadoras C6 | 18 | Metro de Medellin o SAO6 (operador; su web no los publica). El GTFS 2024 del Metro trae el de 17; falta la C6-016A | Sin pedir |
| Horario de 255A y una 37-39, sin acto conocido | 2 | Secretaria de Movilidad | Sin pedir |
| Paradas de la integrada a Envigado, permiso para su recorrido y horario por ruta | 1 | Sotrames publica el mapa y las frecuencias de su ruta El Salado - Envigado (sotrames.com.co/rutas), sin paradas. Por confirmar que sirva para V10 | Sin pedir |
| Recorrido, paradas y horario de la integrada del sur | 1 | AMVA, Alcaldia de Envigado, Cootrasenvi o Santra | Sin pedir |
| Recorrido, paradas y horario del bus de Bello | 1 | Alcaldia de Bello o las empresas Bellanita y Hatoviejo | Sin pedir |
| 130i: permiso de uso y horario vigente | 1 | Autobuses El Poblado Laureles (publica recorrido y paradas en autopobla.com.co) | Sin pedir |
| Operacion de sabados, domingos y festivos | todas las de bus | La misma telemetria o resoluciones (la muestra actual tiene 1 sabado y 2 domingos o festivos) | Sin pedir |
| Accesibilidad de paraderos | todas las de bus | Secretaria de Movilidad o levantamiento en campo | Sin pedir |
| Accesibilidad de los buses | todas las de bus | Empresas operadoras (hay 44 placas por confirmar en `raw/flota/`) | Sin confirmar |
| Accesibilidad de los trenes y cables (`wheelchair_accessible`) | lineas del Metro | Metro de Medellin | Sin pedir |

La 041D y la 24 (Playon de los Comuneros) no estan en la tabla: tienen recorrido oficial y horario
observado.

### Resoluciones

El feed de ColombiaTransit sirvio de indice. Las cuatro de 2025 ya se leyeron en el normograma oficial
([ASTREA](../tools/gtfs_buses_oficiales/config/resoluciones.json)): cubren 14 rutas y estan en
[`operacion/resoluciones-2025.json`](operacion/resoluciones-2025.json). Faltan:

| Acto | Rutas |
|---|---|
| Res. 202650052364 de 2026 (Gaceta 5871) | 056, 057, 060, 069 |
| Res. 202650052363 de 2026 (Gaceta 5859) | 006 |
| Res. 1043 de 2015 | 031 P-C, 031 P-F, 51-52 CV-O |
| Gaceta 4325 | 37-39 Ferrocarril Minorista, 51-52 CV-C, 51-52 CV-F |
| Res. 539 de 2015 (Gaceta 4317) | 300 |
| Res. 2601 de 2015 (Gaceta 4344) | 130i |

Las de 2015 abren en ASTREA, pero parecen traer las tablas como imagen. Las de 2026 no se encontraron
alli; hay que buscarlas en las gacetas. No se extraen por ahora: el supuesto alcanza para la PoC.

## Supuestos aplicados

Para las 15 rutas sin horario de ninguna fuente (la velocidad, en 29). Estan en el feed `buses-oficiales-2026.12.1`
([herramienta](../tools/gtfs_buses_oficiales/README.md)), marcados `ASSUMED`; se reemplazan cuando llegue el dato. No se toma ningun horario de ColombiaTransit.

| Dato | Supuesto | De donde sale |
|---|---|---|
| Horario de servicio | 04:00 a 21:00 | Mediana de las 8 variantes con telemetria (marzo de 2026) |
| Frecuencia | Cada 9 min hasta las 09:00, 10 min hasta las 19:00 y 18 min hasta el cierre | Mediana de las mismas 8 variantes, redondeada hacia arriba |
| Velocidad | 12 km/h, paradas incluidas | Mediana de largo oficial / vuelta observada en 7 rutas (12,2; rango 11,7 a 15,3). La velocidad por pings (unos 8 km/h) alargaria las vueltas un 50 % |
| Alimentadoras C6 (17) | Horario del GTFS 2024 del Metro, con laboral, sabado y domingo | Oficial pero de 2024: se supone que sigue igual |
| Dias de operacion | Todos, con la operacion laboral | Igual que en el feed actual |
| Accesibilidad de paradas y buses | Desconocida (`0`), nunca accesible | Regla del proyecto: lo desconocido se penaliza y se informa |
| Integradas del sur y bus de Bello | No se incluyen | Sin recorrido oficial no se inventa uno |
| 130i | No se incluye hasta tener permiso | El recorrido es del operador |

**Limite:** las 8 variantes son de una sola empresa. Los supuestos sirven para saber si existe una ruta
entre dos puntos, no para prometer tiempos de espera o llegada.

## Errores conocidos en los datos (2026-12-27)

Sin corregir: el feed `metro-2025-ext-2026.12.0` y el grafo quedan como estan.

| Dato | Error | Efecto |
|---|---|---|
| Trazado `L1_iti05` (linea 1 de Metroplus, hacia Aranjuez), `shapes.txt` | 1 de 259 puntos queda en Belen (6.23112, -75.60320), a 7,4-7,7 km de sus vecinos, que estan en Aranjuez (`shape_pt_sequence` 225) | OTP devuelve el salto: la app dibuja una diagonal de ida y vuelta y suma unos 15 km falsos a la distancia de los tramos que pasan por ahi. El sentido contrario (`L1_iti06`) no lo tiene |
| Trazado `L2_iti08`, `shape_pt_sequence` 32 | Quiebre de ida y vuelta de unos 320 m. **Sin confirmar** que sea un error | Posible pico en el dibujo |

El script que deriva el feed solo filtra filas, asi que el punto debe venir del GTFS original del Metro
(sin comprobar: el archivo no estaba en el equipo donde se reviso). Arreglo posible: descartar esos
puntos en [`derivar_gtfs_metro.py`](../tools/gtfs_metro/derivar_gtfs_metro.py), generar otra version del
feed y reconstruir el grafo.

## Fuentes revisadas (2026-12-22)

Para no repetir la busqueda. "Descartada" es que no aporta a las 52 rutas.

| Fuente | Resultado |
|---|---|
| Normograma ASTREA de la Alcaldia, resoluciones de 2025 | **En uso**: horario y maximo legal de 14 rutas |
| Alcaldia de Medellin, capas MR de rutas y paraderos | **En uso** |
| Metro, capas de alimentadoras C3 y C6 | **En uso** |
| Metro, GTFS 2025 y 2024 | **En uso**; el 2024 trae horario de alimentadoras C3 y C6 |
| Secretaria de Movilidad, telemetria de Aranjuez | **En uso** |
| GeoMedellin 387 (lineas del SITVA) | Descartada: solo trazado de Metro, Metroplus, cable y tranvia, que ya estan en el GTFS del Metro |
| MEData (413 conjuntos) | Descartada: solo las alimentadoras, version de 2023; lo demas son indicadores |
| Itagui, geoportal del POT, [rutas metropolitanas](https://arcgis.itagui.gov.co/waserver/rest/services/Diagnostico/03_Dimension_Funcional/MapServer/26) | **Util si se amplia al sur**: 84 trazados (series 40xx, 59xx, 91xx a 93xx) sin paradas, horarios ni licencia. No trae C5 ni Bello |
| Envigado, [rutas de 2019 en datos.gov.co](https://www.datos.gov.co/d/5kmz-anpe) | Privado (403); pedir acceso a la Alcaldia de Envigado |
| AMVA, sistema de informacion metropolitano (`sim.metropol.gov.co`) | **Reintentar**: no respondio. Seria la mejor opcion para Bello |
| AMVA, datos abiertos (`datosabiertos.metropol.gov.co`) | **Reintentar**: error 502 |
| Bello, Envigado, SIG municipal | No responden o no publican rutas |
| datos.gov.co, otras busquedas | Sin rutas de bus del Valle de Aburra |
| Sotrames | Recorridos y frecuencias por zona de Itagui, Envigado y Sabaneta, sin paradas; pedir permiso |
| Autobuses El Poblado Laureles | Recorridos y paradas de 27 rutas; pedir permiso |
| Masivo de Occidente (C3) | Publica horarios de la cuenca 3, fuera de las 52 rutas |
| Coonatra, Solobus | Publican rutas propias, fuera de las 52 |
| OpenStreetMap (nuestro extracto) | 20 rutas de bus, ninguna de las 52, sin horarios. **Unica fuente de accesibilidad de paraderos**: 23 de 410 traen `wheelchair` |
| Catalogos GTFS (TUMI, busqueda web) | Solo el GTFS del Metro; ningun GTFS oficial de buses |
| ColombiaTransit y Nicmo (proyectos abiertos) | No oficiales; se usan como indice. Llegan a las mismas fuentes que esta lista |
| Moovit | Tiene integradas del sur y horarios, pero es privada y sin licencia abierta: no se usa |
