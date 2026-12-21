# Eventos y Kafka

Complementa a [esquemas-datos.md](esquemas-datos.md), que define las tablas de cada modulo (incluidas `outbox_event` y `processed_event`) y el mapa de modulos (seccion 0.4).

## 1. Regla y criterio de migracion

**Regla (acordada).** Los modulos del monolito se comunican siempre por puertos en proceso, tambien para eventos. Kafka solo conecta con lo que esta fuera del monolito: la ingesta de telemetria (seccion 5), que produce, y lake-sink, que escribe el lago.

**Por que.** Los modulos comparten proceso y base de datos; los publicadores y consumidores de eventos corren en el worker. Pasar un evento entre ellos por Kafka lo llevaria a la EC2 del broker para volver al mismo worker, sumaria grupos de consumidores y haria depender alertas y recalculos de un broker de una sola instancia. En la telemetria Kafka si se justifica:

- los productores son otros procesos, en otra EC2 y en otro lenguaje;
- separa recibir de traducir: lo recibido queda en `telemetry.raw` aunque el normalizador falle o se despliegue;
- dos consumidores independientes (monitoring y lake-sink) avanzan a su ritmo;
- retiene mensajes si el worker se cae y permite reprocesar;
- conserva el orden por vehiculo con la clave de particion;
- una agencia nueva solo agrega un receptor o un decodificador; monitoring no cambia.

El volumen no es el argumento: el CSV de Transportes Aranjuez Santa Cruz (112 vehiculos, ~190.000 posiciones por dia habil) son unos 3 mensajes por segundo.

**Criterio de migracion a Kafka.** Cada outbox entrega por puerto a un solo modulo consumidor (columna `dispatched_at`). El consumo de un evento pasa a Kafka si necesita mas de un modulo consumidor, si su consumidor sale del monolito (otro servicio o un proceso aparte, como un modelo de predicciones) o si un consumidor nuevo necesita releer eventos pasados. Como los eventos de dominio ya se publican en Kafka para el lago, basta con agregar un grupo de consumidores al topic y dejar de usar `dispatched_at` en ese outbox; productores, contratos, topics y `processed_event` no cambian.

## 2. Como viaja un evento entre modulos

- **Puerto:** interfaz que define el modulo que publica, sin saber quien recibe. Ej.: incidents define `ReportEventSubscriber.onReportStatusChanged(evento)`.
- **Implementar el puerto:** el modulo consumidor escribe un adaptador que cumple la interfaz y lo registra en NestJS con el token del puerto.
- **Invocar un caso de uso:** el adaptador llama al caso de uso del consumidor, que ejecuta la accion completa en su propia transaccion (ej.: `ConsolidateAlertFromReport` en monitoring).
- **Publicador del outbox (relay):** proceso del modulo productor, solo en el worker. Lee las filas pendientes de su `outbox_event` con `FOR UPDATE SKIP LOCKED`, las entrega por puerto y las publica en Kafka para el lago.

Ejemplo: un administrador confirma un reporte de rampa dañada.

```mermaid
sequenceDiagram
    participant API as incidents (api)
    participant DB as PostgreSQL schema incidents
    participant W as Publicador de incidents (worker)
    participant M as monitoring (worker)
    participant K as Kafka incident.report
    participant L as lake-sink

    API->>DB: Una transaccion: UPDATE report, INSERT report_status_history, INSERT outbox_event
    W->>DB: SELECT filas con dispatched_at o published_at nulo
    W->>M: puerto ReportEventSubscriber: reporte confirmado
    M->>M: si event_id esta en processed_event lo ignora, si no crea active_alert y su outbox_event
    W->>DB: UPDATE dispatched_at = now()
    W->>K: publica payload, clave = aggregate_id
    K-->>W: confirmacion
    W->>DB: UPDATE published_at = now()
    K->>L: lake-sink escribe en S3 Trusted
```

Luego el publicador de monitoring entrega `ALERT_ACTIVATED` a journeys, que recalcula los viajes activos afectados, y el evento se publica en `monitoring.operational-event` para el lago.

**Garantias:**

- **Atomicidad:** el evento se escribe en la misma transaccion que el cambio; si esta falla, no hay evento.
- **Destinos independientes:** entrega por puerto y publicacion en Kafka tienen cada una su columna. Si Kafka cae, alertas y recalculos siguen; solo se retrasa el lago.
- **Al menos una vez:** si el worker cae antes de marcar `dispatched_at`, el evento se repite y el consumidor lo descarta con `processed_event` (o una clave unica natural).
- **Orden:** por `created_at`; con varios workers habria que ordenar por `aggregate_id`.
- **Reintentos:** `attempts` cuenta los fallos; las filas atascadas se pueden mostrar en el panel.
- **Consumidor costoso:** journeys recalcula con un limite de consultas simultaneas al motor y omite los viajes que ya tienen `ROUTE_RECALCULATED` para esa `alert_id`.
- **Limpieza:** las filas con todas sus entregas hechas se borran tras un periodo de retencion.

## 3. Formato de los mensajes

### 3.1 `EventEnvelope`

Sobre comun en Protocol Buffers para todos los mensajes, en Kafka y por puerto, salvo `telemetry.raw` (seccion 3.2). Es el `payload` de `outbox_event`. Vive en `libs/contracts/proto/mobi/events/v1/envelope.proto` y lo comparten la ingesta (Python) y el backend (NestJS). `OperationalEvent`, `JourneyEvent` y `ReportEvent` aun no estan definidos; sus numeros de campo estan reservados.

