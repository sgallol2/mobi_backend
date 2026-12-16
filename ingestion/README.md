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

## Plan: receptores, `telemetry.raw` y normalizador

Diseño acordado en [docs/eventos-kafka.md](../docs/eventos-kafka.md) (seccion 5). La ingesta se divide en
receptores, que solo reciben y escriben tal cual en `telemetry.raw`, y un normalizador, que consume
`telemetry.raw`, valida, empareja con el GTFS y publica en `telemetry.vehicle-position`. Asi, recibir
no depende de que la traduccion funcione. Estado: nada implementado; hoy `tick` publica directo en
`telemetry.vehicle-position`.

Puntos del codigo actual que el plan cambia:

- `application/tick.py` (`ejecutar_tick`) hace todo en un paso: reloj de replay y checkpoint, fuera
  de orden (`marcar_fuera_de_orden` con `ultimo_por_vehiculo`), GTFS (`ReferenciaGtfs`), codificacion
  y publicacion.
- `infrastructure/gtfs_rt_encoder.py` corre los instantes al reloj simulado (`ctx.reloj.a_simulado`)
  y calcula `event_id = uuid5(run_id, ancla del reloj, source_record_ref)`.
- `application/prepare.py` ya valida (`depurar`: cuarentena de coordenadas o instantes invalidos).
- `ContextoPublicacion` (`application/ports.py`) lleva el reloj.
- El despliegue sigue en Lambda + EventBridge (`infra/ingestion/lambda.tf`, `lambda_handler.py`),
  aunque el diseño ya lo cambio a una EC2 de ingesta con Docker Compose.

### Etapa 1. Base comun (raw, normalizador y replay)

Objetivo: el piloto usa la arquitectura final de punta a punta sin depender de ninguna agencia.

0. Decisiones:
   - El replay se comporta como una agencia simulada: publica un JSON por registro con los
     instantes ya corridos al reloj simulado; el instante original y la corrida van en `attributes`.
     Correr el reloj es parte de la simulacion, no de la traduccion.
   - La validacion pasa al normalizador (igual para todas las fuentes). `preparar` queda para unir
     PASAJEROS y RECORRIDOS, particionar por hora y ordenar.
   - `event_id` unico para todas las fuentes: hash de `source_id`, vehiculo y `event_ts` (en el
     replay el instante simulado cambia cada dia, asi que las vueltas dan ids distintos).
   - Registro de fuentes inicial: archivo `fuentes.json` en la ingesta (luego, quizas tabla de transport).
1. Guardar una salida de referencia: `simular` con `--salida jsonl:` sobre un dia del CSV. El
   camino nuevo debe dar los mismos `VehiclePosition` salvo `event_id` e `ingest_ts`.
2. Contrato: `raw.proto` (`RawTelemetry`, `ReceiverType`) en `libs/contracts/proto/mobi/events/v1/`;
   regenerar stubs con `scripts/gen_proto.py`. El backend NestJS no lo necesita.
3. Topics `telemetry.raw` y `telemetry.raw.rejected` (clave `source_id`) en `kafka-init` de
   `docker-compose.yml` y en `infra/ingestion/kafka_user_data.sh.tftpl`.
4. Puertos: `Decodificador` (bytes -> lista de `TelemetryRecord`, uno por `content_type`) y
   `RegistroFuentes`; quitar el reloj de `ContextoPublicacion`.
5. Receptor de replay: `ejecutar_tick` conserva reloj, checkpoint y salto por atraso; corre los
   instantes y publica `RawTelemetry` (`receiver_type = REPLAY`) en `telemetry.raw`. Ya no marca
   fuera de orden, no empareja con el GTFS ni codifica. El checkpoint avanza solo si Kafka confirma.
6. Normalizador: caso de uso `normalizar_lote` y adaptador consumidor (grupo `ingestion-normalizer`):
   - decodificador segun la fuente (primero `secretaria_json`);
   - validacion con `domain/quality.py`; lo invalido a `telemetry.raw.rejected` con `reject_reason`;
   - fuera de orden con el ultimo instante por vehiculo en memoria (cada fuente la procesa una sola
     instancia porque la clave es `source_id`; si se pierde el estado, monitoring igual descarta
     posiciones viejas);
   - GTFS y `CodificadorGtfsRt` sin reloj;
   - publica en `telemetry.vehicle-position` y despues confirma su posicion en `telemetry.raw`.
