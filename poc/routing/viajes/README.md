# Viajes de la zona piloto (grupo 2: T14, cobertura de T11, p95)

`viajes-zona-piloto.csv` tiene 26 viajes propuestos el 2026-12-21, antes de consultar ningun motor.

## Como se eligieron

- **Origenes:** paraderos de las alimentadoras con mas abordajes en la telemetria de la Secretaria
  (Santa Cruz, Aranjuez, Popular, Sevilla), mas la parada 1 de la 041 en la ladera alta.
- **Destinos:** lugares con nombre del OSM fijado (`OSM way/node`), paraderos con muchos descensos
  o estaciones del GTFS del Metro (Metrocables).
- **Horas:** las de mas abordajes (06:30-07:30 y 17:30), el valle (12:30) y la noche (20:30),
  cuando el servicio se reduce. Dia laboral: el miercoles 2027-01-13, igual para OTP y Google
  (Google no planifica en el pasado; se evita la temporada navidena). Se cambia con `--fecha`.

| Categoria | Viajes | Que prueba |
|---|---|---|
| `local` | V01-V06 | Solo alimentadoras (o caminata) dentro de la zona y hasta el Centro |
| `metro_a_sur`, `metro_a_norte` | V07-V13 | Alimentadora o caminata + Metro linea A |
| `metro_b` | V14-V17 | Transbordo A-B en San Antonio |
| `metrocable` | V18-V21 | Metrocables K, P, J y H (H pasa por el tranvia) |
| `fuera_de_gtfs` | V22-V24 | Destinos que necesitan buses que no estan en nuestros GTFS: se espera que OTP no cubra |
| `a_pie_y_metro` | V25-V26 | Origen cerca de una estacion: caminata + Metro |

20 de los 26 viajes necesitan el Metro. OTP se consulta tambien con silla de ruedas; Google no
(Routes API no tiene esa opcion para transporte publico).

## Sin verdad de terreno: como se juzga cada resultado

No hay viajes reales medidos. En lugar de una verdad unica se usan cuatro niveles, de mas barato a
mas caro, y el informe dice en que nivel se juzgo cada viaje:

1. **Plausibilidad automatica** (todos los viajes, ambos motores). Un itinerario es plausible si:
   usa transporte publico cuando la categoria lo espera; camina en total como mucho 1.500 m; tiene
   como mucho 3 transbordos; y dura como mucho el doble que el mejor itinerario del otro motor.
   Un motor **cubre** el viaje si devuelve al menos un itinerario plausible.
2. **Consenso entre motores.** OTP y Google son independientes (GTFS propio frente a los datos de
   Google). Si los dos devuelven itinerarios plausibles con las mismas lineas troncales (Metro,
   Metrocable, alimentadora) y duraciones a menos de 25 % entre si, el viaje se marca **consenso** y
   se toma como correcto sin revision.
3. **Revision humana con rubrica** (solo los viajes sin consenso, mas 5 con consenso elegidos al
   azar para comprobar el nivel 2). La rubrica, para cada itinerario: la linea existe y pasa por ahi;
   el transbordo se hace en una estacion o paradero real; la caminata es razonable para la ladera;
   un usuario de la zona tomaria esa ruta. Resultado: correcto, dudoso o incorrecto, con una nota.
   La telemetria no sirve como verdad para los tramos de alimentadora: el GTFS ya se calibro con ella.
4. **Viajes reales (opcional, recomendado):** 3 a 5 viajes hechos en persona, uno de cada tipo
   (alimentadora sola, alimentadora + Metro, Metrocable), con la hora de salida y llegada anotadas.
   Calibran si las duraciones de los motores son creibles.

**Metrica principal:** cobertura de cada motor = viajes con itinerario plausible y no marcado
incorrecto / 26, por categoria. Se reporta tambien la cobertura de OTP con silla de ruedas y el p95
del tiempo de respuesta de OTP.

