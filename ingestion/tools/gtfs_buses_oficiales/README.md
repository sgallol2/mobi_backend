# GTFS de buses con fuentes oficiales (PoC)

Construye el feed de 31 rutas de la zona piloto que no estan en otro feed: 30 de la capa MR de la
Alcaldia de Medellin y la C6-016A del Metro. En la 041D y la 24 la operacion es la **observada** con
telemetria; las otras 29 **no tienen horario en ninguna fuente** y llevan supuestos. Lista y supuestos en
[`config/buses_zona_piloto.json`](config/buses_zona_piloto.json).

No usa datos de ColombiaTransit. Las otras rutas de la zona ya estan en `alimentadoras-*`
(telemetria) e `integrados-2024-ext-*` (horario oficial de 2024): el perfil `local-oficial` de OTP
las junta.

## Uso

```cmd
..\gtfs_alimentadoras\.venv\Scripts\python construir_gtfs_buses.py config\buses_zona_piloto.json
```

Escribe `ingestion/data/gtfs/<version>/` y registra el feed en `infra/otp/versions.json`. El zip es
determinista. Validar con `gtfs_alimentadoras/validar_gtfs.py`.

## Que es oficial y que es supuesto

| Dato | Clase | Valor |
|---|---|---|
| Recorrido, paraderos y su orden | Oficial | Capas de la Alcaldia (paraderos en su mayoria de 2018) y del Metro |
| Operacion de la 041D y la 24 | Observado | `calibracion/telemetria-secretaria-2026-03.json`, dias laborales |
| Dias y horario (29 rutas) | **Supuesto** | Todos los dias, 04:00 a 21:00 |
| Frecuencia (29 rutas) | **Supuesto** | 9 min hasta las 09:00, 10 hasta las 19:00, 18 hasta el cierre |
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

- Cada sentido es un viaje aparte: seguir a bordo en el extremo de la ruta cuenta como transbordo.
- Licencia CC BY-SA en los datos de la Alcaldia: si se publica el feed, hay que atribuir y compartir
  igual. La atribucion va en `attributions.txt`.
