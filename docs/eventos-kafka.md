# Eventos y Kafka

Complementa a [esquemas-datos.md](esquemas-datos.md), que define las tablas de cada modulo, incluidas `outbox_event` y `processed_event`, y el mapa de modulos (seccion 0.4).

## 1. Regla y criterio de migracion

**Regla (acordada).** Toda comunicacion entre modulos del monolito va por puertos en proceso, tambien cuando es un evento. Kafka se usa solo con elementos fuera del proceso del monolito: la ingesta de telemetria (receptores y normalizador, seccion 5), que produce, y lake-sink, que consume y escribe el lago. Kafka no es intermediario entre modulos.

**Por que.** Los modulos son parte del mismo monolito y comparten la base de datos; los publicadores y los consumidores de eventos corren en el worker. Pasar un evento entre ellos por Kafka lo enviaria a la EC2 del broker para volver al mismo worker, agregaria grupos de consumidores y haria que crear alertas y recalcular viajes dependiera de un broker de una sola instancia, aceptado como punto unico de falla. En la telemetria Kafka si se justifica:

- los productores son otros procesos, en otra EC2 y en otro lenguaje;
- separa recibir de traducir: lo que llega de una agencia queda guardado en `telemetry.raw` aunque el normalizador falle o se este desplegando;
- hay dos consumidores independientes (monitoring y lake-sink) que avanzan a ritmos distintos;
- retiene mensajes si el worker se cae y permite reprocesar;
- conserva el orden por vehiculo con la clave de particion;
- agregar una agencia solo agrega un receptor o un decodificador de su formato; monitoring no cambia.

El volumen no es el argumento: el CSV de Transportes Aranjuez Santa Cruz tiene 112 vehiculos y unas 190.000 posiciones por dia habil, del orden de 3 mensajes por segundo.

**Criterio de migracion a Kafka.** Cada outbox entrega por puerto a un solo modulo consumidor, controlado con la columna `dispatched_at`. El consumo de un evento pasa a Kafka cuando:

- necesita mas de un modulo consumidor;
- su consumidor sale del proceso del monolito (otro servicio, o un proceso aparte como un modelo de predicciones);
- un consumidor nuevo necesita releer eventos pasados.

Como todos los eventos de dominio ya se publican en Kafka para el lago, migrar solo requiere agregar un grupo de consumidores sobre el topic existente y dejar de usar `dispatched_at` en ese outbox. Los productores, los contratos protobuf, los topics y `processed_event` no cambian.

## 2. Como viaja un evento entre modulos

- **Puerto.** Interfaz que define el modulo que publica, con lo que necesita avisar y sin saber quien lo recibe. Por ejemplo, incidents define `ReportEventSubscriber` con el metodo `onReportStatusChanged(evento)`.
- **Implementar el puerto.** El modulo consumidor escribe una clase adaptadora que cumple esa interfaz y la registra en NestJS con el token del puerto. NestJS se la inyecta al publicador.
- **Invocar un caso de uso.** El adaptador llama al caso de uso del consumidor, la clase de su capa de aplicacion que ejecuta una accion de negocio completa en su propia transaccion (por ejemplo, `ConsolidateAlertFromReport` en monitoring).
- **Publicador del outbox (relay).** Proceso del modulo productor que corre solo en el worker. Lee las filas pendientes de su `outbox_event` con `FOR UPDATE SKIP LOCKED`, entrega el evento al consumidor por puerto y lo publica en Kafka para el lago. Es el mismo proceso que publica en Kafka los eventos que no tienen modulo consumidor.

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

Despues, el publicador de monitoring entrega `ALERT_ACTIVATED` a journeys por su puerto, journeys recalcula los viajes activos afectados y el evento se publica en `monitoring.operational-event` para el lago.

**Garantias.**

