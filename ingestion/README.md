# Ingesta de telemetria (flujo 6.3)

Implementa el flujo de ingesta de la seccion 6.3 de la propuesta de arquitectura:

```
CSV en S3 Raw ──(preparar)──► zona de trabajo: particiones por hora, ordenadas y depuradas
                                   │
EventBridge rate(1 minute) ──► Lambda tick ──► EventEnvelope{VehiclePosition} ──► Kafka
                                   │            topic telemetry.vehicle-position, clave = vehiculo
                                   └─ checkpoint (cursor, ultimo instante por vehiculo)
```

Aun no incluye el despliegue en AWS (Terraform) ni el consumidor de Monitoreo.

## Arquitectura hexagonal

| Capa | Modulos | Responsabilidad |
|---|---|---|
| Dominio | `domain/telemetry.py`, `quality.py`, `replay_clock.py` | Modelo interno (`TelemetryRecord`), banderas de calidad, depuracion, fuera de orden y reloj de reproduccion |
| Aplicacion | `application/ports.py`, `prepare.py`, `tick.py`, `config.py` | Puertos (`Almacen`, `FuenteTelemetria`, `ReferenciaGtfs`, `CodificadorEventos`, `Publicador`) y casos de uso |
| Infraestructura | `infrastructure/*`, `infrastructure/contracts/` (codigo generado) | CSV de la Secretaria, S3 o disco, catalogo GTFS (zip), codificador GTFS-RT, Kafka / memoria / JSONL |
| Entrada (adaptadores primarios) | `infrastructure/entrypoints/lambda_handler.py`, `cli.py`, `wiring.py` | Lambda y CLI local sobre la misma composicion |

Cambiar la fuente a MQTT, WebSocket o HTTP es agregar otro adaptador de `FuenteTelemetria`
(para una fuente en vivo, con un proceso persistente en ECS en lugar de Lambda).

## Que hace cada paso

**Preparar** (una vez por fuente, o cuando llega un CSV nuevo):

1. Une PASAJEROS (pings) y RECORRIDOS (despachos) por `nombrearchivo`.
2. Traduce al modelo interno: instantes de hora de Medellin a UTC, coma decimal, km/h a m/s,
   `vehicle_key = <source_id>:<idvehiculo>`, `source_record_ref = <nombrearchivo>#<consecutivo>`
   (unico en las 246.048 filas).
3. Depura: coordenadas o instantes invalidos a cuarentena; duplicados exactos descartados.
4. Escribe `replay/<source_id>/particiones/<fecha>/<hora>.jsonl.gz`, `cuarentena.jsonl.gz` y
   `manifest.json`.

**Tick** (cada minuto):

1. El reloj calcula hasta donde de la fuente corresponde publicar "ahora".
   - `alineado` (velocidad 1): el historico se corre a la fecha de hoy conservando la hora del
     dia. Coincide con el horario del GTFS. Al cambiar el dia, la reproduccion vuelve a empezar
     (`repetir`).
   - `acelerado`: avanza `velocidad` veces mas rapido desde el primer tick.
2. Si el atraso supera `max_atraso_min` (p. ej. el laboratorio estuvo apagado), salta hacia
   adelante en lugar de publicar horas de posiciones viejas de golpe, y lo registra.
3. Lee solo las particiones del tramo, ordena por instante y marca `OUT_OF_ORDER` lo que sea
   mas viejo que lo ya publicado del vehiculo (relevante para fuentes en vivo).
4. Mapea al GTFS y publica. **Solo si el lote completo se publico**, avanza el checkpoint.

### Mapeo a GTFS-RT

| Campo | Valor |
|---|---|
| `vehicle.id` / clave Kafka | `vehicle_key` (orden por vehiculo dentro de la particion) |
| `vehicle.label`, `license_plate` | Placa |
| `vehicle.wheelchair_accessible` | `WHEELCHAIR_ACCESSIBLE` si la placa esta en la lista curada de flota; si no, `UNKNOWN` |
| `trip.route_id`, `trip_id`, `direction_id` | Del GTFS: `route_short_name` = codigo de la fuente segun `regla_codigo_ruta` (`"041 I"` -> `041` -> `90210`, `90210_CIRCULAR`) |
| `trip.start_date`, `start_time` | Salida del despacho en reloj simulado: identifica la ejecucion de un viaje por frecuencias |
| `position`, `timestamp` | Posicion, velocidad (m/s) e instante simulado |
| `ingestion.*` | Fuente, modo `REPLAY`, corrida, instante original, version del GTFS, referencias al registro y al despacho, codigo de ruta original, banderas y conteo de pasajeros |

