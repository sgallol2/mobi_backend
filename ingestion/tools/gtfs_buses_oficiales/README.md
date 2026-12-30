# GTFS de buses con fuentes oficiales (PoC)

Construye el feed de 31 rutas de la zona piloto que no estan en otro feed: 30 de la capa MR de la
Alcaldia de Medellin y la C6-016A del Metro. En la 041D y la 24 la operacion es la **observada** con
telemetria; en 27, la **legal** (14 de resoluciones de 2025 y 13 de fichas transcritas a mano); 2 llevan supuestos.
Lista y supuestos en [`config/buses_zona_piloto.json`](config/buses_zona_piloto.json); actos y
correspondencia de codigos en [`config/resoluciones.json`](config/resoluciones.json) y
[`fichas-transcritas.json`](../../data/operacion/fichas-transcritas.json).

No usa datos de ColombiaTransit: solo sirvio de indice para saber que actos buscar. Las otras rutas de la zona ya estan en `alimentadoras-*`
(telemetria) e `integrados-2024-ext-*` (horario oficial de 2024): el perfil `piloto` de OTP las junta.

## Uso

```cmd
py extraer_resoluciones.py config\resoluciones.json
..\gtfs_alimentadoras\.venv\Scripts\python velocidad_por_calle.py config\velocidad_por_calle.json
..\gtfs_alimentadoras\.venv\Scripts\python construir_gtfs_buses.py config\buses_zona_piloto.json
```

El primero lee los actos del normograma ASTREA y escribe `ingestion/data/operacion/resoluciones-2025.json`
(solo hace falta si cambia un acto). El segundo mide las velocidades (solo si cambian la telemetria o los recorridos). El tercero escribe `ingestion/data/gtfs/<version>/` y registra el feed en `infra/otp/versions.json`. El zip es
determinista. Validar con `gtfs_alimentadoras/validar_gtfs.py`.

## Que es oficial y que es supuesto

| Dato | Clase | Valor |
|---|---|---|
| Recorrido, paraderos y su orden | Oficial | Capas de la Alcaldia (paraderos en su mayoria de 2018) y del Metro |
| Operacion de la 041D y la 24 | Observado | `calibracion/telemetria-secretaria-2026-03.json`, dias laborales |
| Dias, horario e intervalo de 13 rutas | Oficial, transcrito | Despachos por dia o intervalo del acto. Lo que no trae se deduce: [reglas](../../data/operacion/fichas-transcritas.json) |
| Dias, horario e intervalo de 14 rutas | Oficial, **maximo legal** | Laboral, sabado y domingo o festivo. Valle extremo antes de las 04:30 y despues de las 20:30; valle meridiano el resto |
| Tiempo de recorrido de 6, 031 P-C y 031 P-F | Estimado con telemetria | Ritmo de los buses que pasan por la misma calle (45 a 75 % del recorrido); el resto, 12 km/h |
| Dias y horario (255A y C6-016A) | **Supuesto** | Todos los dias, 04:00 a 21:00 |
| Frecuencia (255A y C6-016A) | **Supuesto** | 9 min hasta las 09:00, 10 hasta las 19:00, 18 hasta el cierre |
| Velocidad (26 rutas) | **Supuesto** | 12 km/h, paradas incluidas |
| Accesibilidad | Desconocida | `0` en paradas y viajes |

Sirve para saber **si hay una ruta entre dos puntos**, no para prometer esperas ni horas de llegada.

## Velocidad por calle

`velocidad_por_calle.py` mide cuanto tardan los buses de siete rutas con telemetria en cada tramo de 50 m y
usa ese ritmo en las rutas que pasan por la misma calle en el mismo sentido. Se valido escondiendo una ruta
a la vez y estimandola con las otras seis (error absoluto medio):

| Trayecto | Por calle | 12 km/h |
|---|---|---|
| 2 km | 2,1 min | 3,4 min |
| 3 km | 2,9 min | 4,8 min |
| 5 km | 5,0 min | 7,4 min |

- Gana en las siete rutas. Para la vuelta completa empata con los 12 km/h, que se calibraron con esas mismas
  rutas: por eso mejora la hora en cada paradero, no la duracion total.
- Solo se aplica con al menos 45 % del recorrido medido, el mismo minimo de la validacion.
- Son buses de una sola empresa, en dias laborales de marzo de 2026.

## Correcciones a la geometria

- **Regresos dibujados al reves.** En la capa MR muchos sentidos `Destino-Origen` estan digitalizados
  en contravia de sus paraderos. Se detecta comparando el ajuste de los paraderos en ambos sentidos y
  se invierte la linea.
- **Recorridos en partes desordenadas** (56 y 57): se unen en el orden que deja menos huecos.
- **Paraderos lejos del recorrido** (5, entre 62 y 376 m): se conservan y quedan como advertencia en
  `reporte.json`.

## Limites

- **El maximo legal no es la frecuencia real.** El acto dice cada cuanto debe pasar el bus como maximo;
  la telemetria puede mostrar esperas mayores. El intervalo de hora pico se guarda pero no se usa: los
  actos no dicen a que horas es.
- **14 de las 27 equivalencias son provisionales** (9 de 14 en los actos de 2025 y 5 de 13 en las fichas). En 2025, el acto renumero o fusiono la ruta sin publicar la
  correspondencia. Cordoba y Torres (260-1) y Clinica y Brisas (260-2) son hoy una sola ruta cada par:
  como cada una lleva el intervalo completo, el servicio puede quedar sobrestimado.
- El recorrido es el de la capa (agosto de 2025), anterior a la Res. 88689 (octubre de 2025) y a la
  Res. 52363 de 2026, que cambio los de 006, 024 y 041 ([pendiente](../../data/datos-faltantes.md)).
- Los intervalos se copian como estan publicados, aunque parezcan un error (263-1i, sabado: pico 7,
  valle extremo 10, meridiano 16).
- Cada sentido es un viaje aparte: seguir a bordo en el extremo de la ruta cuenta como transbordo.
- Licencia CC BY-SA en los datos de la Alcaldia: si se publica el feed, hay que atribuir y compartir
  igual. La atribucion va en `attributions.txt`.