```protobuf
syntax = "proto3";
package mobi.events.v1;

import "google/protobuf/timestamp.proto";
import "gtfs-realtime.proto";

enum SourceMode {
  SOURCE_MODE_UNSPECIFIED = 0;
  LIVE = 1;       // fuente en vivo
  REPLAY = 2;     // historicos con reloj simulado (agencia simulada o receptor de replay)
  SIMULATED = 3;  // datos sinteticos
}

message EventEnvelope {
  string event_id = 1;        // UUID deterministico (ver reglas)
  string event_type = 2;      // p. ej. "telemetry.vehicle-position" o "ALERT_ACTIVATED"
  int32 schema_version = 3;
  google.protobuf.Timestamp event_ts = 4;  // instante del hecho; en REPLAY, en reloj simulado
  string trace_id = 5;
  IngestionInfo ingestion = 6;  // solo telemetria

  oneof payload {
    transit_realtime.VehiclePosition vehicle_position = 20;  // telemetry.vehicle-position
    transit_realtime.TripUpdate trip_update = 21;            // telemetry.trip-update
    // Pendientes: OperationalEvent = 30, JourneyEvent = 31, ReportEvent = 32
  }
  reserved 30, 31, 32;
}

message IngestionInfo {
  string source_id = 1;
  SourceMode source_mode = 2;
  string replay_run_id = 3;
  google.protobuf.Timestamp ingest_ts = 4;
  google.protobuf.Timestamp original_event_ts = 5;  // instante en la fuente (UTC)
  string gtfs_version = 6;
  // Extension de la prueba de concepto (por confirmar).
  string source_record_ref = 7;        // p. ej. "<nombrearchivo>#<consecutivo>"
  string source_trip_ref = 8;          // despacho en la fuente
  string source_route_code = 9;        // p. ej. "041 I"
  repeated string quality_flags = 10;  // p. ej. OUT_OF_ORDER, ROUTE_NOT_IN_GTFS
  PassengerCounts passenger_counts = 11;
}

message PassengerCounts {  // sensor de puertas; sujeto a errores
  int32 boarded = 1;
  int32 alighted = 2;
}
```

Reglas:

- **Solo cambios compatibles:** no se reutilizan numeros de campo; `schema_version` sube si cambia el significado.
- **`event_id`:** en telemetria lo deriva el normalizador de `source_id`, vehiculo y `event_ts`, para que reintentos y copias den el mismo id: `uuid5(vehicle_key|event_ts en UTC)`, igual para todas las fuentes. En el replay, `event_ts` es el instante simulado, asi que cada vuelta diaria tiene ids nuevos. En eventos de dominio es el `outbox_id`. Los consumidores descartan duplicados por este campo.
- **`event_type`:** en telemetria repite el topic; en dominio es el tipo concreto (`ALERT_ACTIVATED`, `REPORT_STATUS_CHANGED`...).
- **`ingestion`:** solo en telemetria.
- **Clave de particion:** no va en el sobre; es la clave del mensaje Kafka (`vehicle_key` en telemetria, `aggregate_id` en dominio).
- **Datos personales:** ningun payload incluye restricciones de accesibilidad; lake-sink pseudonimiza `user_id` antes de escribir en Trusted.

### 3.2 `RawTelemetry`

Sobre de `telemetry.raw` y `telemetry.raw.rejected` (`libs/contracts/proto/mobi/events/v1/raw.proto`). El receptor guarda los bytes tal como llegaron, sin interpretarlos, con los datos de la recepcion.

```protobuf
message RawTelemetry {
  string raw_id = 1;                    // UUID del receptor
  string source_id = 2;                 // de la credencial o del registro de fuentes, nunca del cuerpo
  ReceiverType receiver_type = 3;
  string receiver_id = 4;               // instancia que lo recibio
  google.protobuf.Timestamp received_at = 5;
  string content_type = 6;              // p. ej. application/x-protobuf (GTFS-RT), application/json, text/csv
  string request_id = 7;                // Idempotency-Key, ETag o nombre del archivo
  bytes payload = 8;                    // contenido original
  string payload_uri = 9;               // si supera ~1 MB: ubicacion en S3 Raw
  map<string, string> attributes = 10;  // metadatos de transporte (URL, cabeceras)
  string reject_reason = 11;            // solo en telemetry.raw.rejected
}

enum ReceiverType {
  RECEIVER_TYPE_UNSPECIFIED = 0;
  RECEIVER_TYPE_HTTP_PUSH = 1;  // la agencia nos envia
  RECEIVER_TYPE_PULL = 2;       // consultamos su API o feed
  RECEIVER_TYPE_STREAM = 3;     // WebSocket o SSE
  RECEIVER_TYPE_FILE = 4;       // archivos en S3 o SFTP
  RECEIVER_TYPE_REPLAY = 5;     // replay escribiendo directo en Kafka (simular, pruebas); en Docker y AWS envia por HTTP_PUSH
}
```

La clave es `source_id` (o `source_id:vehiculo` si una fuente grande lo expone sin interpretar el contenido). El formato se identifica por `content_type` y el registro de fuentes, no por el topic.

## 4. Topics

