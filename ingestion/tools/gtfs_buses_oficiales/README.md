# GTFS de buses con fuentes oficiales (PoC)

Construye el feed de 31 rutas de la zona piloto que no estan en otro feed: 30 de la capa MR de la
Alcaldia de Medellin y la C6-016A del Metro. En la 041D y la 24 la operacion es la **observada** con
telemetria; en 14, el **maximo legal** de cuatro resoluciones de 2025; las otras 15 llevan supuestos.
Lista y supuestos en [`config/buses_zona_piloto.json`](config/buses_zona_piloto.json); actos y
correspondencia de codigos en [`config/resoluciones.json`](config/resoluciones.json).

No usa datos de ColombiaTransit: solo sirvio de indice para saber que actos buscar. Las otras rutas de la zona ya estan en `alimentadoras-*`
(telemetria) e `integrados-2024-ext-*` (horario oficial de 2024): el perfil `local-oficial` de OTP
las junta.

## Uso

```cmd
py extraer_resoluciones.py config\resoluciones.json
..\gtfs_alimentadoras\.venv\Scripts\python construir_gtfs_buses.py config\buses_zona_piloto.json
```

El primero lee los actos del normograma ASTREA y escribe `ingestion/data/operacion/resoluciones-2025.json`
(solo hace falta si cambia un acto). El segundo escribe `ingestion/data/gtfs/<version>/` y registra el feed en `infra/otp/versions.json`. El zip es
determinista. Validar con `gtfs_alimentadoras/validar_gtfs.py`.

## Que es oficial y que es supuesto

| Dato | Clase | Valor |
|---|---|---|
| Recorrido, paraderos y su orden | Oficial | Capas de la Alcaldia (paraderos en su mayoria de 2018) y del Metro |
| Operacion de la 041D y la 24 | Observado | `calibracion/telemetria-secretaria-2026-03.json`, dias laborales |
| Dias, horario e intervalo de 14 rutas | Oficial, **maximo legal** | Laboral, sabado y domingo o festivo. Valle extremo antes de las 04:30 y despues de las 20:30; valle meridiano el resto |
| Dias y horario (15 rutas) | **Supuesto** | Todos los dias, 04:00 a 21:00 |
| Frecuencia (15 rutas) | **Supuesto** | 9 min hasta las 09:00, 10 hasta las 19:00, 18 hasta el cierre |
| Velocidad (29 rutas) | **Supuesto** | 12 km/h, paradas incluidas |
| Accesibilidad | Desconocida | `0` en paradas y viajes |

Sirve para saber **si hay una ruta entre dos puntos**, no para prometer esperas ni horas de llegada.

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
- **9 de las 14 equivalencias son provisionales:** el acto renumero o fusiono la ruta sin publicar la
  correspondencia. Cordoba y Torres (260-1) y Clinica y Brisas (260-2) son hoy una sola ruta cada par:
  como cada una lleva el intervalo completo, el servicio puede quedar sobrestimado.
- El recorrido es el de la capa (agosto de 2025), anterior a la Res. 88689 (octubre de 2025).
- Los intervalos se copian como estan publicados, aunque parezcan un error (263-1i, sabado: pico 7,
  valle extremo 10, meridiano 16).
- Cada sentido es un viaje aparte: seguir a bordo en el extremo de la ruta cuenta como transbordo.
- Licencia CC BY-SA en los datos de la Alcaldia: si se publica el feed, hay que atribuir y compartir
  igual. La atribucion va en `attributions.txt`.