- **Atomicidad.** El evento se escribe en la misma transaccion que el cambio de negocio; si la transaccion falla, no hay evento.
- **Destinos independientes.** La entrega por puerto y la publicacion en Kafka tienen cada una su columna. Si Kafka se cae, las alertas y los recalculos siguen; solo se retrasa la copia al lago.
- **Al menos una vez.** Si el worker se cae despues de que el consumidor termino y antes de marcar `dispatched_at`, el evento se entrega otra vez. El consumidor lo descarta con `processed_event` (o con una clave unica natural).
- **Orden.** El publicador entrega en orden de `created_at`. Con un solo worker es directo; con varios habria que ordenar por `aggregate_id`.
- **Reintentos.** `attempts` cuenta los fallos; las filas atascadas se pueden mostrar en el panel.
- **Trabajo costoso en el consumidor.** Una alerta puede afectar a muchos viajes activos. journeys recalcula con un limite de consultas simultaneas al motor y omite los viajes que ya tienen `ROUTE_RECALCULATED` para esa `alert_id`.
- **Limpieza.** Las filas con todas sus entregas hechas se borran despues de un periodo de retencion.

## 3. Formato del envelope

### 3.1 `EventEnvelope`

Todos los mensajes, en Kafka y en la entrega por puerto, usan el mismo sobre en Protocol Buffers: `EventEnvelope`. La unica excepcion es `telemetry.raw`, que guarda lo recibido sin interpretar (seccion 3.2). Es el `payload` que se guarda en `outbox_event`. El contrato vive en `mobi_backend/libs/contracts/proto/mobi/events/v1/envelope.proto` y lo comparten la ingesta (Python) y el backend (NestJS). Esta es su version actual; los mensajes `OperationalEvent`, `JourneyEvent` y `ReportEvent` todavia no estan definidos y sus numeros de campo estan reservados.

```protobuf
syntax = "proto3";
package mobi.events.v1;

import "google/protobuf/timestamp.proto";
import "gtfs-realtime.proto";

enum SourceMode {
  SOURCE_MODE_UNSPECIFIED = 0;
  LIVE = 1;       // fuente en vivo
  REPLAY = 2;     // reproduccion de historicos con reloj simulado
  SIMULATED = 3;  // datos sinteticos
}

message EventEnvelope {
  // Comunes a todos los topics.
  string event_id = 1;        // UUID; deterministico en la ingesta para que un reintento produzca el mismo id
  string event_type = 2;      // p. ej. "telemetry.vehicle-position" o "ALERT_ACTIVATED"
  int32 schema_version = 3;
  google.protobuf.Timestamp event_ts = 4;  // instante del hecho; en REPLAY, en reloj simulado
  string trace_id = 5;

  // Solo telemetria (vacio en eventos de dominio).
  IngestionInfo ingestion = 6;

  oneof payload {
    transit_realtime.VehiclePosition vehicle_position = 20;  // telemetry.vehicle-position
    transit_realtime.TripUpdate trip_update = 21;            // telemetry.trip-update
    // Pendientes:
    // OperationalEvent operational_event = 30;  // monitoring.operational-event
    // JourneyEvent journey_event = 31;          // journey.lifecycle
    // ReportEvent report_event = 32;            // incident.report
  }
  reserved 30, 31, 32;  // se liberan al definir cada mensaje
}

message IngestionInfo {
  // Campos base.
  string source_id = 1;
  SourceMode source_mode = 2;
  string replay_run_id = 3;
  google.protobuf.Timestamp ingest_ts = 4;
  google.protobuf.Timestamp original_event_ts = 5;  // instante en la fuente (UTC)
  string gtfs_version = 6;   // version del GTFS estatico contra la que se mapeo

  // Extension de la prueba de concepto (por confirmar con el equipo).
  string source_record_ref = 7;        // registro de origen, p. ej. "<nombrearchivo>#<consecutivo>"
  string source_trip_ref = 8;          // ejecucion del viaje en la fuente (despacho)
  string source_route_code = 9;        // codigo de ruta en la fuente, p. ej. "041 I"
  repeated string quality_flags = 10;  // p. ej. OUT_OF_ORDER, NO_DISPATCH, ROUTE_NOT_IN_GTFS
  PassengerCounts passenger_counts = 11;
}

message PassengerCounts {  // sensor de puertas; sujeto a errores de lectura
  int32 boarded = 1;
  int32 alighted = 2;
}
```