| Topic | Payload | `event_type` | Productor | Consumidores por Kafka | Por puerto | Clave | Estado |
|---|---|---|---|---|---|---|---|
| `telemetry.raw` | `RawTelemetry` | - | Receptores (hoy, el HTTP; el replay envia por el) | Normalizador; lake-sink (original a S3 Raw) | - | `source_id` | Implementado (con lake-sink) |
| `telemetry.raw.rejected` | `RawTelemetry` + `reject_reason` | - | Normalizador (no decodificable o invalido) | lake-sink (cuarentena en S3 Raw) | - | `source_id` | Implementado (con lake-sink) |
| `telemetry.vehicle-position` | `VehiclePosition` + `IngestionInfo` | el topic | Normalizador | monitoring (`vehicle_state`); lake-sink (`vehicle_position`) | - | `vehicle_key` | Implementado (con lake-sink) |
| `telemetry.trip-update` | `TripUpdate` + `IngestionInfo` | el topic | Ninguno en el piloto (fuente externa o modelo, seccion 4 de [motor-rutas-gtfs.md](motor-rutas-gtfs.md)) | monitoring (`trip_update`, `stop_time_update`); lake-sink | - | Por definir | Se crea cuando haya productor |
| `monitoring.operational-event` | `OperationalEvent` (pendiente) | `ALERT_ACTIVATED`, `ALERT_CLEARED`, `VEHICLE_STALE` | monitoring (outbox) | lake-sink (`operational_event`) | journeys: recalcula viajes afectados | `alert_id` | Por implementar |
| `journey.lifecycle` | `JourneyEvent` (pendiente) | `PLANNED`, `STARTED`, `PAUSED`, `RESUMED`, `DEVIATION_DETECTED`, `ROUTE_RECALCULATED`, `COMPLETED`, `CANCELLED`, `EXPIRED` | journeys (outbox) | lake-sink (`journey_lifecycle_event`) | - | `journey_id` | Por implementar |
| `incident.report` | `ReportEvent` (pendiente) | `REPORT_CREATED`, `REPORT_STATUS_CHANGED` | incidents (outbox) | lake-sink (`report_event`) | monitoring: alertas desde reportes confirmados | `report_id` | Por implementar |

monitoring consume telemetria por Kafka porque su productor esta fuera del monolito; cumple la regla.

## 5. Ingesta de telemetria: receptores y normalizador

Objetivo: recibir telemetria en tiempo real de las agencias sin perder datos cuando una pieza falla o se despliega, y sin que el backend dependa del formato de cada agencia.

La ingesta (`ingestion/`, Python) empezo como un solo proceso que leia el CSV, validaba, emparejaba con el GTFS, convertia a GTFS-RT y publicaba. Si un paso fallaba no se recibia nada; con el CSV no se pierde informacion (el archivo sigue en S3), pero con una fuente en vivo si. Por eso se dividio en dos piezas separadas por Kafka (etapas 1 y 2, seccion 5.5):

```mermaid
flowchart LR
    AG["Agencias<br/>HTTP, API, feed GTFS-RT,<br/>stream o archivos"]
    REC["Receptores<br/>autentican y escriben tal cual"]
    RAW{{"telemetry.raw"}}
    NOR["Normalizador<br/>grupo de consumidores"]
    REJ{{"telemetry.raw.rejected"}}
    VP{{"telemetry.vehicle-position"}}
    MON["monitoring"]
    LS["lake-sink"]
    S3R["S3 Raw<br/>original y cuarentena"]
    S3T["S3 Trusted"]

    AG --> REC --> RAW --> NOR
    NOR --> VP
    NOR --> REJ
    VP --> MON
    VP --> LS
    RAW --> LS
    REJ --> LS
    LS --> S3R
    LS --> S3T
```

### 5.1 Piezas

- **Receptor:** uno por protocolo. Autentica, identifica la fuente y escribe lo recibido en `telemetry.raw` sin interpretarlo. Casi sin logica, admite replicas, y es lo unico que debe estar arriba para no perder datos.
- **Normalizador:** consumidor de `telemetry.raw` que reutiliza la ingesta actual: decodificador por formato (GTFS-RT, JSON, CSV) a `TelemetryRecord`, reglas de calidad, emparejamiento con el GTFS y codificador a `EventEnvelope`. Confirma su posicion en `telemetry.raw` solo despues de publicar. Si falla, lo recibido espera en Kafka; si traduce mal, se corrige y se reprocesa desde el original.
- **Registro de fuentes:** por agencia, `source_id`, tipo de receptor (`HTTP_PUSH`, `PULL`, `REPLAY`), si es `simulada`, formato, limite de solicitudes por minuto, zona horaria, regla para emparejar rutas con el GTFS, flota accesible y estado. Hoy es un JSON de la ingesta (`ingestion/config/fuentes.local.json`; en AWS, `config/fuentes.json` en S3); por decidir si pasa a una tabla de transport (que ya tiene `vehicle_identifier` y `source_route_mapping`).
- **Credenciales:** una API key por agencia; solo se guarda su SHA-256 (`config/credenciales*.json`). Pasan a un gestor de secretos o a una tabla cuando haya agencias reales.
- **Agencia simulada (replay del CSV):** envia por el receptor HTTP con su propia API key, como una agencia real, para que el piloto pruebe el mismo camino (seccion 5.6).

### 5.2 Donde corren los receptores

**Replay, consultor (pull) y cliente de stream** solo hacen conexiones de salida: corren en la EC2 de ingesta (hoy de simulacion), en subred privada, junto al normalizador, y salen a internet por el NAT Gateway. En Docker Compose son contenedores de la misma imagen: `ingestion-replay`, `ingestion-poller` (cuando exista) e `ingestion-normalizer`. El replay se comporta como una agencia: envia al receptor HTTP con su API key.

**El receptor HTTP** debe ser accesible desde internet:

```
Agencia --HTTPS--> ALB (subred publica, ACM) --> receptor HTTP (subred privada) --> Kafka (subred privada)
                   regla por host: ingest.<dominio>
```

Reutiliza el ALB con una regla por host y un grupo de destino propio; solo acepta conexiones del security group del ALB y Kafka sigue sin exponerse. El ALB puede aplicar limites o WAF; la autenticacion por agencia la hace el receptor, un servicio pequeño en Python separado del monolito para que un despliegue del backend no corte la recepcion (evaluacion y prueba de carga en la seccion 5.8).

