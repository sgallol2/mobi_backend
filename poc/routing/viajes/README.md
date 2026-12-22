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
`resultados/viajes.md` y `resultados/revision-viajes.csv` (la planilla del nivel 3). Con
`--sin-google` corre solo OTP. Con `--variante costos` usa el router-config que penaliza la
accesibilidad desconocida y escribe `resultados/viajes-costos.md` (no toca la planilla). Con
`--perfil local-integrados` suma las rutas integradas del GTFS 2024 (`viajes-integrados.md`) y
`--perfil local-colectivos` los buses colectivos del GTFS comunitario (`viajes-colectivos.md`).
`--perfil local-oficial` suma a las integradas 31 rutas de bus de fuentes oficiales, sin ColombiaTransit.
`--ventana 10` limita a 10 minutos el rango de salidas que explora OTP.
Una consulta a OTP que tarda mas de 60 s cuenta como sin respuesta (`TIEMPO_AGOTADO`). Son 26 consultas a Google por corrida (cupo gratis: 10.000 al mes).

## Resultado (2026-12-21, antes de la revision humana)

[Detalle](../resultados/viajes.md). Cobertura (nivel 1): **OTP 15/26, OTP con silla 0/26, Google
26/26**; consenso entre motores en 6/26 (los 4 de Metrocable, uno local y uno fuera de GTFS). OTP
responde con p95 de 0,50 s (solo el motor).

1. **A OTP le faltan los buses urbanos.** Donde falla, camina mas de 1,5 km para llegar al destino
   o desde el Metro: Google resuelve esos tramos con buses que no estan en nuestros GTFS
   (integrados del Metro y urbanos). El hueco no
   es la red troncal, que OTP resuelve bien (Metrocable 4/4 con consenso).
2. **Google ya tiene las alimentadoras** y Metroplus, ademas de los
   integrados. No sirve para decidir accesibilidad, pero si como respaldo de cobertura.
3. **Con silla de ruedas OTP no cubre ningun viaje**, como anticipo T1: el filtro estricto excluye
   el Metro (sin `wheelchair_accessible`) y las alimentadoras (accesibilidad desconocida).
4. **Con la variante `costos` (lo desconocido se penaliza en vez de excluirse) OTP con silla cubre
   12/26** ([detalle](../resultados/viajes-costos.md)): 5/6 locales, 3/4 de Metrocable, pero 1/7
   de Metro A y 0/2 de caminata + Metro. Donde falla es por la misma ultima milla que sin silla,
   agravada porque la caminata en silla evita pendientes mayores a 8,3 % y se alarga (2,5 a 4,8 km
   hasta o desde la estacion). Prefiere alimentadora + Metroplus a caminar a la linea A. En 4 viajes
   largos responde `WALKING_BETTER_THAN_TRANSIT` con caminatas de 12 a 16 km: los costos de 600 s
   y 3600 s se copiaron de T1 y no estan calibrados.
5. **La consulta con silla y costos es lenta:** p95 de 4,7 s y maximo 6,8 s solo en el motor (sin
   silla, 0,6 s). Pasa la meta de 3 s del §3; hay que medirla de nuevo en AWS (grupo 3) y revisar si
   bajan los costos o limitar la busqueda.
6. **Las rutas integradas del GTFS 2024 ayudan poco** (perfil `local-integrados`,
   [detalle](../resultados/viajes-integrados.md)): OTP pasa de 15/26 a 16/26 (gana V04 Popular ->
   Centro con `C6011` + A) y el consenso queda en 6/26. Mejora la ultima milla en el nororiente
   (`C6011`, `C6018`, `C6015A`), pero los viajes que faltan necesitan buses del sur y del
   occidente que tampoco estan en el feed 2024. En
   silla con costos sigue en 12/26 y el p95 sube a 7,8 s por el grafo mas grande
   ([detalle](../resultados/viajes-integrados-costos.md)). Las paradas de esas rutas vienen
   marcadas accesibles por defecto, lo que puede favorecerlas en silla sin respaldo.
7. **Con los buses colectivos (GTFS comunitario de ColombiaTransit) OTP cubre 21/26** (perfil
   `local-colectivos`, [detalle](../resultados/viajes-colectivos.md)) y el consenso con Google
   sube a 13/26. Gana los viajes con destino en El Poblado, San Javier, Robledo y Castilla (`130i`,
   `225i-1`, `260i`, `195`). Los 5 que faltan necesitan datos que ese feed no trae: las integradas
   del sur (V09, V10, V26), un bus de Bello (V13) y la 023 hacia el norte (V12,
   posible limite de nuestro viaje modelo). El grafo mas grande sube el p95 sin silla a 2,2-2,8 s.