Reglas del contrato:

- **Solo cambios compatibles.** No se reutilizan numeros de campo; los campos nuevos llevan numeros nuevos y `schema_version` sube cuando cambia el significado.
- **`event_id`.** En la telemetria es deterministico, para que un reintento o una segunda copia de lo recibido produzca el mismo id: el normalizador lo deriva de `source_id`, el vehiculo y `event_ts` (en el replay, hoy, de la corrida, el ancla del reloj y `source_record_ref`). En los eventos de dominio es el `outbox_id`. Los consumidores descartan duplicados por este campo.
- **`event_type`.** En la telemetria repite el nombre del topic. En los eventos de dominio es el tipo concreto (`ALERT_ACTIVATED`, `REPORT_STATUS_CHANGED`, etc.).
- **`ingestion`.** Solo lo llena la telemetria; en los eventos de dominio va vacio.
- **La clave de particion no va en el sobre.** Es la clave del mensaje de Kafka: `vehicle_key` en la telemetria y `aggregate_id` del outbox en los eventos de dominio.
- **Datos personales.** Ningun payload incluye restricciones de accesibilidad. Los eventos de dominio pueden llevar `user_id`; lake-sink lo pseudonimiza antes de escribir en Trusted.

### 3.2 `RawTelemetry` (propuesto, por implementar)

Sobre de `telemetry.raw` y `telemetry.raw.rejected`. Lo escribe el receptor sin interpretar el contenido: guarda los bytes tal como llegaron y los datos de la recepcion.

```protobuf
message RawTelemetry {
  string raw_id = 1;                         // UUID asignado por el receptor
  string source_id = 2;                      // de la credencial de la agencia o del registro de fuentes, nunca del cuerpo
  ReceiverType receiver_type = 3;
  string receiver_id = 4;                    // instancia del receptor que lo recibio
  google.protobuf.Timestamp received_at = 5;
  string content_type = 6;                   // p. ej. application/x-protobuf (GTFS-RT), application/json, text/csv
  string request_id = 7;                     // Idempotency-Key de la agencia, ETag de la consulta o nombre del archivo
  bytes payload = 8;                         // contenido original
  string payload_uri = 9;                    // si supera ~1 MB, el contenido va a S3 Raw y aqui su ubicacion
  map<string, string> attributes = 10;       // metadatos de transporte utiles (URL consultada, cabeceras relevantes)
  string reject_reason = 11;                 // solo en telemetry.raw.rejected
}

enum ReceiverType {
  RECEIVER_TYPE_UNSPECIFIED = 0;
  HTTP_PUSH = 1;   // la agencia nos envia los datos
  PULL = 2;        // consultamos su API o feed
  STREAM = 3;      // WebSocket o SSE
  FILE = 4;        // archivos en S3 o SFTP
  REPLAY = 5;      // reproduccion de historicos (CSV del piloto)
}
```

- La clave del mensaje es `source_id`. Si una fuente es muy grande y su formato permite saber el vehiculo sin interpretar el contenido (por ejemplo, en la URL o en una cabecera), se usa `source_id:vehiculo` para repartir la carga.
- El formato se identifica con `content_type` y el registro de fuentes, no con el nombre del topic.

## 4. Topics

