# Ingesta de telemetria

Recibe la telemetria de las agencias y la publica como GTFS-RT para Monitoreo. Sigue el diseño de
[docs/eventos-kafka.md](../docs/eventos-kafka.md) (seccion 5): los receptores solo reciben y escriben
tal cual en `telemetry.raw`; el normalizador traduce, valida y publica. Asi, recibir no depende de
que la traduccion funcione: si el normalizador cae, lo recibido espera en Kafka.

```mermaid
flowchart TB
    CSV[("S3 Raw<br/>CSV de la Secretaria")]
    TRB[("Zona de trabajo<br/>particiones por hora<br/>y checkpoint")]
    REP["replay<br/>agencia simulada<br/>un tick por minuto"]
    AG["Agencias"]
    REC["receptor HTTP<br/>POST /telemetry/v1/positions<br/>202 solo con Kafka confirmado"]
    RAW{{"telemetry.raw<br/>RawTelemetry tal cual<br/>clave source_id"}}
    NOR["normalizador<br/>grupo ingestion-normalizer<br/>registro de fuentes, decodificador,<br/>calidad, GTFS"]
    VP{{"telemetry.vehicle-position<br/>EventEnvelope + VehiclePosition<br/>clave vehiculo"}}
    REJ{{"telemetry.raw.rejected<br/>original + reject_reason"}}
    MON["Monitoreo"]
    LS["lake-sink<br/>grupo lake-sink"]
    LAGO[("S3 Raw y Trusted<br/>JSONL.gz y Parquet")]

    CSV -- preparar --> TRB --> REP
    REP -- "API key, Idempotency-Key,<br/>reintentos" --> REC
    AG -- "API key" --> REC
    REC --> RAW --> NOR
    NOR --> VP --> MON
    NOR --> REJ
    RAW & VP & REJ -.-> LS --> LAGO
```

El replay entra por el mismo receptor que una agencia real. El receptor de consulta (APIs y feeds
GTFS-RT) es la etapa 3 del plan, al final de este documento.

## Arquitectura hexagonal

| Capa | Modulos | Responsabilidad |
|---|---|---|
| Dominio | `domain/telemetry.py`, `quality.py`, `replay_clock.py` | Modelo interno (`TelemetryRecord`), banderas de calidad, depuracion, fuera de orden y reloj de reproduccion |
| Aplicacion | `application/ports.py`, `prepare.py`, `tick.py`, `receive.py`, `normalize.py`, `lake_sink.py`, `historical_load.py`, `compact.py`, `config.py` | Puertos (`Almacen`, `FuenteTelemetria`, `Publicador`, `CodificadorRecepcion`, `SalidaReplay`, `RegistroFuentes`, `Credenciales`, `Limitador`, `RegistroIdempotencia`, `Metricas`, `Decodificador`, `ReferenciaGtfs`, `CodificadorEventos`) y casos de uso: preparar, tick del replay, recibir, normalizar, lake-sink (`TraductorLago`, `SerializadorLago`), carga del historico (`TraductorHistorico`) y compactacion (`CombinadorLago`) |
| Infraestructura | `infrastructure/*`, `infrastructure/contracts/` (codigo generado) | CSV de la Secretaria, S3 o disco, `RawTelemetry` (`raw_codec.py`), decodificadores, registro de fuentes y credenciales en JSON, limitador, idempotencia y metricas en memoria, cliente HTTP del replay, catalogo GTFS (zip), codificador GTFS-RT, consumidor y publicador de Kafka, memoria, JSONL, formatos del lago (`lake_formats.py`: JSONL.gz y Parquet; `lake_historical.py`: filas del historico) |
| Entrada (adaptadores primarios) | `infrastructure/http_receiver.py` (FastAPI), `entrypoints/cli.py`, `wiring.py` | Procesos `recibir`, `replay`, `normalizar` y `lake-sink`, y comandos `crear-clave`, `preparar`, `tick`, `simular`, `historico` y `compactar` |

Una fuente nueva es un receptor (si llega por otro protocolo), un decodificador (si llega en otro
formato) y una entrada en el registro de fuentes. El resto no cambia.

## Que hace cada paso

**Preparar** (una vez por fuente historica, o cuando llega un CSV nuevo):

1. Une PASAJEROS (pings) y RECORRIDOS (despachos) por `nombrearchivo`.
2. Traduce al modelo interno: instantes de hora de Medellin a UTC, coma decimal, km/h a m/s,
   `vehicle_key = <source_id>:<idvehiculo>`, `source_record_ref = <nombrearchivo>#<consecutivo>`
   (unico en las 246.048 filas).