| Opcion | Disponibilidad | Costo adicional | Comentario |
|---|---|---|---|
| **A. EC2 de ingesta** | Una instancia, una zona | Ninguno | Si cae, las agencias reintentan. Toda la ingesta en una maquina |
| **B. EC2 del api (2 a 4, dos zonas), contenedor aparte** | Alta | Ninguno | No lo afectan los despliegues del backend, pero si la renovacion de instancias del grupo |
| **C. Servicio propio** (autoescalado o ECS Fargate) | Alta | Instancias o tareas | La mas limpia: escala y se despliega por su cuenta |
| **D. API Gateway + Lambda en la VPC** | Alta, administrada | Pago por solicitud | Sin servidores, pero con arranques en frio y otro modelo de despliegue |

**Etapa inicial: opcion A.** Con un solo broker, Kafka ya es el punto unico de falla: un receptor en dos zonas no mejora la disponibilidad real, y los reintentos de las agencias cubren una caida corta de la EC2. **Evolucion:** al pasar a varios brokers o MSK (seccion 5.4), mover a C (o B como paso intermedio). **En local:** un servicio mas de `docker-compose.yml`, con su puerto (p. ej. `8081`).

**Implementado (etapa 2):** contenedor `ingestion-receiver` en la EC2 de ingesta y en Compose (puerto `8081`). Como aun no hay ALB, el security group cierra el `8081` salvo los CIDR o security groups que se autoricen (`receiver_ingress_cidrs`, `receiver_ingress_sg_ids`); TLS y la regla por host llegan con el ALB.

### 5.3 Comportamiento por tipo de fuente

| Fuente | Receptor | Si el receptor falla | Si Kafka no esta disponible | Perdida posible |
|---|---|---|---|---|
| **Pull** (API o feed GTFS-RT de la agencia) | Consultor periodico con `ETag`/`If-Modified-Since`; publica cada respuesta y el normalizador la divide por vehiculo. Dos replicas (duplicados por `event_id`) o una con bloqueo | Al volver se lee el estado actual | Bufer local limitado; descarta lo mas viejo | Posiciones intermedias (propio del pull) |
| **HTTP hacia nosotros** (PUT/POST, webhooks) | Endpoint sin estado (p. ej. `POST /telemetry/v1/positions`); auth por agencia (API key, OAuth client credentials o mTLS); escribe con `acks=all` y **solo entonces responde `202`** | La agencia no recibe `202` y reintenta | Responde `503` y la agencia reintenta | Ninguna si la agencia reintenta; `Idempotency-Key` evita duplicados |
| **Stream** (WebSocket o SSE hacia la agencia) | Cliente con reconexion; guarda el ultimo id. Dos replicas, duplicados por `event_id` | Solo se recupera si la agencia permite retomar (`Last-Event-ID` u offset) | Bufer local limitado | Lo transmitido en la caida, si no se puede retomar |
| **Archivos** (S3, SFTP, replay) | Evento de S3 o revision periodica; publica por bloques o con `payload_uri` | El archivo se reprocesa | Se reintenta | Ninguna |

Reglas comunes: el `source_id` sale de la credencial o del registro, nunca del contenido; cada agencia tiene limites de solicitudes y tamaño y una cuota de Kafka por `client.id`; se miden por fuente los mensajes recibidos y rechazados, la ultima recepcion y el lag del normalizador.

**Sin MQTT.** MQTT esta hecho para miles de dispositivos en redes moviles y para exponerse en internet; Kafka, para pocos servidores en red privada. Las agencias se integran de sistema a sistema (HTTP o GTFS-RT). Si alguna quisiera conectar directamente los GPS de sus buses, se agregaria un broker MQTT administrado (p. ej. AWS IoT Core) con un puente a `telemetry.raw`.

**Las agencias no escriben directo en Kafka:** exigiria conectividad privada y permisos por agencia, y las ataria a nuestro broker. El receptor HTTP cumple ese papel con un contrato simple.

### 5.4 Kafka con un solo broker

En la etapa inicial hay un solo broker. Si no esta disponible, el receptor HTTP responde `503`, pull y stream usan su bufer y los archivos esperan: no se pierde informacion si vuelve antes de que se agoten reintentos y bufers. Con factor de replicacion 1, perder su disco pierde lo que aun no leyeron el normalizador y lake-sink.

**Opcion futura:** tres brokers (RF 3, `min.insync.replicas=2`) en zonas distintas, o Amazon MSK, cuando la operacion con agencias reales lo justifique. Receptores, normalizador y consumidores no cambian.

### 5.5 Etapas de implementacion

1. **Base comun:** `RawTelemetry`, `telemetry.raw`, normalizador (reutilizando `ingestion/`) y replay publicando en `telemetry.raw`. Hecha; detalle y verificacion en [ingestion/README.md](../ingestion/README.md).
2. **Receptor HTTP** (`POST /telemetry/v1/positions`, formatos `mobi_json_v1` y `gtfs_rt`), con el replay como primera agencia. Hecho; resumen en la seccion 5.6, contrato y verificacion en [ingestion/README.md](../ingestion/README.md).
3. **Consultor de APIs y feeds GTFS-RT.**
4. **Cliente de stream,** solo si una agencia lo exige.

### 5.6 Receptor HTTP y agencia simulada (etapa 2)

**Contrato del receptor** (detalle, ejemplos y verificacion en [ingestion/README.md](../ingestion/README.md); documentacion interactiva en `/docs` del receptor):