| Topic | Payload | `event_type` | Productor | Consumidores por Kafka | Consumidor por puerto | Clave de particion | Estado |
|---|---|---|---|---|---|---|---|
| `telemetry.raw` | `RawTelemetry` (seccion 3.2) | No aplica | Receptores de la ingesta (seccion 5) | Normalizador: traduce y publica `telemetry.vehicle-position`. lake-sink: copia del original en S3 Raw | Ninguno | `source_id` | Por implementar (etapa 1) |
| `telemetry.raw.rejected` | `RawTelemetry` con `reject_reason` | No aplica | Normalizador: lo que no pudo decodificar o no supero la validacion | lake-sink: cuarentena en S3 Raw | Ninguno | `source_id` | Por implementar (etapa 1) |
| `telemetry.vehicle-position` | `VehiclePosition` de GTFS-RT + `IngestionInfo` | `telemetry.vehicle-position` | Normalizador de la ingesta. Hoy lo publica directamente la ingesta del replay | monitoring (worker): actualiza `vehicle_state`. lake-sink: `vehicle_position` en Trusted | Ninguno | `vehicle_key` | Implementado; pasa al normalizador en la etapa 1 |
| `telemetry.trip-update` | `TripUpdate` de GTFS-RT + `IngestionInfo` | `telemetry.trip-update` | Ninguno en el piloto: fuente externa o modelo de predicciones (seccion 4 de [motor-rutas-gtfs.md](motor-rutas-gtfs.md)) | monitoring: `trip_update` y `stop_time_update`. lake-sink | Ninguno | Por definir | Contrato definido; el topic se crea cuando exista un productor |
| `monitoring.operational-event` | `OperationalEvent` (pendiente en protobuf) | `ALERT_ACTIVATED`, `ALERT_CLEARED`, `VEHICLE_STALE` | monitoring, por su outbox | lake-sink: `operational_event` en Trusted | journeys: recalcula los viajes activos afectados | `alert_id` | Por implementar |
| `journey.lifecycle` | `JourneyEvent` (pendiente en protobuf) | `PLANNED`, `STARTED`, `PAUSED`, `RESUMED`, `DEVIATION_DETECTED`, `ROUTE_RECALCULATED`, `COMPLETED`, `CANCELLED`, `EXPIRED` | journeys, por su outbox | lake-sink: `journey_lifecycle_event` en Trusted | Ninguno | `journey_id` | Por implementar |
| `incident.report` | `ReportEvent` (pendiente en protobuf) | `REPORT_CREATED`, `REPORT_STATUS_CHANGED` | incidents, por su outbox | lake-sink: `report_event` en Trusted | monitoring: crea alertas a partir de reportes confirmados | `report_id` | Por implementar |

monitoring consume la telemetria por Kafka porque su productor esta fuera del monolito; eso cumple la regla.

## 5. Ingesta de telemetria: receptores y normalizador

Objetivo: recibir telemetria en tiempo real de las agencias sin perder datos cuando una pieza falla o se despliega, y sin que el backend dependa del formato de cada agencia.

Hoy la ingesta (`ingestion/`, Python) es un solo proceso que lee el CSV, valida, empareja con el GTFS, convierte a GTFS-RT y publica en `telemetry.vehicle-position`. Si falla cualquiera de esos pasos, no se recibe nada. Con el CSV no se pierde informacion, porque el archivo sigue en S3, pero con una fuente en vivo si. Por eso la ingesta se divide en dos piezas separadas por Kafka:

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

- **Receptor.** Uno por tipo de protocolo. Solo autentica a la agencia, identifica la fuente y escribe lo recibido en `telemetry.raw`, sin interpretarlo. Casi no tiene logica ni cambia, y puede tener varias replicas. Es lo unico que tiene que estar funcionando para no perder datos.
- **Normalizador.** Grupo de consumidores de `telemetry.raw`. Reutiliza la ingesta actual: un decodificador por formato (GTFS-RT, JSON de un proveedor, CSV) que traduce a `TelemetryRecord`, las reglas de calidad, el emparejamiento con el GTFS y el codificador a `EventEnvelope`. Publica en `telemetry.vehicle-position` y confirma su posicion en `telemetry.raw` solo despues. Si falla o se despliega, lo recibido espera en Kafka; si tiene un error de traduccion, se corrige y se reprocesa desde el original.
- **Registro de fuentes.** Por agencia: `source_id`, tipo de receptor, formato, referencia a sus credenciales (en un gestor de secretos), frecuencia de consulta y si esta activa. Por decidir si vive en la configuracion de la ingesta o como tabla de transport, que ya homologa identificadores de fuente (`vehicle_identifier`, `source_route_mapping`).
- **Replay del CSV.** Pasa a ser un receptor de tipo `REPLAY` que publica en `telemetry.raw`, para que el piloto pruebe el mismo camino que usaran las agencias.
- **Donde corren.** El receptor HTTP es un servicio pequeño aparte, en Python como la ingesta, detras del ALB, para que un despliegue del backend no interrumpa la recepcion. Los demas receptores y el normalizador corren en la EC2 de ingesta.