3. Escribe `replay/<source_id>/particiones/<fecha>/<hora>.jsonl.gz` ordenadas por instante,
   `cuarentena.jsonl.gz` (solo registros sin instante) y `manifest.json`. No valida coordenadas ni
   quita duplicados: eso lo hace el normalizador, igual que con cualquier agencia.

**Historico** (comando `historico`; una vez por fuente, o cuando llega un CSV nuevo): carga los CSV
en Trusted sin pasar por Kafka, un archivo por dia real, con `source_mode=HISTORICAL`. Repetirlo
reescribe los mismos archivos.

```
python -m ingestion historico --config ingestion/config/historico.local.json
```

Con los CSV de marzo de 2026: 246.048 filas en 12 dias, 19 MB y unos 30 s. Las subidas (190.460) y
bajadas (166.929) coinciden con el CSV. A 23.422 filas les falta el despacho (`NO_DISPATCH`), casi todas
del 16 de marzo, que RECORRIDOS casi no trae: su hora de salida sale del nombre del archivo.

**Compactar** (comando `compactar`; una vez al dia, despues de medianoche): une los archivos pequenos de
lake-sink en uno por dia y `source_mode`, sin `event_id` repetidos. No toca el dia en curso ni el
historico. **Borra los originales** despues de comprobar el archivo unido; `--simular` solo informa.

```
python -m ingestion compactar --config ingestion/config/lake_sink.local.json --simular
```

Los dos aceptan `--lago s3://<bucket>` para trabajar sobre el lago de AWS con las credenciales de la
terminal. Todavia ningun proceso los ejecuta solo.

**Tick del receptor de replay** (proceso `replay`, cada `--cada` segundos):

1. El reloj calcula hasta donde de la fuente corresponde publicar "ahora".
   - `alineado` (velocidad 1): el historico se corre a la fecha de hoy conservando la hora del
     dia. Coincide con el horario del GTFS. Al cambiar el dia, la reproduccion vuelve a empezar
     (`repetir`).
   - `acelerado`: avanza `velocidad` veces mas rapido desde el primer tick.
2. Si el atraso supera `max_atraso_min` (p. ej. el laboratorio estuvo apagado), salta hacia
   adelante en lugar de publicar horas de posiciones viejas de golpe, y lo registra.
3. Lee solo las particiones del tramo y corre los instantes al reloj simulado (el historico queda
   en `original_event_ts`) y los entrega por la salida configurada:
   - `--salida http://<receptor>` (Docker y la EC2): como una agencia, en envios de hasta 500
     registros (`secretaria_json`), con `Idempotency-Key` deterministica (corrida, vuelta y
     registros) y `X-Replay-Run-Id`. Ante `429`, `503` o un error de red reintenta con espera
     creciente (respeta `Retry-After`, hasta 5 intentos); un `4xx` definitivo falla el tick.
   - `--salida kafka | memoria | jsonl:` (pruebas y `simular`): un `RawTelemetry` `REPLAY` por
     registro directo en `telemetry.raw`.
4. **Solo si se entrego el lote completo** (Kafka o el receptor confirmaron), avanza el
   checkpoint. Si el tick falla, el siguiente repite el tramo con las mismas claves: lo ya
   guardado no se duplica.

**Receptor HTTP** (proceso `recibir`, documentacion interactiva en `/docs`):

| | |
|---|---|
| Ruta | `POST /telemetry/v1/positions`; ademas `GET /health` y `GET /metrics` |
| Credencial | `Authorization: Bearer <api key>` o `X-API-Key`. Por agencia; en `config/credenciales*.json` solo va su SHA-256 (`crear-clave` la genera). El `source_id` sale de la credencial |
| Cuerpo | Tal cual en `RawTelemetry.payload` (hasta 1 MiB). `Content-Type` segun el formato de la fuente: JSON para `mobi_json_v1` y `secretaria_json`, `application/x-protobuf` para `gtfs_rt` |
| `202` | Kafka confirmo la escritura (`acks=all`). Cuerpo: `raw_id`, `source_id`, `received_at`; `duplicate: true` si la `Idempotency-Key` ya se habia guardado (24 h, en memoria) |
| `400` / `401` / `403` / `413` / `415` | Cuerpo vacio o `Idempotency-Key` invalida / sin credencial valida / fuente inactiva o que no envia por HTTP / demasiado grande / tipo no aceptado. No reintentar |
| `429` | Supero `limite_por_minuto` de la fuente (cubeta de fichas). Reintentar despues de `Retry-After` |
| `503` | Kafka no confirmo en ~10 s. Reintentar con la misma `Idempotency-Key` despues de `Retry-After` |

