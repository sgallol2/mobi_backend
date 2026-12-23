# Grupo 1: calidad de datos del mapa (T7, T9, T10 datos)

**Que valida:** si el DEM da pendientes confiables (T7), si OSM trae las etiquetas que necesita una
persona con discapacidad visual (T9) y si describe aceras y cruces (parte de datos de T10).

**Criterios de decision (documento de alternativas, seccion 6):** T7, si es pobre, buscar otro DEM.
T9, si la cobertura es baja, plan de relevamiento propio. T10, si falla, ajustar la capa de mapa.

`diseno.json` fija antes de correr la zona piloto, las metricas y los umbrales. Para correrlo
(~4 min; usa Docker con la imagen de `scripts/datos_mapa`):

```cmd
py poc\routing\scripts\analizar_datos_mapa.py
```

**Zona piloto:** franja de 400 m alrededor de los recorridos de las cinco alimentadoras (16,5 km2).
Tambien se reporta el Valle de Aburra como contexto.

## Resultado (2026-12-18)

[Detalle](../../resultados/datos-mapa.md).

| Prueba | Resultado | Veredicto |
|---|---|---|
| T7 | Copernicus: error mediano 3,8 pp frente a `incline` de OSM (umbral 3); 91 % de las vias quedan del mismo lado de 8,3 %. FABDEM: 3,7 pp y 88 % | **Pobre** los dos, con una referencia debil (abajo). Se queda Copernicus |
| T9 | `tactile_paving` 11 %, `traffic_signals:sound` 13 %, `kerb` 2 % | **Baja** en las tres |
| T10 | Informacion de acera en 29 % de la longitud de calles; cruce mapeado en 59 % de las intersecciones con calle principal | Aceras **baja**, cruces aceptable |

Hallazgos:

1. **T7 no es concluyente en la practica, aunque el criterio diga "pobre".** La unica referencia
   disponible son 95 vias de OSM con `incline` numerico: 47 dicen `0` y el resto son estimaciones
   redondas (20 %, 30 %) casi siempre sin signo. En las vias marcadas como planas el DEM da 2,4 %
   de mediana, un error compatible con que Copernicus es un modelo de **superficie** (incluye
   edificios y arboles). Para decidir si cambiar de DEM hace falta una referencia mejor: una muestra
   de campo con inclinometro (unos 20 tramos en Aranjuez) o un modelo de terreno oficial.
2. **FABDEM no resuelve la duda (comparacion del 2026-12-18).** FABDEM V1-2 es Copernicus sin
   edificios ni arboles (licencia no comercial; solo se descargo su tesela, ver
   `ingestion/tools/routing_data/descargar_fabdem.py`). Frente a OSM da lo mismo que Copernicus
   (3,7 pp de error, 2,4 % en las vias planas), asi que segun el criterio fijado antes de correr
   **se queda Copernicus**. Pero los dos DEM **no coinciden entre si**: el 13 % de la longitud de
   calles de la zona cambia de lado de 8,3 % segun cual se use, y FABDEM da calles menos empinadas
   (29 % sobre 8,3 % frente a 34 %). La referencia de OSM no alcanza para saber cual acierta: **la
   muestra de campo pasa a ser necesaria** y conviene hacerla en los tramos donde los dos DEM
   discrepan.
3. **La pendiente pesa mucho en la zona:** segun el DEM, 34 % de la longitud de calles supera
   8,3 % y 49 % supera 5 %. El limite personal de pendiente (T1) descartara muchas caminatas, asi
   que su calidad importa.
4. **OSM no sirve hoy para guiar a personas con discapacidad visual** (T9): hace falta
   relevamiento propio de losetas tactiles, semaforos sonoros y bordillos en la zona piloto. La zona
   esta algo mejor que el resto del valle, pero lejos del 50 %.
5. **OTP camina por el eje de la calle en el 71 % de la longitud** (T10): no hay informacion de
   acera. Las aceras mapeadas aparte casi no tienen ancho (0 %) ni estado (`smoothness` 1 %), que es
   lo que necesita una silla de ruedas. Los cruces estan mejor (59 %).

La cobertura mide si una etiqueta existe, no si es correcta: la correccion de T9 y T10 necesita la
muestra de campo o imagenes de calle, que sigue pendiente.

## Muestra de campo de T7

`analizar_datos_mapa.py` elige los tramos a medir (reglas en `diseno.json`, `t7.muestra_campo`):
20 donde Copernicus y FABDEM quedan a lados distintos de 8,3 % (los de mayor diferencia primero),
3 controles planos y 3 empinados donde coinciden; todos en calles de al menos 50 m de la zona
piloto, separados al menos 250 m.

| Archivo | Uso |
|---|---|
| `muestra-campo.html` | Mapa para abrir en el navegador o el celular (rojo: discrepan; verde y azul: controles). Cada tramo muestra su id y, al tocarlo, la calle y las dos pendientes |
| `muestra-campo.geojson` | Los mismos tramos para QGIS o geojson.io |
| `muestra-campo.csv` | Planilla: llenar `pendiente_medida_pct`, `desnivel_medido_m` y `notas` |

Protocolo sugerido: en cada tramo, medir con un inclinometro (app del celular sobre una regla o
tabla de 1 m apoyada en el anden) en el inicio, la mitad y el final, y anotar el promedio en
`pendiente_medida_pct`. Si se puede, anotar tambien el desnivel entre los extremos (altimetro o
contando escalones). Con la planilla llena se decide el DEM: gana el que tenga menor error en los
tramos discrepantes, y los controles dicen si el metodo de medicion es confiable.