| | |
|---|---|
| Ruta | `POST /telemetry/v1/positions`; ademas `GET /health` y `GET /metrics` (por fuente: aceptados, rechazados, ultima recepcion) |
| Credencial | `Authorization: Bearer <api key>` o `X-API-Key`; el `source_id` sale de ella |
| Cuerpo | Hasta 1 MiB, guardado tal cual en `RawTelemetry.payload`. `Content-Type` segun el formato de la fuente en el registro |
| Formatos | `mobi_json_v1` (JSON publico propuesto a las agencias: `vehicle_id`, `timestamp` con zona, `lat`, `lon` y opcionales de placa, velocidad, ruta, despacho y pasajeros), `gtfs_rt` (`FeedMessage` con `VehiclePosition`) y `secretaria_json` (solo la agencia simulada) |
| `202` | Kafka confirmo (`acks=all`); cuerpo con `raw_id`. Si la `Idempotency-Key` ya se guardo, `202` con `duplicate: true` y no se escribe de nuevo |
| `4xx` | `400`, `401`, `403` (fuente inactiva o que no envia por HTTP), `413`, `415`: no reintentar |
| `429` / `503` | Limite por minuto superado / Kafka no confirmo en ~10 s. Reintentar con la misma `Idempotency-Key` despues de `Retry-After` |

El receptor no interpreta el contenido: un cuerpo ilegible se acepta y el normalizador lo envia a `telemetry.raw.rejected`. El productor descarta lo que no entrego en 9 s, antes de responder `503`, para que un `503` nunca quede escrito y el reintento no lo duplique (se observo al probar con Kafka detenido).

**Que envia la agencia simulada.** Reproduce el historico de la Secretaria de Movilidad de una empresa (Transportes Aranjuez Santa Cruz; `PASAJEROS` y `RECORRIDOS`, 16 a 27 de marzo de 2026: 246.048 pings, 112 vehiculos, 7 codigos de ruta). **No se limita a la 041**: por defecto reproduce un dia completo con todas sus rutas (`fuente.rutas = null`). El nombre `replay_041` viene de que la 041 fue la primera ruta con GTFS; hoy el GTFS de alimentadoras (`ingestion/tools/gtfs_alimentadoras`) tiene la 041, 022, 023, 024 y 042.

| Dia reproducido (por defecto, 19 de marzo) | |
|---|---|
| Pings | 22.858 de 101 vehiculos, de 03:45 a 22:44 hora local |
| Rutas | `041 I` 7.051 (31 %), `042` 4.083, `024` 4.008, `023` 3.974, `022` 3.742 |
| En Monitoreo | Las cinco rutas del dia se emparejan con el GTFS de alimentadoras (`alimentadoras-kml-2026.12.0`): `041` con `route_id 90210` (viaje `90210_CIRCULAR`), `022` 90203, `023` 90205, `024` 90207 y `042` 90211. Un codigo que no este en el GTFS sale con `ROUTE_NOT_IN_GTFS` y Monitoreo lo ve como `UNMATCHED` |
| Volumen | Una solicitud por tick (60 s) con los pings de ese minuto: mediana 22, maximo 47. Tras un atraso (laboratorio apagado) envia hasta 10 minutos de golpe, en bloques de hasta 500 |

Cada ping lleva: vehiculo (`idvehiculo`), placa, instante, latitud y longitud, velocidad (m/s), codigo de ruta (`041 I`), despacho y su hora de salida, personas que suben y bajan, y la referencia del registro (`<nombrearchivo>#<consecutivo>`). La 041 alterna de variante por dia (`041 D` los pares, `041 I` los impares); `replay.inicio`/`fin` eligen el dia y `fuente.rutas` puede filtrar rutas (p. ej. `["041 I"]`).

**Que replica y que no.** La traduccion del CSV (union de pings y despachos, hora de Medellin a UTC, coma decimal, km/h a m/s) ocurre en `preparar`, del lado de la agencia: la agencia simulada se comporta como una agencia que ya exporta JSON. Desde ahi el camino es el de una agencia real: API key, `Idempotency-Key`, reintentos, receptor, `telemetry.raw`, normalizador (decodificador, calidad, GTFS) y Monitoreo. Diferencias:

- **Reloj:** los instantes se corren a la fecha de hoy conservando la hora del dia (`alineado`), para que coincidan con el horario del GTFS; el original va en `original_event_ts`. Cada dia la reproduccion empieza de nuevo.
- **Marcada como simulada:** la fuente tiene `simulada: true`, asi que sus posiciones salen con `source_mode = REPLAY` y el receptor guarda `X-Replay-Run-Id` (de otra fuente lo ignora).
- **Formato propio:** usa `secretaria_json` (los campos del modelo interno). `mobi_json_v1` y `gtfs_rt` solo estan cubiertos por pruebas hasta que una agencia real los use.
- **Sin internet:** en AWS el replay llega al receptor por la red Docker de la misma EC2; el puerto 8081 esta cerrado hasta que haya un ALB con TLS (seccion 5.2).

### 5.7 lake-sink: copia de los topics al lago

Consumidor con su propio grupo (`lake-sink`) sobre los tres topics de telemetria. No le quita mensajes ni le agrega retraso al normalizador ni a monitoring: cada grupo avanza con sus propios offsets. Codigo en `ingestion/application/lake_sink.py` e `ingestion/infrastructure/lake_formats.py`; comando `python -m ingestion lake-sink`.

| Topic | Destino en S3 (bucket de ingesta) | Formato |
|---|---|---|
| `telemetry.raw` | `raw/telemetry/source_id=<fuente>/ingest_date=<AAAA-MM-DD>/` | JSON Lines con gzip: el `RawTelemetry` completo, `payload` tal cual (texto UTF-8 o base64) |
| `telemetry.raw.rejected` | `raw/quarantine/source_id=<fuente>/ingest_date=<AAAA-MM-DD>/` | Igual, con `reject_reason` |
| `telemetry.vehicle-position` | `trusted/vehicle_position/event_date=<AAAA-MM-DD>/source_mode=<LIVE\|REPLAY>/` | Parquet (snappy), columnas planas: tabla `vehicle_position` de [esquemas-datos.md](esquemas-datos.md), seccion 8 |
| Lo que no cumple el contrato | `raw/undecodable/topic=<topic>/ingest_date=<AAAA-MM-DD>/` | JSON Lines con el mensaje en base64 y el error; nada se descarta |