El receptor no decodifica ni valida el contenido: un cuerpo bien autenticado pero ilegible se
acepta y el normalizador lo envia a `telemetry.raw.rejected` (`DECODE_ERROR`). `X-Replay-Run-Id`
solo se guarda (`attributes.replay_run_id`) si la fuente es `simulada`. El productor vence lo
que no entrego en 9 s, antes de responder `503`: asi un `503` nunca termina escrito y el
reintento no lo duplica.

Formato publico recomendado a las agencias (`mobi_json_v1`):

```json
{"positions": [{"vehicle_id": "6522", "timestamp": "2026-12-16T07:05:00-05:00",
                "lat": 6.2801, "lon": -75.5512, "plate": "EQR887", "speed_mps": 5.2,
                "route_code": "041 I", "trip_ref": "despacho-123",
                "trip_start": "2026-12-16T07:00:00-05:00", "boarded": 1, "alighted": 0,
                "record_id": "abc-1"}]}
```

Obligatorios `vehicle_id`, `timestamp` (con zona horaria), `lat` y `lon`. `gtfs_rt` acepta un
`FeedMessage` con entidades `vehicle` (las demas se ignoran); `start_date`/`start_time` se leen en
la zona horaria de la fuente.

**Normalizador** (proceso `normalizar`, consumidor de `telemetry.raw`):

1. Busca la fuente en el registro de fuentes (`config/fuentes.local.json`): formato, zona horaria,
   regla de rutas del GTFS, flota accesible y caja de coordenadas validas. El `source_id` sale de
   la recepcion, nunca del contenido.
2. Decodifica con el decodificador del formato: `mobi_json_v1`, `gtfs_rt` o `secretaria_json`.
3. Aplica las reglas de calidad: coordenadas o instantes invalidos, instantes mas de 5 minutos
   posteriores a la recepcion e ids o placas de mas de 64 caracteres van a `telemetry.raw.rejected`
   con el original y su motivo; los repetidos dentro del lote se descartan; lo mas viejo que el
   ultimo instante del vehiculo se marca `OUT_OF_ORDER` (estado en memoria: cada fuente la procesa
   una sola instancia porque la clave es `source_id`).
4. Empareja con el GTFS, codifica y publica. **Solo despues** confirma su posicion en
   `telemetry.raw`; si la publicacion falla, el proceso termina sin confirmar y Docker lo reinicia.

Rechazos posibles: `UNKNOWN_SOURCE`, `INACTIVE_SOURCE`, `UNSUPPORTED_FORMAT`, `DECODE_ERROR`,
`ENCODE_ERROR`, `INVALID_RAW_ENVELOPE`, `INVALID_COORD`, `INVALID_TS`, `FUTURE_TS`, `INVALID_ID`.

### Mapeo a GTFS-RT

| Campo | Valor |
|---|---|
| `vehicle.id` / clave Kafka | `vehicle_key` (orden por vehiculo dentro de la particion) |
| `vehicle.label`, `license_plate` | Placa |
| `vehicle.wheelchair_accessible` | `WHEELCHAIR_ACCESSIBLE` si la placa esta en la flota accesible de la fuente (sin distinguir mayusculas, espacios ni guiones); si no, `UNKNOWN` |
| `trip.route_id`, `trip_id`, `direction_id` | Del GTFS: `route_short_name` = codigo de la fuente segun `gtfs_regla_codigo_ruta` (`"041 I"` -> `041` -> `90210`, `90210_CIRCULAR`) |
| `trip.start_date`, `start_time` | Salida del despacho (en el replay, en reloj simulado): identifica la ejecucion de un viaje por frecuencias |
| `position`, `timestamp` | Posicion, velocidad (m/s) e instante (en el replay, simulado) |
| `ingestion.*` | Fuente, modo (`REPLAY` si la fuente es `simulada` o llego por el receptor de replay; si no, `LIVE`), corrida, instante recibido, instante original, version del GTFS, referencias al registro y al despacho, codigo de ruta original, banderas y conteo de pasajeros |

Rutas que no existen en el GTFS se publican sin `trip` y con `ROUTE_NOT_IN_GTFS`: Monitoreo
las vera como `UNMATCHED`.

### Idempotencia