### 5.2 Comportamiento por tipo de fuente

| Tipo de fuente | Receptor | Si el receptor falla | Si Kafka no esta disponible | Perdida posible |
|---|---|---|---|---|
| **Pull**: consultamos la API o el feed GTFS-RT de la agencia | Consultor periodico con `ETag` o `If-Modified-Since`; publica cada respuesta como un mensaje y el normalizador la divide por vehiculo. Dos replicas que consultan ambas (los duplicados se descartan por `event_id`) o una sola con bloqueo | La agencia solo expone el estado actual: se pierden las posiciones intermedias y al volver se lee lo actual | Bufer local limitado; si se llena, descarta lo mas viejo | Posiciones intermedias durante la caida; propio del modelo pull |
| **HTTP hacia nosotros** (PUT o POST, incluidos webhooks) | Endpoint sin estado, por ejemplo `POST /telemetry/v1/positions`, con varias replicas. Autentica por agencia (API key, OAuth client credentials o mTLS), revisa solo tamaño y tipo de contenido, escribe con `acks=all` y **solo entonces responde `202`** | La agencia no recibe `202` y reintenta | Responde `503` y la agencia reintenta | Ninguna, si la agencia cumple el contrato de reintentos. La cabecera `Idempotency-Key` evita duplicados |
| **Stream**: WebSocket o SSE que abrimos hacia la agencia | Cliente con reconexion y espera creciente; guarda el ultimo id recibido. Dos replicas conectadas a la vez, con duplicados descartados por `event_id` | Solo se recupera si la agencia permite retomar (`Last-Event-ID` u offset) | Bufer local limitado | Lo transmitido durante la caida, si la agencia no permite retomar |
| **Archivos** en S3 o SFTP (tambien el replay del CSV) | Evento de S3 o revision periodica; publica el contenido por bloques o la referencia en `payload_uri` | El archivo sigue ahi y se reprocesa | Se reintenta despues | Ninguna |

Reglas comunes:

- El `source_id` sale de la credencial o del registro de fuentes, nunca del contenido: una agencia no puede escribir como otra.
- Cada agencia tiene limites de solicitudes y de tamaño, y una cuota de Kafka por productor (`client.id`), para que una agencia que envia de mas no afecte a las demas.
- Se miden por fuente: mensajes recibidos, rechazados, ultima recepcion y lag del normalizador.

**MQTT no se incluye.** Kafka y un broker MQTT cumplen papeles distintos: MQTT esta hecho para miles de dispositivos en redes moviles inestables y para exponerse en internet; Kafka para pocos servidores en una red controlada y no debe exponerse publicamente. Las agencias se integran de sistema a sistema, desde su plataforma de flota, por HTTP o GTFS-RT, asi que no hace falta. Si una agencia pidiera conectar directamente los equipos GPS de sus buses, se agregaria un broker MQTT administrado (por ejemplo AWS IoT Core) con un puente hacia `telemetry.raw`; el normalizador y lo que sigue no cambian.

**Las agencias no escriben directo en Kafka.** Exigiria conectividad privada, credenciales y permisos por agencia, y las ataria a nuestro broker y su version. El receptor HTTP cumple ese papel con un contrato simple.

### 5.3 Kafka con un solo broker

En la etapa inicial Kafka tiene un solo broker. Las consecuencias, aceptadas para el piloto:

- Si el broker no esta disponible, los receptores no tienen donde escribir: el HTTP responde `503` y la agencia reintenta, el pull y el stream usan su bufer limitado y los archivos esperan. Mientras el broker vuelva antes de que se agoten los reintentos de la agencia o los bufers, no se pierde informacion.
- Con factor de replicacion 1, si se pierde el disco del broker se pierde lo que aun no hayan leido el normalizador y lake-sink.

**Opcion futura:** pasar a tres brokers (factor de replicacion 3, `min.insync.replicas=2`) en zonas distintas, o a un servicio administrado como Amazon MSK, cuando la operacion con agencias reales lo justifique. Los receptores, el normalizador y los consumidores no cambian.