8. **En silla con costos y colectivos OTP cubre 17/26, pero 6 consultas pasan de 60 s**
   ([detalle](../resultados/viajes-colectivos-costos.md)); la mediana es 4,5 s. No es por
   correr en local: cada consulta usa un solo nucleo al 100 % y la memoria no crece (la EC2 definida,
   `t3.large`, tiene 2 vCPU; no se midio en AWS). Tampoco son los costos de lo desconocido: con 0,
   60 o 600 s V16 y V18 siguen siendo lentos. OTP acumula demasiadas alternativas que ninguna otra
   supera (Raptor) y las compara entre si; influyen la ventana de busqueda y las penalizaciones de
   escaleras y calles no accesibles, que no conviene quitar.
9. **Acortar la ventana de busqueda (`--ventana`, rango de horas de salida que explora OTP) baja el
   tiempo pero pierde viajes.** Perfil `local-colectivos`, `costos`:

   | Ventana | Cubre sin silla | Cubre con silla | p95 con silla | Maximo con silla |
   |---|---|---|---|---|
   | [5 min](../resultados/viajes-colectivos-costos-ventana5.md) | 17/26 | 14/26 | 1,7 s | 3,9 s |
   | [10 min](../resultados/viajes-colectivos-costos-ventana10.md) | 18/26 | 17/26 | 3,4 s | 8,4 s |
   | [15 min](../resultados/viajes-colectivos-costos-ventana15.md) | 19/26 | 18/26 | 6,9 s | 17,1 s |
   | [La elige OTP](../resultados/viajes-colectivos-costos.md) | 21/26 | 17/26 | mas de 60 s | mas de 60 s |

   Se pierden viajes cuyo bus pasa menos seguido que la ventana (V05, 20:30). Sin silla no hace
   falta acortarla. Con silla, 10 min es el mejor equilibrio medido, pero aun no cumple los 3 s.
10. **Con buses de fuentes oficiales OTP cubre 18/26 y 16/26 en silla** (perfil `local-oficial`,
    `costos`, 2026-12-22; sin consultar Google, asi que no hay consenso):

    | Perfil | Ventana | Sin silla | Con silla | p95 con silla | Maximo con silla |
    |---|---|---|---|---|---|
    | `local-integrados` | la elige OTP | 16/26 | 12/26 | 7,8 s | 8,1 s |
    | [`local-oficial`](../resultados/viajes-oficial-costos.md) | la elige OTP | 18/26 | 16/26 | 35,9 s | 41,5 s |
    | [`local-oficial`](../resultados/viajes-oficial-costos-ventana10.md) | 10 min | 15/26 | 14/26 | 1,6 s | 1,8 s |
    | `local-colectivos` | la elige OTP | 21/26 | 17/26 | mas de 60 s | mas de 60 s |
    | `local-colectivos` | 10 min | 18/26 | 17/26 | 3,4 s | 8,4 s |

    Frente a `local-colectivos` pierde, sin silla, V11 y V25 (dependen de la `130i`, de la web del
    operador) y V23. V09, V10, V12, V13 y V26 no los cubre ninguno. En silla, V20 cuenta como
    cubierto pero tarda 140 min. ColombiaTransit parece mas rapido de lo real: hace la ida de la
    041D en 28 min y con la vuelta observada en telemetria son 44. Las paradas del Metro y de sus
    integradas vienen marcadas accesibles por defecto, lo que favorece los resultados en silla.
11. **Pendiente:** la revision humana de `revision-viajes.csv` (15 sin consenso + 5 controles) y,
   si se puede, 3 a 5 viajes en persona. La cobertura final sale despues de esa revision.

## Rutas de bus por conseguir

[`rutas-por-conseguir.csv`](rutas-por-conseguir.csv) lista 52 rutas (46 de los barrios de la zona
piloto y 6 que conectan con destinos de los viajes) con lo que hay de fuente oficial, lo que falta y
el acto que fija su frecuencia. Lo genera `scripts/inventario_rutas.py`; el GTFS de ColombiaTransit
solo se usa como indice. Donde conseguir lo que falta y con que supuestos se cubre:
[datos-faltantes.md](../../../ingestion/data/datos-faltantes.md).

## Clave de Google

El script lee la clave de la variable de entorno `GOOGLE_ROUTES_API_KEY` o de `mobi_backend/.env` (ignorado por git); nunca se escribe en el
repositorio. Por la politica de Google no se guardan respuestas de Routes API: solo la solicitud y
la evaluacion propia (cubre o no, lineas vistas, duracion aproximada).