`event_id = uuid5(vehicle_key, event_ts en UTC)`, igual para todas las fuentes: la misma posicion
recibida dos veces (reintento de una agencia, consultas repetidas, o un lote que se relee porque
no alcanzo a confirmarse) tiene el mismo id y Monitoreo la descarta (`processed_event`). En el
replay, una vuelta nueva (otro dia) tiene otros instantes simulados y por tanto ids nuevos.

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
rem Replay + normalizador en el mismo proceso, sin Kafka (salida decodificada para revisar):
ingestion\.venv\Scripts\python -m ingestion simular --config ingestion\config\replay_041.local.json ^
  --normalizador ingestion\config\normalizador.local.json ^
  --desde 2026-12-09T06:00:00-05:00 --hasta 2026-12-09T07:00:00-05:00 --salida jsonl:ingestion\data\trabajo\eventos.jsonl
```

| Comando | Que hace |
|---|---|
| `recibir --config <receptor> [--puerto 8081] [--salida kafka]` | Receptor HTTP de las agencias hacia `telemetry.raw` |
| `crear-clave --source-id <fuente> [--nombre ...]` | API key nueva: la clave (se muestra una vez) y la entrada con su hash para el archivo de credenciales |
| `preparar --config <replay>` | Particiona el historico en la zona de trabajo |
| `replay --config <replay> [--cada 60] --salida http://localhost:8081` | Agencia simulada: un tick cada `--cada` segundos de reloj real, por el receptor HTTP (`INGESTION_API_KEY`) o `--salida kafka` directo |
| `normalizar --config <normalizador> --salida kafka` | Consume `telemetry.raw` y publica en `telemetry.vehicle-position` y `telemetry.raw.rejected` |
| `lake-sink --config <lago> [--cada 120]` | Copia los tres topics al lago (S3 o `ingestion/data/lago`): Raw en JSONL.gz y Trusted en Parquet; `--cada` anula `cada_s` |
| `tick --config <replay> [--ahora ...]` | Un solo tick |
| `simular --config <replay> --desde ... --hasta ... [--cada 60]` | Ticks con reloj ficticio, sin esperar |

`--salida` acepta `memoria`, `jsonl:<ruta>` (mensajes decodificados) o `kafka` (requiere
`KAFKA_BOOTSTRAP=host:9092`); en `replay`, `tick` y `simular`, tambien `http(s)://<receptor>` con
la API key de la fuente en `INGESTION_API_KEY`. En `tick` y `simular`, `--normalizador <config>` pasa lo que el
replay publicaria en `telemetry.raw` por el normalizador sin Kafka; sin el, la salida recibe
los `RawTelemetry`.