### 5.4 Etapas de implementacion

1. **Base comun:** `RawTelemetry` y `telemetry.raw`, el normalizador como consumidor (reutilizando el codigo actual de `ingestion/`) y el replay del CSV publicando en `telemetry.raw`.
2. **Receptor HTTP** para las agencias que nos envian datos.
3. **Consultor de APIs y feeds GTFS-RT** para las agencias que los exponen.
4. **Cliente de stream** (WebSocket o SSE), solo si una agencia lo exige.

## 6. Granularidad y particiones de la telemetria

**Un topic para todas las agencias, con clave `vehicle_key`.** La clave garantiza el orden por vehiculo y reparte la carga de forma pareja: los buses de una agencia grande se distribuyen entre todas las particiones.

- **Un topic por vehiculo: no.** Serian miles de topics, cada uno con archivos y metadatos en el broker, y no aporta nada que la clave no de.
- **Un topic por agencia: solo si aparece un requisito que lo exija**, como retencion o permisos distintos por agencia, consumidores que solo le interesan a una agencia o aislarla de otras. El costo es crear un topic por agencia nueva y dimensionar cada uno. Hoy `source_id` ya va en la clave y en `IngestionInfo` para filtrar.
- **Separar datos reales de simulados.** Cuando llegue la primera fuente en vivo, los datos con `source_mode` REPLAY o SIMULATED no deberian compartir topic con los reales: se separan por entorno (otro cluster o un prefijo de topics) o con un topic aparte para los replays.

**Particiones.** El numero de particiones es el maximo de consumidores que pueden trabajar en paralelo dentro de un grupo, no un minimo: con 3 particiones y un solo worker, ese worker lee las 3; con 3 workers, cada uno lee una; un cuarto quedaria sin trabajo. Cada grupo (monitoring, lake-sink, normalizador) lee todas las particiones por su cuenta.

- Se mantienen 3 particiones por ahora.
- Se aumentan cuando el lag de un grupo crece de forma sostenida con todos sus consumidores ocupados.
- Aumentarlas cambia la particion de algunos vehiculos y durante la transicion puede llegar alguna posicion fuera de orden. Es de bajo riesgo: monitoring descarta las posiciones mas viejas que la guardada y a lake-sink el orden no le importa.

**Disco y retencion.** Con mensajes de unos 300 bytes, los 20 GB del broker y 72 h de retencion se llenan desde unos 250 mensajes por segundo (del orden de 5.000 buses reportando cada 20 s). Como lo recibido queda en S3, la retencion solo necesita cubrir una caida del normalizador o de lake-sink; puede bajar a 24 h o crecer el disco segun el volumen. El cuello de botella probable no es Kafka sino los upserts de monitoring en PostgreSQL; el lag de su grupo dice cuando escalar.

## 7. Posibles consumidores futuros

Si alguno se confirma, el criterio de migracion lleva ese consumo a Kafka:

| Topic | Posible consumidor | Para que |
|---|---|---|
| `telemetry.vehicle-position` | Modelo de predicciones en un proceso aparte | Estimar llegadas y producir `telemetry.trip-update` |
| `monitoring.operational-event` | Notificaciones; network; incidents | Avisar a quien sigue una ruta o parada sin viaje activo; usar fallas prolongadas de equipos en la calibracion (seccion 4 de [motor-rutas-gtfs.md](motor-rutas-gtfs.md)); actualizar los reportes ligados a una alerta cerrada |
| `journey.lifecycle` | incidents; notificaciones | Preguntar al terminar el viaje si funciono un equipo; recordatorios o encuestas |
| `incident.report` | network; notificaciones | Crear `street_attribute_override` en `PENDING_REVIEW` desde reportes confirmados (seccion 1 de [motor-rutas-gtfs.md](motor-rutas-gtfs.md)); avisar a quien reporto cuando cambia el estado |

Hoy ningun modulo tiene asignado el envio de notificaciones; las preferencias estan en `users.notification_preference`.
