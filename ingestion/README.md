# Ingesta de telemetria

Recibe la telemetria de las agencias y la publica como GTFS-RT para Monitoreo. Sigue el diseño de
[docs/eventos-kafka.md](../docs/eventos-kafka.md) (seccion 5): los receptores solo reciben y escriben
tal cual en `telemetry.raw`; el normalizador traduce, valida y publica. Asi, recibir no depende de
que la traduccion funcione: si el normalizador cae, lo recibido espera en Kafka.

```
CSV en S3 Raw ──(preparar)──► zona de trabajo: particiones por hora, ordenadas
                                   │
receptor de replay (agencia simulada, un tick por minuto) ──► telemetry.raw
   checkpoint en la zona de trabajo         RawTelemetry, clave = source_id, JSON con reloj simulado
                                                │
normalizador (grupo ingestion-normalizer) ◄─────┘
   registro de fuentes -> decodificador -> calidad -> GTFS -> EventEnvelope{VehiclePosition}
      ├──► telemetry.vehicle-position (clave = vehiculo) ──► Monitoreo
      └──► telemetry.raw.rejected (original + reject_reason)
```

Los receptores HTTP (agencias que nos envian) y de consulta (APIs y feeds GTFS-RT) son las
etapas 2 y 3 del plan, al final de este documento.

## Arquitectura hexagonal

| Capa | Modulos | Responsabilidad |
|---|---|---|
| Dominio | `domain/telemetry.py`, `quality.py`, `replay_clock.py` | Modelo interno (`TelemetryRecord`), banderas de calidad, depuracion, fuera de orden y reloj de reproduccion |
| Aplicacion | `application/ports.py`, `prepare.py`, `tick.py`, `normalize.py`, `config.py` | Puertos (`Almacen`, `FuenteTelemetria`, `Publicador`, `CodificadorRecepcion`, `RegistroFuentes`, `Decodificador`, `ReferenciaGtfs`, `CodificadorEventos`) y casos de uso: preparar, tick del replay y normalizar |
| Infraestructura | `infrastructure/*`, `infrastructure/contracts/` (codigo generado) | CSV de la Secretaria, S3 o disco, `RawTelemetry` (`raw_codec.py`), decodificadores, registro de fuentes JSON, catalogo GTFS (zip), codificador GTFS-RT, consumidor y publicador de Kafka, memoria, JSONL |
| Entrada (adaptadores primarios) | `infrastructure/entrypoints/cli.py`, `wiring.py` | Procesos `replay` y `normalizar`, y comandos `preparar`, `tick`, `simular` |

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

**Tick del receptor de replay** (proceso `replay`, cada `--cada` segundos):

1. El reloj calcula hasta donde de la fuente corresponde publicar "ahora".
   - `alineado` (velocidad 1): el historico se corre a la fecha de hoy conservando la hora del
     dia. Coincide con el horario del GTFS. Al cambiar el dia, la reproduccion vuelve a empezar
     (`repetir`).
   - `acelerado`: avanza `velocidad` veces mas rapido desde el primer tick.
2. Si el atraso supera `max_atraso_min` (p. ej. el laboratorio estuvo apagado), salta hacia
   adelante en lugar de publicar horas de posiciones viejas de golpe, y lo registra.
3. Lee solo las particiones del tramo y corre los instantes al reloj simulado (el historico queda
   en `original_event_ts`). Publica cada registro como JSON en un `RawTelemetry`
   (`receiver_type = REPLAY`, `attributes.replay_run_id`, `raw_id` deterministico).
4. **Solo si Kafka confirmo el lote completo**, avanza el checkpoint.

**Normalizador** (proceso `normalizar`, consumidor de `telemetry.raw`):

1. Busca la fuente en el registro de fuentes (`config/fuentes.local.json`): formato, zona horaria,
   regla de rutas del GTFS, flota accesible y caja de coordenadas validas. El `source_id` sale de
   la recepcion, nunca del contenido.
2. Decodifica con el decodificador del formato (hoy `secretaria_json`).
3. Aplica las reglas de calidad: coordenadas o instantes invalidos van a `telemetry.raw.rejected`
   con el original y su motivo; los repetidos dentro del lote se descartan; lo mas viejo que el
   ultimo instante del vehiculo se marca `OUT_OF_ORDER` (estado en memoria: cada fuente la procesa
   una sola instancia porque la clave es `source_id`).