Con Docker no hace falta el entorno virtual: `npm run docker:full` construye `ingestion/Dockerfile`,
ejecuta `preparar` una vez y deja `ingestion-receiver` (http://localhost:8081/docs),
`ingestion-replay` (que envia al receptor), `ingestion-normalizer` e `ingestion-lake-sink` (escribe en `ingestion/data/lago` cada `LAKE_SINK_CADA_S`, 60 s por defecto) corriendo contra el Kafka local. Ver la seccion "Entorno local con Docker" del README del backend.

Configuracion (`config/`):

| Archivo | Contenido |
|---|---|
| `replay_041.local.json` | Receptor de replay: fuente cruda, zona de trabajo, ventana y modo del reloj, topic |
| `normalizador.local.json` | GTFS, registro de fuentes, topics y grupo de consumidores |
| `fuentes.local.json` | Registro de fuentes: por `source_id`, receptor (`HTTP_PUSH`, `PULL`, `REPLAY`), `simulada`, formato, `limite_por_minuto`, zona horaria, regla de rutas, flota accesible y estado |
| `receptor.local.json` | Receptor HTTP: registro de fuentes, credenciales, topic, tamaño maximo |
| `lake_sink.local.json` | lake-sink: raiz del lago, zona horaria de las particiones, topics, grupo y vaciado (`cada_s`, `max_mensajes`) |
| `credenciales.local.json` | Hashes de las API keys. La unica entrada es la clave de prueba del replay local, que esta en claro en `docker-compose.yml`: solo sirve en local |

Entradas: CSV en `ingestion/data/raw/secretaria/`, placas accesibles en `ingestion/data/raw/flota/`
y el GTFS en `ingestion/data/gtfs/` (lo genera `ingestion/tools/gtfs_alimentadoras`). La zona de trabajo
local es `ingestion/data/trabajo/` y el lago local, `ingestion/data/lago/` (no versionados).

## Despliegue

EC2 de ingesta con la misma imagen (`ingestion/Dockerfile`): Terraform sube el codigo y la
configuracion a S3, la instancia construye la imagen y levanta `ingestion-receiver`,
`ingestion-normalizer`, `ingestion-lake-sink` e `ingestion-replay` (este ultimo despues de `preparar`, con la API key que
Terraform genera y guarda en SSM). Ver `infra/ingestion/`.

## Resultado con datos reales

`preparar` sobre el CSV completo (22 s): 246.048 pings validos de 7 rutas, 0 en cuarentena,
0 duplicados, 112 vehiculos; 23.422 (9.5 %) sin despacho en RECORRIDOS (`NO_DISPATCH`, la salida
se toma de `nombrearchivo`).

`simular` de 06:00 a 07:00 (61 ticks): el primer tick salto de 00:00 a 05:50 por atraso y
luego publico 2.009 eventos, exactamente los pings del CSV en ese tramo, todos con `event_id`
distinto. Los de la 041 salen con `route_id=90210` y `trip_id=90210_CIRCULAR`; los de las
demas rutas, con `ROUTE_NOT_IN_GTFS` (con el GTFS de entonces, solo la 041; con
`alimentadoras-2026.12.1` tambien se emparejan la 022, 023, 024 y 042).

**La 041 alterna de variante por dia**: `041 D` opera los dias pares (16, 18, 20, 24, 26 de
marzo) y `041 I` los impares (17, 19, 21, 25, 27); el 23 (festivo) hubo ambas. Elegir el dia de
replay (`replay.inicio` / `fin`) segun la variante que se quiera mostrar; por defecto, el 19
(`041 I`).

## Plan: receptores, `telemetry.raw` y normalizador

Diseño en [docs/eventos-kafka.md](../docs/eventos-kafka.md) (seccion 5).

### Etapa 1. Base comun (raw, normalizador y replay): hecha

El piloto usa la arquitectura final de punta a punta sin depender de ninguna agencia.

- Contrato `libs/contracts/proto/mobi/events/v1/raw.proto` (`RawTelemetry`, `ReceiverType`; los
  valores llevan el prefijo `RECEIVER_TYPE_` porque proto3 no admite dos `REPLAY` en el paquete).
- Topics `telemetry.raw` y `telemetry.raw.rejected` (3 particiones, clave `source_id`) en
  `docker-compose.yml` y en la EC2 de Kafka.
- Receptor de replay (`application/tick.py`), normalizador (`application/normalize.py`, consumidor
  en `infrastructure/consumers.py`) y registro de fuentes en JSON.
- `preparar` ya no valida; el instante original va en el cuerpo (`original_event_ts`) y la corrida
  en `attributes.replay_run_id`.
- Despliegue: de Lambda + EventBridge a la EC2 de ingesta (`infra/ingestion/ingestion.tf`); se
  retiraron `lambda_handler.py`, `build_lambda.py` y `lambda.tf`.

Verificacion (16 de diciembre de 2026):

- Comparacion con la salida anterior (19 de marzo, 05:00-09:00 en reloj simulado): 6.822 de
  6.822 `VehiclePosition` identicos salvo `event_id`, `trace_id` e `ingest_ts`.
- 27 pruebas de la ingesta (`test_tick.py` adaptado, `test_normalize.py` nuevo) y 28 de
  Monitoreo, incluida la de contrato con los fixtures regenerados (solo cambio el `event_id`).
- Punta a punta con `npm run docker:full`: replay -> `telemetry.raw` -> normalizador ->
  Monitoreo aplica las posiciones en `transport_monitoring.vehicle_state`. Con el normalizador
  detenido un minuto, lo recibido quedo en `telemetry.raw`; al reiniciarlo proceso el lote
  pendiente y el lag volvio a 0.
- Terraform: `terraform validate` correcto; falta desplegarlo en el Learner Lab.

### Etapa 2. Receptor HTTP (las agencias nos envian datos): hecha

El replay es la primera "agencia": envia por HTTP con su API key, como lo haria una real.

- Contrato `POST /telemetry/v1/positions` (seccion "Receptor HTTP" arriba), con OpenAPI en `/docs`.
- `application/receive.py` (caso de uso) y `infrastructure/http_receiver.py` (FastAPI + Uvicorn);
  credenciales por hash (`credentials.py`), limitador, idempotencia y metricas en memoria
  (`memory_stores.py`).
- Decodificadores `mobi_json_v1` (formato publico) y `gtfs_rt` (sirve tambien para la etapa 3).
- Replay con salida HTTP (`infrastructure/http_client.py`): `SalidaReplay` con `SalidaRaw` y
  `SalidaHttp`.
- Docker Compose: `ingestion-receiver` (puerto 8081, healthcheck) y el replay enviandole.
- Terraform: contenedor del receptor en la EC2 de ingesta (red Docker `mobi-ingestion`), API key
  del replay con `random_password` en SSM `SecureString` (en S3 solo su hash), puerto 8081 cerrado
  salvo `receiver_ingress_cidrs` / `receiver_ingress_sg_ids`, y `extra_api_keys` para agencias.

Verificacion (16 de diciembre de 2026):

- 53 pruebas de la ingesta: `test_receptor.py` (202, 401, 403, 413, 415, 400, 429, 503 con
  `Retry-After`, idempotencia, `X-Replay-Run-Id` solo en fuentes simuladas, metricas y OpenAPI),
  `test_decoders.py` y `test_replay_http.py` (reintentos y punta a punta replay -> HTTP ->
  normalizador sin Kafka).
- La comparacion de la etapa 1 sigue en 6.822 de 6.822 identicos.
- Docker: replay -> receptor -> `telemetry.raw` -> normalizador -> Monitoreo. Con Kafka detenido
  un minuto, el receptor respondio `503`, el replay reintento y, al volver Kafka, se entrego el
  tramo pendiente sin duplicados en el normalizador.
- Terraform: `terraform validate` correcto; falta desplegarlo en el Learner Lab (el proveedor
  `random` y el parametro SSM no se han probado alli).

Queda para cuando haya una agencia real: TLS y la regla `ingest.<dominio>` en un ALB (hoy no
existe ninguno en `infra/`), idempotencia y limites compartidos si hay mas de una replica (hoy en
memoria de un solo proceso), y la cuota de Kafka por `client.id`.

### Etapa 3. Consultor de APIs y feeds GTFS-RT (pull)

1. Fuente en el registro: URL, frecuencia, credenciales y formato.
2. Consultor por fuente con `ETag`/`If-Modified-Since`, reintentos con espera creciente y respeto
   del limite de la agencia; publica cada respuesta como `RawTelemetry` `PULL`.
3. Bufer local limitado si Kafka no esta disponible (descarta lo mas viejo).
4. El decodificador GTFS-RT ya existe (etapa 2); las posiciones repetidas entre consultas se
   descartan por `event_id`.
5. Contenedor `ingestion-poller` en la EC2 de ingesta (salida por NAT Gateway).
6. Prueba con un feed GTFS-RT publico o de prueba; registrar los huecos cuando la API falle.

### Etapa 4. Cliente de stream (WebSocket o SSE), solo si una agencia lo exige

1. Cliente con reconexion y espera creciente; guarda el ultimo id (`Last-Event-ID` u offset) para retomar.
2. Opcional: dos replicas a la vez, duplicados descartados por `event_id`.
3. Decodificador del formato de la agencia.

### Fuera de las etapas

- `lake-sink`: hecho (seccion 5.7 de `docs/eventos-kafka.md`). Carga del historico y compactacion de
  Trusted: hechas. Faltan las tablas en Glue/Athena y Refined.
- Separar datos reales y simulados cuando llegue la primera fuente en vivo (entorno, prefijo de
  topics o topic aparte para replays).
- Decidir si el registro de fuentes pasa a una tabla de transport.
- Opcional: tres brokers o MSK, y el receptor HTTP como servicio propio (opcion C).
- Credenciales de agencias en un gestor de secretos o en una tabla, en lugar del JSON en S3.
- Al crecer el volumen: subir particiones cuando el lag crezca; ajustar disco y retencion de Kafka.

## Pendiente

- Desplegar `infra/ingestion` (EC2 de ingesta con el receptor) en el Learner Lab y repetir la
  prueba de punta a punta contra AWS (la local esta en `src/modules/monitoring/README.md`).
- Paso 7 de la seccion 6.3: hecho con lake-sink; faltan Glue, Athena y Refined.
- Confirmar con la Secretaria o el operador si la hora y la posicion de PASAJEROS son de la apertura
  o del cierre de puertas, y que diferencia hay entre `041 D` y `041 I`. Afecta a Refined.
- Confirmar con el equipo la extension de `IngestionInfo` (campos 7-11) y la lista de flota
  accesible con el operador.