## Como correrlo

```cmd
py poc\routing\scripts\evaluar_viajes.py
```

Levanta OTP local (perfil `local`, puerto 8091), consulta OTP sin y con silla y Google, y escribe
`resultados/viajes.md` y `resultados/revision-viajes.csv` (la planilla del nivel 3; es local, git la
ignora y se borra al terminar la revision, porque tiene itinerarios de Google). Con
`--sin-google` corre solo OTP. Con `--variante costos` usa el router-config que penaliza la
accesibilidad desconocida y escribe `resultados/viajes-costos.md` (no toca la planilla). Con
`--perfil local-integrados` suma las rutas integradas del GTFS 2024 (`viajes-integrados.md`) y
`--perfil local-colectivos` los buses colectivos del GTFS comunitario (`viajes-colectivos.md`).
`--perfil local-oficial` suma a las integradas 31 rutas de bus de fuentes oficiales, sin ColombiaTransit.
`--ventana 10` limita a 10 minutos el rango de salidas que explora OTP y `--fecha AAAA-MM-DD` cambia el dia.
Una consulta a OTP que tarda mas de 60 s cuenta como sin respuesta (`TIEMPO_AGOTADO`). Son 26 consultas a Google por corrida (cupo gratis: 10.000 al mes).

## Resultado (2026-12-22, antes de la revision humana)

Viajes cubiertos (nivel 1) de 26, segun los datos que entran a OTP. Google cubre 26/26.

| Perfil | Datos | Variante | Ventana | Sin silla | Con silla | p95 con silla | Detalle |
|---|---|---|---|---|---|---|---|
| `local` | Metro y alimentadoras | base | OTP | 15 | 0 | — | [viajes.md](../resultados/viajes.md) (con Google) |
| `local` | Igual | costos | OTP | 15 | 12 | 4,7 s | historial |
| `local-integrados` | + integradas del Metro 2024 | costos | OTP | 16 | 12 | 7,8 s | historial |
| **`local-oficial`** | + 31 rutas de bus de fuentes oficiales | costos | OTP | **18** | **16** | 39,2 s | [viajes-oficial-costos.md](../resultados/viajes-oficial-costos.md) |
| **`local-oficial`** | Igual | costos | 10 min | 15 | 14 | **1,7 s** | [viajes-oficial-costos-ventana10.md](../resultados/viajes-oficial-costos-ventana10.md) |
| `local-colectivos` | Metro, alimentadoras y GTFS de ColombiaTransit | base | OTP | 21 | 0 | — | [viajes-colectivos.md](../resultados/viajes-colectivos.md) (con Google) |
| `local-colectivos` | Igual | costos | OTP | 21 | 17 | mas de 60 s | historial |
| `local-colectivos` | Igual | costos | 10 min | 18 | 17 | 3,4 s | historial |

"OTP": la ventana de busqueda la elige OTP. "Historial": informe retirado de `resultados/` por estar
superado; se recupera con `git show ed0b894:poc/routing/resultados/<archivo>`.

1. **A OTP le faltan datos de buses, no capacidad.** Resuelve bien la red troncal (Metrocable 4/4 con
   consenso) y cada feed de buses sube la cobertura. El consenso con Google pasa de 6/26 (`local`) a
   13/26 (`local-colectivos`); con `local-oficial` no se midio.
2. **Con silla, el filtro estricto no deja ningun viaje:** el Metro no trae `wheelchair_accessible` y
   en los buses la accesibilidad es desconocida. Con `costos` lo desconocido se penaliza en vez de
   excluirse. "Cubierto" en silla no significa accesible confirmado: las paradas del Metro y de sus
   integradas vienen marcadas accesibles por defecto, y V20 cuenta aunque tarda 140 min.
3. **Con fuentes oficiales se pierden 3 viajes sin silla frente a ColombiaTransit:** V11 y V25
   dependen de la `130i`, que solo publica su operador; en V23 las rutas son las mismas y la causa
   probable es la velocidad (ellos suponen 18 km/h; la telemetria da unos 12).