4. Empareja con el GTFS, codifica y publica. **Solo despues** confirma su posicion en
   `telemetry.raw`; si la publicacion falla, el proceso termina sin confirmar y Docker lo reinicia.

Rechazos posibles: `UNKNOWN_SOURCE`, `INACTIVE_SOURCE`, `UNSUPPORTED_FORMAT`, `DECODE_ERROR`,
`INVALID_RAW_ENVELOPE`, `INVALID_COORD`, `INVALID_TS`.

### Mapeo a GTFS-RT

| Campo | Valor |
|---|---|
| `vehicle.id` / clave Kafka | `vehicle_key` (orden por vehiculo dentro de la particion) |
| `vehicle.label`, `license_plate` | Placa |
| `vehicle.wheelchair_accessible` | `WHEELCHAIR_ACCESSIBLE` si la placa esta en la flota accesible de la fuente; si no, `UNKNOWN` |
| `trip.route_id`, `trip_id`, `direction_id` | Del GTFS: `route_short_name` = codigo de la fuente segun `gtfs_regla_codigo_ruta` (`"041 I"` -> `041` -> `90210`, `90210_CIRCULAR`) |
| `trip.start_date`, `start_time` | Salida del despacho (en el replay, en reloj simulado): identifica la ejecucion de un viaje por frecuencias |
| `position`, `timestamp` | Posicion, velocidad (m/s) e instante (en el replay, simulado) |
| `ingestion.*` | Fuente, modo (`REPLAY` o `LIVE`, segun el receptor), corrida, instante recibido, instante original, version del GTFS, referencias al registro y al despacho, codigo de ruta original, banderas y conteo de pasajeros |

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
| `preparar --config <replay>` | Particiona el historico en la zona de trabajo |
| `replay --config <replay> [--cada 60] --salida kafka` | Receptor de replay: un tick cada `--cada` segundos de reloj real hacia `telemetry.raw` |
| `normalizar --config <normalizador> --salida kafka` | Consume `telemetry.raw` y publica en `telemetry.vehicle-position` y `telemetry.raw.rejected` |
| `tick --config <replay> [--ahora ...]` | Un solo tick |
| `simular --config <replay> --desde ... --hasta ... [--cada 60]` | Ticks con reloj ficticio, sin esperar |

`--salida` acepta `memoria`, `jsonl:<ruta>` (mensajes decodificados) o `kafka` (requiere
`KAFKA_BOOTSTRAP=host:9092`). En `tick` y `simular`, `--normalizador <config>` pasa lo que el
replay publicaria en `telemetry.raw` por el normalizador sin Kafka; sin el, la salida recibe
los `RawTelemetry`.

Con Docker no hace falta el entorno virtual: `npm run docker:full` construye `ingestion/Dockerfile`,
ejecuta `preparar` una vez y deja `ingestion-replay` e `ingestion-normalizer` corriendo contra el
Kafka local. Ver la seccion "Entorno local con Docker" del README del backend.

Configuracion (`config/`):

| Archivo | Contenido |
|---|---|
| `replay_041.local.json` | Receptor de replay: fuente cruda, zona de trabajo, ventana y modo del reloj, topic |
| `normalizador.local.json` | GTFS, registro de fuentes, topics y grupo de consumidores |
| `fuentes.local.json` | Registro de fuentes: por `source_id`, formato, zona horaria, regla de rutas, flota accesible y estado |

Entradas: CSV en `ingestion/data/raw/secretaria/`, placas accesibles en `ingestion/data/raw/flota/`
y el GTFS en `ingestion/data/gtfs/` (lo genera `ingestion/tools/gtfs_041`). La zona de trabajo
local es `ingestion/data/trabajo/` (no versionada).

## Despliegue

EC2 de ingesta con la misma imagen (`ingestion/Dockerfile`): Terraform sube el codigo y la
configuracion a S3, la instancia construye la imagen y levanta `ingestion-normalizer` e
`ingestion-replay` (este ultimo despues de `preparar`). Ver `infra/ingestion/`.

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

- Desplegar `infra/ingestion` (EC2 de ingesta) en el Learner Lab y repetir la prueba de punta a
  punta contra AWS (la local esta en `src/modules/monitoring/README.md`).
- Paso 7 de la seccion 6.3: consumidor historico a S3/Parquet.
- Confirmar con el equipo la extension de `IngestionInfo` (campos 7-11) y la lista de flota
  accesible con el operador.
