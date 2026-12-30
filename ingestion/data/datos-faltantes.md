# Datos faltantes y supuestos

Que datos de transporte faltan, donde conseguirlos y con que se cubren mientras tanto. Estado al 2026-12-28.

**Contenido:** [Que falta](#que-falta) · [Supuestos en uso](#supuestos-en-uso) ·
[Resoluciones consultadas](#resoluciones-consultadas) · [Fuentes revisadas](#fuentes-revisadas)

**Alcance:** 52 rutas: las de los barrios de la zona piloto (a 400 m de las 022, 023, 024, 041 y 042) y las
que conectan con los destinos de los 26 viajes. Es una propuesta de trabajo; el proyecto no tiene un territorio
definido. El detalle por ruta esta en [rutas-por-conseguir.csv](../../poc/routing/viajes/rutas-por-conseguir.csv).

## Que falta

| | Que falta | Que causa |
|---|---|---|
| 1 | [Rutas que no tenemos](#1-rutas-que-no-tenemos) (4) | Viajes sin respuesta |
| 2 | [Recorridos por actualizar](#2-recorridos-por-actualizar) (6) | Indicar una calle o un paradero por donde el bus ya no pasa |
| 3 | [Horarios por mejorar](#3-horarios-por-mejorar) | Prometer una espera distinta de la real |
| 4 | [Accesibilidad](#4-accesibilidad) | No poder confirmar que una persona en silla puede hacer el viaje |
| 5 | [Trazados por confirmar](#5-trazados-por-confirmar) (1) | Dibujar un pico que quizas no existe |

No se ha pedido ninguno de estos datos a las entidades.

### 1. Rutas que no tenemos

| Ruta | Viajes afectados | Donde conseguirla |
|---|---|---|
| Integrada del sur | V09 y V26 | AMVA, Alcaldia de Envigado, Cootrasenvi o Santra. Faltan recorrido, paradas y horario |
| Integrada a Envigado | V10 | Sotrames publica el mapa y las frecuencias de El Salado - Envigado (sotrames.com.co/rutas), sin paradas. Hace falta permiso y confirmar que sirva para V10 |
| Bus de Bello | V13 | Alcaldia de Bello, Bellanita o Hatoviejo. Faltan recorrido, paradas y horario |
| 130i | V11 y V25 | Autobuses El Poblado Laureles publica recorrido y paradas (autopobla.com.co). Faltan permiso y horario vigente |

V12 (Puerta del Norte) tampoco tiene ruta, y no se ha identificado que bus lo resolveria.

### 2. Recorridos por actualizar

La Res. 202650052363 de 2026 (Gaceta 5859, publicada el 3 de julio) cambio los recorridos y horarios de **006, 022, 023,
024, 041 y 042**. Nuestros KML, la capa de la Alcaldia y la telemetria de marzo son anteriores. Por ejemplo, la 006 mide
16,7 km en el acto y 20,5 km en nuestros datos.

Los planos nuevos no estan en el texto del acto. Hay que descargar otra vez la capa MR cuando la Alcaldia la actualice
y conseguir telemetria posterior a julio.

### 3. Horarios por mejorar

| Rutas | Que tenemos hoy | Que falta |
|---|---|---|
| 255A y C6-016A | Horario supuesto | Un horario oficial: Secretaria de Movilidad (255A) y Metro o SAO6 (C6-016A) |
| 27 de `buses-oficiales` | Horario legal: lo que la empresa debe cumplir | El real: telemetria de esas empresas (Secretaria de Movilidad) |
| Integradas C3 y C6 | Horario del GTFS 2024 del Metro | El vigente: Metro, Masivo de Occidente o SAO6 |
| 022, 023, 024, 041, 042, 24 y 041D | Observado en dias laborales de marzo de 2026 | Fines de semana: la muestra solo trae 1 sabado y 2 domingos o festivos |

### 4. Accesibilidad

| Dato | Que tenemos hoy | Donde conseguirlo |
|---|---|---|
| Paraderos de bus | Desconocida. OpenStreetMap trae `wheelchair` en 23 de 410 | Secretaria de Movilidad o levantamiento en campo |
| Buses | Desconocida. Hay 44 placas por confirmar en `raw/flota/` | Empresas operadoras |
| Trenes, cables y estaciones | El Metro marca todas sus paradas como accesibles y no informa los vehiculos | Metro de Medellin |

### 5. Trazados por confirmar

| Dato | Que se ve hoy | Efecto |
|---|---|---|
| Trazado `L2_iti08` (Metroplus), `shapes.txt` del feed del Metro, `shape_pt_sequence` 32 | Quiebre de ida y vuelta de unos 320 m. **Sin confirmar** que sea un error | Posible pico en el dibujo de la ruta |

## Supuestos en uso

Estan marcados `ASSUMED` en el `provenance.json` de cada feed y se reemplazan cuando llegue el dato. Que supuesto lleva
cada ruta: [rutas-por-gtfs.csv](rutas-por-gtfs.csv).

| Dato | Rutas | Supuesto | De donde sale |
|---|---|---|---|
| Horario | 255A y C6-016A | Todos los dias, 04:00 a 21:00 | Mediana de las 8 variantes con telemetria |
| Frecuencia | 255A y C6-016A | Cada 9 min hasta las 09:00, 10 hasta las 19:00 y 18 hasta el cierre | Mediana de las mismas variantes, redondeada hacia arriba |
| Velocidad | 26 de `buses-oficiales`; en 6, 031 P-C y 031 P-F, solo donde no hay medicion | 12 km/h, paradas incluidas | Mediana de largo oficial / vuelta observada en 7 rutas (12,2; rango 11,7 a 15,3) |
| Fines de semana | Las 7 con telemetria | Igual que un dia laboral | Sin muestra suficiente |
| Horario de 2024 | Integradas C3 y C6 | Sigue vigente | Es oficial, pero de 2024 |
| Calendario | Metro e integradas | Extendido a 2027 | Los GTFS del Metro ya vencieron |
| Tiempos | Linea A; final de C6011, C6012 y C6012A | Corregidos | [`gtfs_metro`](../tools/gtfs_metro/README.md) |
| Accesibilidad | Todas las de bus sin dato | Desconocida (`0`), nunca accesible | Regla del proyecto: se penaliza y se informa |

Las cuatro rutas que no tenemos no se suponen: sin recorrido oficial o sin permiso, no se incluyen.

**Limite:** la telemetria es de una sola empresa. Los supuestos sirven para saber si existe una ruta entre dos puntos,
no para prometer tiempos de espera o llegada.

## Resoluciones consultadas

Son los documentos con que la Secretaria de Movilidad autoriza una ruta y fija su horario. Cubren 27 de las 31 rutas de
`buses-oficiales`. ColombiaTransit solo sirvio para saber cuales buscar; los valores se leyeron en los documentos.

| Archivo | Rutas | Resoluciones |
|---|---|---|
| [resoluciones-2025.json](operacion/resoluciones-2025.json) | 14 | Cuatro de 2025, en [ASTREA](../tools/gtfs_buses_oficiales/config/resoluciones.json) |
| [fichas-transcritas.json](operacion/fichas-transcritas.json) | 13 | 006 (52363 de 2026); 056, 057, 060 y 069 (52364 de 2026); 031, 37-39 y 51-52 (1043 de 2015); 300 (539 de 2015 y 76174 de 2025) |

Lo que hay que saber de las 13:

- **031, 37-39 y 51-52:** las fichas dicen servicio de 3:00 a 2:00, que no cuadra con sus despachos. Se conserva el
  inicio y el fin se deduce (entre las 20:03 y las 21:36). Son de 2015; no se encontro un acto posterior.
- **056, 057, 060 y 069:** el acto da despachos por dia; se reparten en las 20 horas de servicio.
- **300:** los despachos (236 en dia laboral) salen de una tabla de 2025 que cita la Res. 172 de 2017, no encontrada.
  Sabado y domingo conservan la proporcion de 2015.
- **Correspondencia provisional** en 300, las dos 37-39, 51-52 CV-C y 51-52 CV-F: el nombre o el largo no coinciden del todo.

Sin usar:

- **255A:** la Res. 202550079865 de 2025 tiene tres candidatas (255-6, 255-7 y 255-8) y ninguna coincide en nombre y
  largo. Sus intervalos son mas largos que los 9 a 10 min que suponemos: la espera real puede ser mayor.
- **130i:** la Res. 2601 de 2015 (Gaceta 4344) no se leyo, porque la ruta no se incluye.

## Fuentes revisadas

Al 2026-12-28, para no repetir la busqueda. "Descartada" es que no aporta a las 52 rutas.

| Fuente | Resultado |
|---|---|
| Normograma ASTREA de la Alcaldia | **En uso**: horario legal de 14 rutas (2025) y 8 (2015, tablas en imagen) |
| [Historico de Gacetas](https://www.medellin.gov.co/statements/innovaciondigital/gacetas/historico-mercurio) de la Alcaldia | **En uso**: actos hasta agosto de 2026 que no estan en ASTREA; busca por numero de gaceta, de acto o descripcion |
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