7. Entradas y despliegue: `cli.py` con `preparar`, `replay` (bucle) y `normalizar` (bucle);
   servicios `ingestion-replay` e `ingestion-normalizer` en Docker Compose (misma imagen); Terraform
   pasa de Lambda + EventBridge a la EC2 de ingesta y se retira `lambda_handler.py`.
8. Pruebas: adaptar `tests/test_tick.py`; pruebas del normalizador (decodificacion, rechazo, fuera de
   orden, `event_id`, duplicados); comparacion con la salida de referencia; punta a punta local
   (replay -> raw -> normalizador -> monitoring llena `vehicle_state`). monitoring no cambia.
9. Documentacion: este README y el estado de la etapa en `docs/eventos-kafka.md`.

### Etapa 2. Receptor HTTP (las agencias nos envian datos)

1. Contrato: `POST /telemetry/v1/positions`, formatos aceptados (GTFS-RT, JSON), respuestas `202`
   (guardado en Kafka), `4xx`, `429` y `503`; la agencia reintenta con espera creciente y envia
   `Idempotency-Key`.
2. Autenticacion por agencia (API key u OAuth client credentials); `source_id` sale de la credencial;
   credenciales en un gestor de secretos.
3. Servicio pequeño en Python: revisa tamaño y tipo, escribe `RawTelemetry` con `acks=all` y solo
   entonces responde `202`; limites por agencia y cuota de Kafka por `client.id`.
4. Decodificadores de esos formatos en el normalizador.
5. Despliegue opcion A (seccion 5.2 de `docs/eventos-kafka.md`): contenedor en la EC2 de ingesta,
   regla por host `ingest.<dominio>` en el ALB, security group que solo acepta al ALB; en local,
   puerto 8081.
6. Metricas por fuente: recibidos, rechazados, ultima recepcion.
7. Pruebas: contrato, autenticacion, `503` con Kafka caido y reintento sin duplicados.

### Etapa 3. Consultor de APIs y feeds GTFS-RT (pull)

1. Fuente en el registro: URL, frecuencia, credenciales y formato.
2. Consultor por fuente con `ETag`/`If-Modified-Since`, reintentos con espera creciente y respeto
   del limite de la agencia; publica cada respuesta como `RawTelemetry` `PULL`.
3. Bufer local limitado si Kafka no esta disponible (descarta lo mas viejo).
4. Decodificador GTFS-RT `VehiclePositions` en el normalizador: divide por vehiculo; las posiciones
   repetidas entre consultas se descartan por `event_id`.
5. Contenedor `ingestion-poller` en la EC2 de ingesta (salida por NAT Gateway).
6. Prueba con un feed GTFS-RT publico o de prueba; registrar los huecos cuando la API falle.

### Etapa 4. Cliente de stream (WebSocket o SSE), solo si una agencia lo exige

1. Cliente con reconexion y espera creciente; guarda el ultimo id (`Last-Event-ID` u offset) para retomar.
2. Opcional: dos replicas a la vez, duplicados descartados por `event_id`.
3. Decodificador del formato de la agencia.

### Fuera de las etapas

- `lake-sink` no existe: sin el no hay copia de `telemetry.raw` en S3 Raw, cuarentena en S3 ni Trusted.
- Separar datos reales y simulados cuando llegue la primera fuente en vivo (entorno, prefijo de
  topics o topic aparte para replays).
- Decidir si el registro de fuentes pasa a una tabla de transport.
- Opcional: tres brokers o MSK, y el receptor HTTP como servicio propio (opcion C).
- Al crecer el volumen: subir particiones cuando el lag crezca; ajustar disco y retencion de Kafka.

## Pendiente

- Desplegar `infra/ingestion` en el Learner Lab y repetir la prueba de punta a punta contra AWS
  (la local esta en `src/modules/monitoring/README.md`).
- Paso 7 de la seccion 6.3: consumidor historico a S3/Parquet.
- Confirmar con el equipo la extension de `IngestionInfo` (campos 7-11) y la lista de flota
  accesible con el operador.