- **Donde corre:** en la EC2 de ingesta, contenedor `ingestion-lake-sink` de la misma imagen. No en la EC2 de Kafka: alli compite por memoria con el broker (unos 550 MB del JVM en una `t3.small`) y un fallo suyo podria tumbar toda la telemetria; en la de ingesta solo atrasa el lago. Usa unos 40 MB.
- **Por que no Kafka Connect:** seria otro proceso JVM, y escribir Parquet desde protobuf exige un convertidor y un registro de esquemas. En Python se reutilizan los contratos generados y `pyarrow`.
- **Escritura y confirmacion:** acumula lo leido y escribe cada `cada_s` segundos (120 en AWS, 60 en el compose local) o al llegar a `max_mensajes`. Ese intervalo es el atraso maximo del lago: con 120 s, analytics ve datos de hace dos minutos como mucho. Bajarlo mas multiplica los archivos pequenos (uno por particion de Kafka y por fecha en cada escritura: unos 3.600 al dia con 120 s, 10.800 con 30 s), que hacen mas lentas las consultas de Athena; la compactacion los une en archivos diarios. Las vistas en tiempo real (posicion actual de cada bus) no salen del lago sino de monitoring. Confirma los offsets solo despues de escribir todo; si S3 falla, el proceso termina sin confirmar y Docker lo reinicia (al menos una vez). Al detenerse (`docker stop`) escribe lo pendiente.
- **Idempotencia:** un archivo por dataset, particion del lago y particion de Kafka, llamado `part-<topic>-<particion>-<primer offset>-<ultimo offset>`. Releer el mismo tramo sobrescribe el mismo archivo; si el tramo se corta distinto quedan filas repetidas, que la compactacion a Refined elimina por `event_id` (o `raw_id` en Raw).
- **Fechas de particion locales** (`America/Bogota`): el dia de servicio no se parte a las 19:00, que es la medianoche UTC. `source_mode` como particion separa lo simulado de lo real sin filtrar cada consulta.
- **Coordenadas:** GTFS-RT las lleva en float32; se guardan redondeadas a 6 decimales (~0,1 m).
- **Pendiente:** tablas en Glue Data Catalog (o crawler) para consultar con Athena, compactacion de Trusted a Refined, y seudonimizar `user_id` cuando se agreguen los topics de dominio (hoy la configuracion rechaza topics que no sabe escribir).

### 5.8 Receptor: componente aparte y lenguaje

**Decision: servicio aparte del monolito, en Python.** Evaluado el 18 de diciembre de 2026 con una prueba de carga local y confirmado el 21 en la EC2 de ingesta (abajo).

**Por que aparte del monolito.** El receptor no comparte tablas, casos de uso ni transacciones con los modulos: es un adaptador de entrada hacia `telemetry.raw`.

| Criterio | Dentro del monolito | Aparte (actual) |
|---|---|---|
| Perdida de datos | Cada despliegue o reinicio del backend corta la recepcion; lo que la agencia no reintente se pierde | Se despliega solo cuando cambia el receptor; es lo unico que debe estar arriba para no perder datos (5.1) |
| Aislamiento | Una consulta lenta o un pico de usuarios afecta la recepcion, y una agencia que envia de mas afecta a los usuarios | Cada uno falla y escala por su lado |
| Seguridad | Un proceso con dos superficies: usuarios (JWT de Cognito) y agencias (API key) | Solo puede escribir en un topic; sin base de datos; host y security group propios |
| Acoplamiento | El monolito pasaria a producir en Kafka, contra la regla de la seccion 1 | Contrato independiente del lenguaje: HTTP de entrada, `RawTelemetry` (protobuf) de salida |
| Operacion | Un componente menos | Uno mas, sin costo extra en la EC2 de ingesta (opcion A, 5.2) |

Un rol aparte del monolito (`BACKEND_ROLE=ingest`, como `api` y `worker`) aislaria el proceso, pero compartiria imagen y version: cada despliegue del backend reiniciaria el receptor. Se descarta.

**Por que Python.**

| Opcion | A favor | En contra |
|---|---|---|
| **Python (FastAPI)** | Hecho, probado y desplegado; comparte con el normalizador el registro de fuentes, las credenciales y el codec de `RawTelemetry`; `/docs` para las agencias | Menos rendimiento por nucleo; `kafka-python` es el productor mas lento |
| TypeScript (NestJS) | Lenguaje principal del equipo; `kafkajs` ya esta en el monolito | Reescribir ~300 lineas y duplicar registro y credenciales; NestJS es pesado para tres rutas y empuja a meterlo al monolito |
| Go | El mas eficiente en CPU y memoria | Nadie del equipo lo mantiene; un lenguaje mas sin necesidad medida |
| Java/Kotlin | Cliente oficial de Kafka | JVM con mas memoria y arranque lento en una `t3.small`; no mejora a Go |

**Prueba de carga local** (`ingestion/scripts/carga_receptor.py`). Receptor de produccion (`mobi-ingestion`, un proceso de uvicorn) limitado a 2 CPU y 2 GB como una `t3.small`, Kafka del Compose (un broker, `acks=all`), cuerpos `mobi_json_v1` con `Idempotency-Key` unica y el generador en otro contenedor de la misma red. 20 s por caso tras 3 s de calentamiento, en un portatil con Docker Desktop.

