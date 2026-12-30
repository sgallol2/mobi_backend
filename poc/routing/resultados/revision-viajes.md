# Revision de los viajes con datos (2026-12-23)

**No es la revision humana del nivel 3.** La hizo Claude contrastando cada respuesta con mapas y horarios; nadie
de la zona la ha confirmado. Se revisa el OTP de la aplicacion (grafo `piloto-def538d00dce`, con el GTFS del Metro ya
corregido; sin silla, ventana de 10 min y segundo intento con 60), no la planilla del 21 de diciembre, que era de un OTP con solo Metro y alimentadoras.

## Como se juzgo

| Criterio | Con que se comprobo |
|---|---|
| La linea existe y pasa por donde OTP dice subir y bajar | Integradas: mapa del Metro descargado el 2026-12-22 (el GTFS es de 2024). Buses: trazado de ColombiaTransit. Metro, cables, tranvia y Metroplus: OpenStreetMap, solo existencia. Alimentadoras: KML oficial y telemetria, que tambien alimentan a OTP |
| Los transbordos son caminables | Metros entre paradas |
| La caminata es razonable en ladera | Hasta 1.500 m y sin tramos de 50 m o mas por encima de 20 % (Copernicus, 30 m de resolucion: orientativo) |
| Alguien la tomaria | No tarda mas de 25 % sobre la opcion de Google |

**Correcto:** cumple todo. **Dudoso:** la ruta es posible, pero falla un criterio o un dato esta mal. **Incorrecto:**
la linea no existe o no pasa por ahi.

## Resultado

OTP responde 19 de 26 viajes ([corrida](viajes-piloto-piloto-ventana10-reintento60-corregido.md)): **12 correctas,
7 dudosas, 0 incorrectas.** Antes de corregir el GTFS y agregar el segundo intento eran 15 respuestas: 6 correctas y 9
dudosas. Las paradas de bus comprobadas quedan a 10 m o menos del trazado de su ruta.

| Viaje | Respuesta de OTP | Veredicto | Por que |
|---|---|---|---|
| V01 | C6011 + A | Correcto | Era dudoso: con la parada final corregida camina 211 m menos |
| V02 | Metroplus 2 | Correcto | |
| V03 | C6015A + C6003 | Correcto | Solo con 60 min |
| V04 | C6011 + A | Correcto | Era dudoso, igual que V01 |
| V05 | 6 | Correcto | Solo con 60 min: sale 36 min despues de la hora pedida |
| V06 | Metroplus 1 | Dudoso | Pendiente de hasta 25 % a pie |
| V07 | 023 + K + A | Dudoso | Solo con 60 min (sale 46 min despues); 1,2 km a pie desde Aguacatala, con tramos de 23 % |
| V08 | 023 + A | Correcto | |
| V14 | Metroplus 1 + B | Correcto | |
| V15 | 023 + K + A + B | Correcto | Solo con 60 min: sale 28 min despues |
| V16 | C6015A + Metroplus 1 + B + 225i-1 | Dudoso | Tramos a pie de hasta 28 %, y tres transbordos |
| V17 | 023 + Metroplus 1 | Dudoso | Mas de 25 % mas lenta que otra opcion, y 1,1 km a pie al final |
| V18 | C6011 + K | Correcto | Hay otra casi igual con menos caminata (023 + K) |
| V19 | A + P | Dudoso | 1,1 km a pie hasta Tricentenario con tramos de 31 % |
| V20 | K + A + B + J | Correcto | Era dudoso; con la C6011 tarda 2 min mas y camina la mitad |
| V21 | Metroplus 2 + T-A + H | Correcto | |
| V22 | Metroplus 1 | Correcto | |
| V23 | 6 + 309 | Dudoso | Solo con 60 min; mas de 25 % mas lenta que otra opcion |
| V24 | Metroplus 1 + 260T | Dudoso | 930 m a pie hasta Berlin con tramos de 29 %; con la C6015A se evita |

Los 7 sin respuesta:

| Viajes | Por que |
|---|---|
| V09, V10, V11, V12, V25, V26 | Hay ruta, pero caminando mas de 1,5 km: falta el bus que acerca |
| V13 | No hay ruta: falta el bus a Bello |

**Google** (no se repitio): 15 de 25 correctas y 10 dudosas (V03, V04, V09, V10, V11, V13, V16, V23, V24, V26). Dudosa aqui
significa que alguna de sus lineas no aparece en nuestras fuentes, no que este mal.

## Segundo intento con una ventana mas amplia

Se repite solo si el primero no da ninguna ruta con hasta 1.500 m a pie y 3 transbordos. Tiempos en local.

| | Reintentan | Encuentra ruta | Segundo intento |
|---|---|---|---|
| Sin silla, 60 min | 12 | **5** (V03, V05, V07, V15, V23) | 0,2 s de mediana, 0,5 s maximo |
| En silla, 20 min | 12 | 1 (V23) | 1,6 s de mediana, 3,9 s maximo |
| En silla, 30 min | 12 | 1 (V23) | 2,7 s de mediana, 7,5 s maximo |
| En silla, 60 min | 12 | 2 (V05, V23) | 9,0 s de mediana; OTP corta 4 a los 10 s |

- **Sin silla: hacerlo siempre.** Hay que pedir 50 itinerarios: con 5, OTP recorta la ventana y solo encuentra 2 de los 5.
- **En silla: solo si la persona lo pide** ("buscar salidas mas tarde"), con aviso de que puede tardar y tratando el corte
  como "sin resultado". No se midio en AWS.
- **Mostrar siempre la hora de salida:** estas rutas salen hasta 46 min despues de la hora pedida.

## Errores corregidos en los datos del Metro

Los dos venian del archivo original. Se corrigen en `ingestion/tools/gtfs_metro`, quedan como `ASSUMED` y el original no se toca.

1. **A las rutas circulares C6011, C6012 y C6012A les faltaba la parada final.** En el GTFS de 2024 ningun viaje repite
   parada, y en una ruta circular la ultima es la misma que la primera: lo mas probable es que se perdiera al generar el
   archivo. El trazado del mismo GTFS y el mapa actual del Metro si vuelven a ella. Se agrego; el tiempo del ultimo tramo es
   un supuesto (la velocidad del resto del viaje).
2. **La linea A iba demasiado rapido.** El 96 % de sus viajes recorrian Niquia-La Estrella en 27-28 min. Se llevaron a 44 min:
   [El Tiempo](https://www.eltiempo.com/colombia/medellin/metro-de-medellin-un-viaje-desde-la-cabina-de-mando-de-los-trenes-840624)
   da unos 88 min ida y vuelta y [Moovit](https://moovitapp.com/index/es-419/transporte_p%C3%BAblico-line-A-Medellin-1642-850622-333987-0)
   44 min por sentido. No son fuentes oficiales. Los viajes que la usan duran hasta 8 min mas.

## Lo que solo puede confirmar alguien de la zona

1. Caminaria de Aranjuez (CL 92 con CR 50D) a la estacion Tricentenario, 1,1 km? (V19)
2. Caminaria de la CR 42B con CL 94 a la estacion Berlin de Metroplus, 900 m, o tomaria la C6015A? (V24)
3. Caminaria de la estacion Aguacatala a Santafe, 1,2 km, o tomaria otro bus? (V07)
4. Caminaria de la CL 99 con CR 47 a la estacion Aranjuez de Metroplus, 750 m? (V06)
5. Cuanto tarda el Metro de Acevedo a San Antonio? OTP dice ahora unos 13 min. (linea A)