Rutas que no existen en el GTFS se publican sin `trip` y con `ROUTE_NOT_IN_GTFS`: Monitoreo
las vera como `UNMATCHED`.

### Idempotencia

`event_id = uuid5(run_id, ancla del reloj, source_record_ref)`. Si Kafka recibe un lote y el
checkpoint no alcanza a guardarse, el reintento publica los mismos `event_id` y Monitoreo los
descarta (`processed_event`). Una vuelta nueva (otro dia) tiene otra ancla y por tanto ids nuevos.

## Uso local

La carpeta `ingestion/` es el paquete Python (`domain`, `application`, `infrastructure`, `tests`,
como en la seccion 12.1), mas `tools/` (constructor GTFS) y `data/` (fuentes y salidas, ver
`data/README.md`). Los comandos se ejecutan desde la raiz del backend.

```cmd
py -m venv ingestion\.venv
ingestion\.venv\Scripts\python -m pip install -r ingestion\requirements-dev.txt
ingestion\.venv\Scripts\python ingestion\scripts\gen_proto.py
ingestion\.venv\Scripts\python -m pytest ingestion
ingestion\.venv\Scripts\python -m ingestion preparar --config ingestion\config\replay_041.local.json
ingestion\.venv\Scripts\python -m ingestion simular --config ingestion\config\replay_041.local.json ^
  --desde 2026-12-09T06:00:00-05:00 --hasta 2026-12-09T07:00:00-05:00 --salida jsonl:ingestion\data\trabajo\eventos.jsonl
```

Con Docker no hace falta el entorno virtual: `npm run docker:full` construye `ingestion/Dockerfile`,
ejecuta `preparar` una vez y deja `tick` publicando en el Kafka local cada minuto (replica de
EventBridge + Lambda). Ver la seccion "Entorno local con Docker" del README del backend.

`--salida` acepta `memoria`, `jsonl:<ruta>` (eventos decodificados para revisar el contrato) o
`kafka` (requiere `KAFKA_BOOTSTRAP=host:9092`). `tick` ejecuta un solo tick (`--ahora` opcional).

Entradas: CSV en `ingestion/data/raw/secretaria/`, placas accesibles en `ingestion/data/raw/flota/`
y el GTFS en `ingestion/data/gtfs/` (lo genera `ingestion/tools/gtfs_041`). La zona de trabajo
local es `ingestion/data/trabajo/` (no versionada).

## Lambda

- Runtime Python 3.13, handlers `ingestion.infrastructure.entrypoints.lambda_handler.handler_tick` y
  `...handler_preparar`. Variables: `CONFIG_URI` (s3://...) y `KAFKA_BOOTSTRAP` (IP privada del
  broker). En la VPC del broker, con su security group (seccion 6.3, paso 4).
- Paquete `ingestion/build/lambda.zip` (~1,4 MB): dependencias compiladas para Linux, el paquete
  sin datos ni herramientas y el codigo generado de los contratos.

```cmd
ingestion\.venv\Scripts\python ingestion\scripts\build_lambda.py
```

El despliegue (S3, EventBridge, Lambda, Kafka en EC2) esta en `infra/ingestion/`.

## Resultado con datos reales

`preparar` sobre el CSV completo (22 s): 246.048 pings validos de 7 rutas, 0 en cuarentena,
0 duplicados, 112 vehiculos; 23.422 (9.5 %) sin despacho en RECORRIDOS (`NO_DISPATCH`, la salida
se toma de `nombrearchivo`).

`simular` de 06:00 a 07:00 (61 ticks): el primer tick salto de 00:00 a 05:50 por atraso y
luego publico 2.009 eventos, exactamente los pings del CSV en ese tramo, todos con `event_id`
distinto. Los de la 041 salen con `route_id=90210` y `trip_id=90210_CIRCULAR`; los de las
demas rutas, con `ROUTE_NOT_IN_GTFS`.

**La 041 alterna de variante por dia**: `041 D` opera los dias pares (16, 18, 20, 24, 26 de
marzo) y `041 I` los impares (17, 19, 21, 25, 27); el 23 (festivo) hubo ambas. Elegir el dia de
replay (`replay.inicio` / `fin`) segun la variante que se quiera mostrar; por defecto, el 19
(`041 I`).

## Pendiente

- Desplegar `infra/ingestion` en el Learner Lab y repetir la prueba de punta a punta contra AWS
  (la local esta en `src/modules/monitoring/README.md`).
- Paso 7 de la seccion 6.3: consumidor historico a S3/Parquet.
- Confirmar con el equipo la extension de `IngestionInfo` (campos 7-11) y la lista de flota
  accesible con el operador.