| Posiciones por solicitud | Conexiones | Solicitudes/s | Posiciones/s | p50 / p99 (ms) | CPU |
|---|---|---|---|---|---|
| 1 | 1 | 99 | 99 | 10 / 12 | 41 % |
| 1 | 10 | 440 | 440 | 23 / 29 | 89 % |
| 1 | 100 | 616 | 616 | 154 / 254 | 104 % |
| 25 (como el replay) | 1 | 85 | 2.114 | 12 / 14 | 53 % |
| 25 | 10 | 298 | 7.460 | 32 / 58 | 106 % |
| 25 | 100 | 327 | 8.164 | 301 / 375 | 107 % |
| 500 | 1 | 41 | 20.250 | 24 / 33 | 96 % |
| 500 | 10 | 41 | 20.275 | 245 / 283 | 101 % |
| 1, en 2 replicas de 1 CPU | 2 x 25 | 1.176 | 1.176 | 41 / 74 | 1 CPU c/u |
| 25, en 2 replicas de 1 CPU | 2 x 25 | 583 | 14.580 | 85 / 129 | 1 CPU c/u |

- **Sin errores:** todas las respuestas fueron `202`; en la corrida de control, los offsets de `telemetry.raw` crecieron lo mismo que las respuestas aceptadas. Memoria de 57 a 121 MB.
- **Limite: un nucleo.** El CPU se queda en ~100 % aunque haya dos (un solo proceso de Python); pasado ese punto, mas conexiones solo suben la latencia. Con una conexion, la latencia la fija la confirmacion de Kafka (`linger_ms=5` y `acks=all`), no el lenguaje.
- **Frente a la carga esperada** (6.1): el piloto (~4 posiciones/s) usa menos del 1 % de una instancia. El Valle de Aburra estimado (~600 posiciones/s) cabe con lotes de 25 (unas 24 solicitudes/s); solo si cada bus enviara cada posicion por separado se llegaria al limite de una instancia.
- **Escala horizontal:** dos replicas de un nucleo dan casi el doble. Para producirlo, la `Idempotency-Key` y el limite por agencia (hoy en memoria, `memory_stores.py`) deben pasar a un almacen compartido (Redis o DynamoDB), en cualquier lenguaje.

**Prueba en la EC2 de ingesta** (21 de diciembre de 2026; pasos en [infra/ingestion/README.md](../infra/ingestion/README.md)). `t3.small` real (2 vCPU Intel Xeon Platinum 8175M a 2,5 GHz, 2 GB), Kafka en su EC2 por la red privada. Un receptor aparte (`carga-receptor`, sin limite de CPU) escribe en el topic `carga.raw`, para no mezclarse con la telemetria; el generador corre en la misma instancia, junto al receptor, el normalizador, lake-sink y el replay de produccion.

| Posiciones por solicitud | Conexiones | Solicitudes/s | Posiciones/s | p50 / p95 / p99 (ms) |
|---|---|---|---|---|
| 1 | 1 | 94 | 94 | 10 / 14 / 31 |
| 1 | 10 | 529 | 529 | 19 / 22 / 24 |
| 1 | 50 | 743 | 743 | 66 / 85 / 109 |
| 25 | 1 | 83 | 2.075 | 11 / 16 / 35 |
| 25 | 10 | 303 | 7.575 | 32 / 46 / 53 |
| 25 | 50 | 273 | 6.834 | 162 / 331 / 707 |
| 500 | 1 | 34 | 16.900 | 29 / 32 / 34 |
| 500 | 10 | 34 | 17.025 | 292 / 315 / 346 |
| 500 | 50 | 31 | 15.400 | 1.509 / 2.587 / 2.826 |

- **Sin errores y sin perdida:** las 42.476 respuestas medidas fueron `202`; `carga.raw` termino con 49.054 mensajes (la diferencia, ~6.600, son los 3 s de calentamiento de cada caso, que escriben pero no se cuentan). Memoria del receptor: 84 MB.
- **Como en local:** hasta 10 conexiones los numeros son parecidos o mejores que en el portatil (con lotes de 25, ~300 solicitudes/s y ~7.500 posiciones/s en ambos; con posiciones sueltas, 529 contra 440 solicitudes/s). Con 50 conexiones la latencia cola sube mas (p99 de 707 ms con lotes de 25) porque el generador y los demas contenedores comparten los dos vCPU con el receptor; con lotes de 500, el Xeon rinde ~17 % menos por nucleo que el portatil (16.900 contra 20.250 posiciones/s).
- **Todo cayo en una particion** (`carga.raw:2`): la clave es el `source_id` y la prueba uso una sola fuente. Es lo esperado (orden por fuente) y es lo que la seccion 6.1 propone cambiar (`source_id:vehiculo`) si una agencia grande satura una particion del normalizador.
- **CPU y creditos (CloudWatch, cada 5 min):** la instancia llego a un maximo de 57 % (promedio de los dos vCPU, con el generador incluido) y gasto ~3,2 creditos en los 5 minutos mas intensos, con el saldo entre 4,7 y 6,5. Una `t3.small` gana 24 creditos por hora (20 % de cada vCPU): la recepcion a pleno, un nucleo al 100 %, no es sostenible sin creditos; en modo `unlimited` (el de las `t3` por defecto) no se frena, pero se cobra el exceso. Sostenido dentro de la linea base, una instancia daria del orden del 40 % de lo medido (estimado: ~3.000 posiciones/s con lotes de 25), cinco veces la carga estimada del Valle de Aburra.
- **No cubierto:** ALB, TLS e internet entre la agencia y el receptor; con el ALB, la latencia de red se suma a la de la tabla.