4. **Los horarios legales no cambian la cobertura.** Reemplazar el supuesto por el maximo legal en 14
   rutas dejo los mismos viajes cubiertos y acorto V16, V23 (en silla) y V24 en 2 o 3 min. Con otras 13
   rutas y la velocidad por calle en 3 (2026-12-28) tampoco cambia: 19/26 sin silla y 16/26 en silla con
   reintento ([corrida](../resultados/viajes-piloto-piloto-ventana10-reintento60-actos-y-telemetria.md)).
5. **Ningun feed cubre V09, V10, V12, V13 y V26 sin silla.** Faltan las integradas del sur,
   un bus de Bello y la 023 hacia el norte (posible limite de nuestro viaje modelo).
6. **La consulta en silla con costos es lenta y no es por correr en local:** usa un solo nucleo al
   100 % y la memoria no crece (no se midio en AWS). Tampoco es el costo de lo desconocido: con 0, 60
   o 600 s sigue igual. OTP acumula demasiadas alternativas que ninguna otra supera (Raptor).
7. **Acortar la ventana (`--ventana`) baja el tiempo pero pierde viajes** cuyo bus pasa menos seguido
   (V05, 20:30). Con `local-colectivos` en silla: 5 min 14/26 y p95 1,7 s; 10 min 17/26 y 3,4 s;
   15 min 18/26 y 6,9 s. Recomendacion: 10 min en silla y la de OTP sin silla. Con `local-oficial`
   cumple la meta de 3 s (solo el motor).
8. **Google ya tiene las alimentadoras, las integradas y Metroplus.** No sirve para decidir
   accesibilidad, pero si como respaldo de cobertura.
9. **El calendario de domingo funciona** (2027-01-17, `local-oficial`, costos, 10 min): 13/26 sin silla y
   13/26 con silla, p95 1,1 s ([informe](../resultados/viajes-oficial-costos-ventana10-2027-01-17.md)).
   Con menos frecuencia se pierden V07, V16 y V17 y aparece V03. V07 usaba el cable K, que el domingo abre
   a las 08:30. Con 30 min vuelve V17 (14/26 y 14/26), pero el p95 en silla sube a 6,2 s.
10. **Revision con datos (no humana) del OTP de la aplicacion** ([informe](../resultados/revision-viajes.md)): encontro dos
   errores en el GTFS del Metro, ya corregidos (linea A demasiado rapida; tres integradas sin parada final). Con eso y
   un segundo intento de 60 min cuando no hay ruta, OTP sin silla pasa de 15 a **19/26**: 12 correctas, 7 dudosas y
   ninguna incorrecta. En silla, 14 a 16/26, pero el segundo intento puede tardar mas de 10 s.
11. **Pendiente:** que alguien de la zona responda 5 preguntas del informe. Si se puede, 3 a 5 viajes en persona.

## Rutas de bus por conseguir

[`rutas-por-conseguir.csv`](rutas-por-conseguir.csv) lista 52 rutas (46 de los barrios de la zona
piloto y 6 que conectan con destinos de los viajes) con lo que hay de fuente oficial, lo que falta y
el acto que fija su frecuencia. Lo genera `scripts/inventario_rutas.py`; el GTFS de ColombiaTransit
solo se usa como indice. Donde conseguir lo que falta y con que supuestos se cubre:
[datos-faltantes.md](../../../ingestion/data/datos-faltantes.md).

## Clave de Google

El script lee la clave de la variable de entorno `GOOGLE_ROUTES_API_KEY` o de `mobi_backend/.env` (ignorado por git); nunca se escribe en el
repositorio. Por la politica de Google no se guardan respuestas de Routes API: solo la solicitud y
la evaluacion propia (si cubre el viaje y si hay consenso).