**Si el receptor se vuelve cuello de botella**, en orden: (1) varias replicas detras del ALB (opcion C de 5.2), con idempotencia y limites compartidos; (2) varios procesos de uvicorn por instancia; (3) `confluent-kafka` en lugar de `kafka-python` (`publishers.py`); (4) reescribirlo en Go: ~300 lineas, mismo contrato. **Criterio de revision:** CPU del receptor sostenida sobre el 70 % o p99 sobre 500 ms con la carga real.

## 6. Granularidad y particiones de la telemetria

**Un topic para todas las agencias, con clave `vehicle_key`:** garantiza el orden por vehiculo y reparte la carga (los buses de una agencia grande se distribuyen entre todas las particiones).

- **Por vehiculo: no.** Miles de topics sin aportar nada que la clave no de.
- **Por agencia: solo con un requisito concreto** (retencion o permisos distintos, consumidores exclusivos, aislamiento). Cuesta crear y dimensionar un topic por agencia; `source_id` ya va en la clave y en `IngestionInfo`.
- **Reales y simulados separados:** con la primera fuente en vivo, REPLAY y SIMULATED no deben compartir topic con LIVE (otro entorno, prefijo de topics o topic aparte para replays).

**Particiones:** son el maximo de consumidores en paralelo por grupo, no un minimo. Con 3 particiones, un worker lee las 3; tres workers, una cada uno; un cuarto quedaria ocioso. Cada grupo (monitoring, lake-sink, normalizador) lee todas. Se mantienen 3 y se aumentan cuando el lag crece de forma sostenida con todos los consumidores ocupados. Aumentarlas mueve algunos vehiculos de particion y puede desordenar posiciones durante la transicion; el riesgo es bajo porque monitoring descarta posiciones mas viejas que la guardada.

**Disco y retencion:** con mensajes de ~300 bytes, 20 GB y 72 h se llenan desde ~250 mensajes por segundo (unos 5.000 buses cada 20 s). Como lo recibido queda en S3, la retencion solo debe cubrir una caida del normalizador o de lake-sink: puede bajar a 24 h o crecer el disco. El cuello de botella probable son los upserts de monitoring en PostgreSQL; el lag de su grupo indica cuando escalar.

**Clave de `telemetry.raw`:** con `source_id`, todo lo de una agencia cae en una particion y lo procesa una sola instancia del normalizador, aunque haya mas replicas. Es el limite real de escala de la ingesta. Cuando una agencia lo requiera, el receptor usa `source_id:vehiculo` si lo conoce sin interpretar el contenido (seccion 3.2); el orden por vehiculo y la marca de fuera de orden siguen siendo correctos.

### 6.1 Capacidad del normalizador: Spark descartado

Medicion (16 de diciembre de 2026, un nucleo, lotes de 500, sin red): **~13.700 mensajes/s** decodificando, validando, emparejando con el GTFS y codificando. Con Kafka real sera algo menos.

| Escenario | Mensajes/s |
|---|---|
| Piloto (112 buses, uno cada ~30 s) | ~4 |
| 2.000 buses cada 10 s | ~200 |
| 6.000 buses cada 10 s (Valle de Aburra, estimado) | ~600 |
| 6.000 buses cada segundo | ~6.000 |

**No se usa Spark (Structured Streaming) para el normalizador:**

- La carga es una traduccion por mensaje con poco estado (ultimo instante por vehiculo). Spark se justifica con agregaciones, cruces o ventanas sobre volumenes grandes.
- Procesa en microlotes (cientos de milisegundos a segundos); el consumidor actual tarda milisegundos y monitoring necesita posiciones frescas.
- Requiere un cluster con JVM (EMR, Glue Streaming o propio), mucho mas costoso que una `t3.small`, y el Learner Lab limita esos servicios.
- El normalizador ya escala horizontalmente: es un grupo de consumidores, una replica por particion, sin cambiar codigo.

**Si el normalizador se vuelve cuello de botella**, en orden:

1. Clave `source_id:vehiculo` en `telemetry.raw` para repartir una agencia grande.
2. Mas particiones y mas replicas del normalizador.
3. `confluent-kafka` (librdkafka) en lugar de `kafka-python`: cambio acotado a `publishers.py` y `consumers.py`.

**Criterio de revision:** lag del grupo `ingestion-normalizer` creciendo de forma sostenida con los tres pasos aplicados. Para tiempo real la alternativa seria Flink (mensaje a mensaje) antes que Spark.

**Donde si encaja Spark:** procesamiento por lotes del historico, no el tiempo real: S3 Raw a Trusted en Parquet, reprocesar `telemetry.raw` despues de corregir un decodificador y las consultas de analytics. Para copiar los topics a S3 se eligio un consumidor Python propio en lugar de Kafka Connect (seccion 5.7).

## 7. Posibles consumidores futuros

Si alguno se confirma, el criterio de la seccion 1 lleva ese consumo a Kafka:

| Topic | Posible consumidor | Para que |
|---|---|---|
| `telemetry.vehicle-position` | Modelo de predicciones (proceso aparte) | Estimar llegadas y producir `telemetry.trip-update` |
| `monitoring.operational-event` | Notificaciones; network; incidents | Avisar a quien sigue una ruta o parada; usar fallas prolongadas en la calibracion (seccion 4 de [motor-rutas-gtfs.md](motor-rutas-gtfs.md)); actualizar reportes ligados a una alerta cerrada |
| `journey.lifecycle` | incidents; notificaciones | Preguntar al terminar el viaje si funciono un equipo; recordatorios o encuestas |
| `incident.report` | network; notificaciones | Crear `street_attribute_override` en `PENDING_REVIEW` desde reportes confirmados (seccion 1 de [motor-rutas-gtfs.md](motor-rutas-gtfs.md)); avisar a quien reporto |

Hoy ningun modulo tiene asignado el envio de notificaciones; las preferencias estan en `users.notification_preference`.
