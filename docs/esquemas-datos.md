# Esquemas de datos por modulo

Monolito modular NestJS con un esquema PostgreSQL por modulo en una sola instancia RDS Multi-AZ. Los diagramas son Mermaid: cada bloque se puede pegar en mermaid.live o en cualquier visor compatible para editarlo.

Los diagramas de los modulos solo incluyen lo que entra en el piloto (este o no implementado). La comunicacion por eventos, el formato del envelope y los topics de Kafka estan en [eventos-kafka.md](eventos-kafka.md). La actualizacion del GTFS, el flujo hacia el motor de rutas, la estrategia de planificacion y las fases posteriores estan en [motor-rutas-gtfs.md](motor-rutas-gtfs.md).

## 0. Delimitacion de modulos y esquemas

### 0.1 Un esquema por modulo

| Modulo | Estado en `src/modules/` (rama isa) | Esquema PostgreSQL | Datos propios | Kafka |
|---|---|---|---|---|
| network | Existe. Lee el GTFS de un directorio; aun sin tablas | `network` | GTFS de referencia, accesibilidad de infraestructura, proveniencia, versiones y exportaciones al motor | No publica ni consume; exporta snapshot a S3 Raw |
| transport | Existe. Solo dominio y puertos; aun sin tablas | `transport` | Identidad de vehiculos, flota y su accesibilidad, homologacion de IDs de telemetria con GTFS | No |
| monitoring | Existe. `vehicle_state` y `processed_event` en el esquema `monitoring` | `monitoring` | Ultimo estado por vehiculo, alertas consolidadas, predicciones (TripUpdate) | Consume `telemetry.*`; publica `monitoring.operational-event` para el lago. Recibe los eventos de incidents por puerto |
| journeys | Existe, con busqueda de origen y destino y planificacion; tablas `journey`, `journey_constraint_snapshot` e `itinerary` | `journeys` | Viaje, itinerarios, progreso del viaje activo y eventos del ciclo de vida | Publica `journey.lifecycle` para el lago. Recibe los eventos de monitoring por puerto |
| users | Existe, con tablas en `users`. El perfil de accesibilidad y su consentimiento todavia estan en el modulo `accessibility`, por fusionar en users | `users` | Perfil de aplicacion, vinculo con Cognito, rol, preferencias de notificacion y de interfaz, consentimientos y perfil de accesibilidad (dato sensible) | No; el perfil de accesibilidad nunca sale por Kafka ni llega a S3 |
| incidents | Existe como frontera reservada, sin logica | `incidents` | Reportes ciudadanos y su historial de estados | Publica `incident.report` para el lago |
| auth | Existe | sin esquema | Ninguno: valida JWT de Cognito, sin estado | No |
| analytics | No es un modulo del backend: lago de datos | sin esquema (lago S3 + Glue + Athena) | Tablas del lago en Raw, Trusted y Refined | No consume Kafka; lee S3 con Athena |

### 0.2 Decisiones de delimitacion

- **Nombre del esquema = nombre del modulo (acordado).** Un modulo solo puede leer y escribir el esquema con su mismo nombre; Las pruebas automaticas de arquitectura aun no lo verifican (por implementar). Mientras no se fusione, el modulo `accessibility` usa el esquema `users`.

### 0.3 Convenciones comunes

- **Eventos entre modulos por puertos; Kafka solo con lo que esta fuera del monolito (acordado).** Los eventos de dominio que un modulo necesita de otro se entregan por puerto desde el outbox del productor; Kafka queda para la telemetria (productor externo) y para alimentar el lago (lake-sink). Si un evento necesita mas de un modulo consumidor, ese consumo migra a Kafka. Detalle en [eventos-kafka.md](eventos-kafka.md).
- `outbox_event`: en los modulos que publican eventos de dominio (monitoring, journeys, incidents). El `payload` es el `EventEnvelope` en protobuf. `published_at` controla la publicacion en Kafka (para el lago) y, si el evento tiene un modulo consumidor, `dispatched_at` controla su entrega por puerto.
- `processed_event`: en los modulos que reciben eventos (monitoring, journeys), por Kafka o por puerto, para descartar duplicados por `event_id`.
- Identificadores GTFS (`route_id`, `stop_id`, `trip_id`) se guardan como texto prefijado por feed; las referencias a datos de red llevan `gtfs_version` cuando importa con que version se validaron.
- Ningun payload de Kafka incluye restricciones de accesibilidad; lake-sink pseudonimiza `user_id` antes de escribir en Trusted.
- Cada esquema tiene su propio rol de base de datos con permisos solo sobre ese esquema, y sus propias migraciones dentro del modulo. Por implementar: hoy la aplicacion usa un solo rol y las migraciones estan en `src/database/migrations/`.

### 0.3.1 Regla de propiedad: que necesita cada modulo de los demas

Cada tabla pertenece a un solo esquema. Las claves foraneas (FK) de los diagramas son siempre internas al esquema; las referencias a otro modulo se marcan como "ref logica a <esquema>.<tabla>" y se validan por puerto; lo que se necesita de otro modulo se pide a su puerto en proceso y se guarda, como mucho, el ID y un snapshot minimo.

| Modulo | Lo que necesita de otro modulo | Puerto del dueño | Que guarda localmente |
|---|---|---|---|
| network | Accesibilidad de flota para calcular `wheelchair_accessible` al compilar | transport | `trip.fleet_type_id` (ID) y `routing_export.fleet_snapshot_at` |
| transport | Validar `route_id` y `agency_id` | network | IDs y `source_route_mapping.gtfs_version` |
| monitoring | Resolver vehiculo, ruta y viaje de la telemetria | transport y network (con cache) | IDs, `match_status`, `gtfs_version` |
| monitoring | Reportes confirmados para consolidar alertas | incidents (su publicador entrega el evento por puerto; nunca por tabla) | `active_alert.origin_ref` (ID) |
| journeys | Restricciones de accesibilidad del usuario | users | `journey_constraint_snapshot` (copia minima, sujeta a retencion) |
| journeys | Paradas, rutas, equipos y proveniencia para el re-ranking | network | IDs y nombres snapshot en `itinerary_leg` |
| journeys | Accesibilidad efectiva del vehiculo que cubre el trip, durante el viaje | transport | Nada (solo se usa para avisar) |
| journeys | Alertas activas y predicciones | monitoring: consultas por puerto y eventos entregados por puerto por su publicador | `journey_event.alert_id` (ID) |
| incidents | Validar el objetivo del reporte | network o transport segun `target_type` | `target_id`, `target_name_snapshot`, `gtfs_version` |
| incidents | Rol del actor que cambia el estado | users | `actor_id` y `actor_role` snapshot |
| users | Al anonimizar o borrar una cuenta, avisar a los demas | journeys e incidents exponen un caso de uso de borrado o anonimizacion | Nada de otros modulos |
| analytics | Todo lo anterior, ya en el lago | ninguno: solo S3 con Athena | Nada en PostgreSQL |

### 0.4 Mapa de modulos, esquemas y referencias logicas

```mermaid
flowchart LR
    subgraph RDS["RDS PostgreSQL Multi-AZ: un esquema por modulo"]
        NET[("network")]
        TRA[("transport")]
        MON[("monitoring")]
        JOU[("journeys")]
        USR[("users")]
        INC[("incidents")]
    end
    AUTH["auth<br/>sin esquema, valida JWT"]
    COG["Amazon Cognito"]
    subgraph LAKE["S3 + Glue + Athena"]
        RAW["Raw"]
        TRU["Trusted"]
        REF["Refined"]
    end
    ANA["analytics<br/>sin esquema"]
    ING["Ingesta<br/>receptores y normalizador"]
    K{{"Kafka"}}
    LS["lake-sink"]

    AUTH -.->|valida tokens| COG
    USR -.->|cognito_sub| COG
    TRA -.->|route_id, agency_id| NET
    NET -.->|fleet_type_id| TRA
    MON -.->|route, trip, stop, equipment| NET
    MON -.->|vehicle_id| TRA
    JOU -.->|route, trip, stop, equipment| NET
    JOU -.->|user_id, perfil de accesibilidad al planificar| USR
    INC -.->|user_id| USR
    INC -.->|target_id| NET
    INC -.->|target_id VEHICLE| TRA

    INC ==>|incident.report, por puerto| MON
    MON ==>|monitoring.operational-event, por puerto| JOU

    NET -->|snapshot por version| RAW
    ING -->|telemetry.raw y telemetry.vehicle-position| K
    MON -->|outbox| K
    JOU -->|outbox| K
    INC -->|outbox| K
    K -->|telemetry.*| MON
    K -->|todos los topics| LS
    LS --> TRU
    RAW --> TRU --> REF
    REF -->|Athena| ANA
    TRU -->|Athena| ANA
```

Las flechas punteadas entre esquemas son referencias por ID resueltas mediante puertos en proceso, nunca claves foraneas ni consultas SQL cruzadas. Las flechas gruesas son eventos que el publicador del outbox del productor entrega por puerto al modulo consumidor ([eventos-kafka.md](eventos-kafka.md)). Kafka solo conecta con lo que esta fuera del monolito: la ingesta (receptores y normalizador) y lake-sink.

## 1. Modulo network: esquema `network`

### 1A. Nucleo GTFS

**Implementado** (migraciones `InitNetwork` y `NetworkStaging`, 29 de diciembre de 2026). Las tablas guardan lo que necesitan el mapa y monitoring, no una copia del GTFS: el `gtfs.zip` original se conserva.

- **Sin horarios:** `stop_times`, `frequencies` y los calendarios los usa OTP desde los zips. De `stop_times` solo queda el orden de las paradas.
- **`route_pattern`** agrupa los viajes con la misma ruta, sentido, trazado y paradas. En los 4 feeds actuales, 99.343 viajes comparten 202 patrones.
- **IDs como vienen en el GTFS**, sin prefijo. `feed_id` dice de que feed es cada fila y la clave primaria impide que dos feeds repitan un ID.
- **Una version activa por feed.** Las tablas solo guardan esa version.
- **`network_staging`** tiene las mismas tablas, sin `feed_version`, mas `staged_feed` (que version de cada feed esta preparada). Alli se carga una version antes de activarla.

`shape.geom` y `stop.geom` requieren PostGIS. La carga desde un `gtfs.zip` esta en [motor-rutas-gtfs.md, seccion 1.1](motor-rutas-gtfs.md#11-carga-del-gtfs-en-el-backend).

```mermaid
erDiagram
    agency ||--o{ route : "opera"
    route ||--o{ route_pattern : "recorridos"
    shape ||--o{ route_pattern : "traza"
    route_pattern ||--o{ route_pattern_stop : "paradas en orden"
    stop ||--o{ route_pattern_stop : "sirve"
    route_pattern ||--o{ trip : "agrupa"
    stop ||--o{ stop : "parent_station"

    feed_version {
        uuid feed_version_id PK
        string feed_id "metro | alimentadoras | integrados | buses; UK con version"
        string version "identificador de la version publicada"
        string source_uri "gtfs.zip: ruta del disco o s3://"
        string checksum_sha256 UK
        string validation_status "PENDING | PASSED | WARNINGS | FAILED"
        string validation_report_uri
        boolean is_active "una activa por feed_id"
        timestamp created_at
        timestamp published_at
        string published_by
    }
    agency {
        string agency_id PK
        string feed_id
        string agency_name
        string agency_url
        string agency_timezone
        string agency_lang
        string agency_phone
    }
    route {
        string route_id PK
        string feed_id
        string agency_id FK
        string route_short_name
        string route_long_name
        string route_desc
        int route_type "tipo GTFS"
        string route_color
        string route_text_color
        int route_sort_order
    }
    shape {
        string shape_id PK
        string feed_id
        geometry geom "linestring"
        float length_m "columna generada"
    }
    stop {
        string stop_id PK
        string feed_id
        string stop_code
        string stop_name
        string stop_desc
        float stop_lat
        float stop_lon
        geometry geom "columna generada"
        int location_type "0 parada | 1 estacion | 2 acceso | 3 nodo | 4 area de abordaje"
        string parent_station FK
        int wheelchair_boarding "valor del feed fuente: 0 | 1 | 2"
    }
    route_pattern {
        uuid pattern_id PK "cambia en cada carga"
        string feed_id
        string route_id FK
        int direction_id
        string shape_id FK
    }
    route_pattern_stop {
        uuid pattern_id PK, FK
        int stop_sequence PK "1, 2, 3..."
        string stop_id FK
    }
    trip {
        string trip_id PK
        string feed_id
        uuid pattern_id FK "de aqui salen su ruta, trazado y paradas"
        string trip_headsign
        int wheelchair_accessible "0 desconocido | 1 si | 2 no"
    }
```

**Previsto, sin implementar.** Tablas para la circulacion dentro de las estaciones y los transbordos:

```mermaid
erDiagram
    level ||--o{ stop : "ubica"
    stop ||--o{ pathway : "from_stop"
    stop ||--o{ pathway : "to_stop"
    stop ||--o{ transfer : "from_stop"
    stop ||--o{ transfer : "to_stop"

    stop {
        string stop_id PK "definida en el diagrama anterior"
        string level_id FK
    }
    level {
        string level_id PK
        float level_index
        string level_name
    }
    pathway {
        string pathway_id PK
        string from_stop_id FK
        string to_stop_id FK
        int pathway_mode "1 pasillo | 2 escalera | 3 anden rodante | 4 escalera electrica | 5 ascensor | 6 torniquete | 7 salida"
        int is_bidirectional
        float length
        int traversal_time
        int stair_count
        float max_slope
        float min_width
        string signposted_as
        string reversed_signposted_as
        uuid provenance_id FK "data_provenance, diagrama 1B"
    }
    transfer {
        uuid transfer_id PK
        string from_stop_id FK
        string to_stop_id FK
        string from_route_id FK
        string to_route_id FK
        int transfer_type
        int min_transfer_time "segundos"
    }
```

Y columnas en las tablas actuales:

| Tabla | Columna | Para que |
|---|---|---|
| `shape`, `stop`, `trip` | `provenance_id` | Origen del dato (`data_provenance`, diagrama 1B) |
| `trip` | `fleet_type_id` | Flota planificada, si se conoce (referencia logica a `transport.fleet_type`) |
| `route` | `service_category` | METRO, METROCABLE, TRANVIA, TRONCAL, ALIMENTADORA u OTRO |
| `stop` | `tts_stop_name`, `platform_code`, `zone_id` | Texto para lectores de pantalla, anden y zona |

### 1B. Accesibilidad de infraestructura, proveniencia y exportacion al motor

```mermaid
erDiagram
    data_provenance ||--o{ stop_accessibility : "respalda"
    data_provenance ||--o{ equipment : "respalda"
    data_provenance ||--o{ street_attribute_override : "respalda"
    feed_version ||--o{ data_provenance : "lote de carga"
    feed_version ||--o{ routing_export : "se compila en"

    feed_version {
        uuid feed_version_id PK "definida en el diagrama 1A"
    }
    stop_accessibility {
        string stop_id PK, FK "network.stop, diagrama 1A; relacion 1 a 1"
        string step_free_access "YES | NO | UNKNOWN"
        float curb_height_cm
        float platform_gap_cm
        float clear_width_cm
        string ramp_available "YES | NO | UNKNOWN"
        string tactile_paving "YES | NO | UNKNOWN"
        string audible_signals "YES | NO | UNKNOWN"
        string visual_signage "YES | NO | UNKNOWN"
        string seating "YES | NO | UNKNOWN"
        string shelter "YES | NO | UNKNOWN"
        string staff_assistance "YES | NO | UNKNOWN"
        uuid provenance_id FK
        timestamp updated_at
    }
    equipment {
        string equipment_id PK
        string stop_id FK "network.stop, diagrama 1A; estacion donde esta"
        string pathway_id FK "network.pathway, diagrama 1A; opcional"
        string equipment_type "ELEVATOR | ESCALATOR | RAMP | LIFT_PLATFORM"
        string label
        string wheelchair_compatible "YES | NO | UNKNOWN"
        float cabin_width_cm
        float cabin_depth_cm
        string braille_buttons "YES | NO | UNKNOWN"
        string audio_announcements "YES | NO | UNKNOWN"
        string baseline_status "IN_SERVICE | OUT_OF_SERVICE | UNKNOWN; el estado en vivo es de monitoring"
        uuid provenance_id FK
        timestamp updated_at
    }
    street_attribute_override {
        uuid override_id PK
        bigint osm_way_id "way de OSM que se corrige"
        bigint from_node_id "nulo si aplica al way completo"
        bigint to_node_id
        geometry geom "solo si no hay way identificable"
        string wheelchair "YES | LIMITED | NO | UNKNOWN"
        float incline_pct
        string surface
        string sidewalk "BOTH | LEFT | RIGHT | NONE | UNKNOWN"
        int width_cm
        float kerb_height_cm
        string crossing_ramp "YES | NO | UNKNOWN"
        string tactile_paving "YES | NO | UNKNOWN"
        string status "ACTIVE | PENDING_REVIEW | REJECTED"
        uuid provenance_id FK
        timestamp created_at
        timestamp updated_at
    }
    data_provenance {
        uuid provenance_id PK "un registro por fuente y lote de carga"
        string source_id "metro_gtfs | geojson_alimentadoras | levantamiento | osm"
        string source_ref "URI o documento de origen"
        string data_class "OFFICIAL | CURATED | ESTIMATED | OBSERVED | ASSUMED"
        string method "OFFICIAL_SCHEDULE | FIELD_SURVEY | OSM_TAG | GEOJSON_DERIVED | CALIBRATED_FROM_AVL | EXPERT_ESTIMATE"
        string confidence "HIGH | MEDIUM | LOW"
        date valid_from
        date valid_to
        timestamp verified_at
        string verified_by
        uuid feed_version_id FK
        string notes
        timestamp created_at
    }
    routing_export {
        uuid export_id PK
        uuid feed_version_id FK
        string rules_version "version de las reglas del compilador"
        timestamp accessibility_snapshot_at
        timestamp fleet_snapshot_at "lectura de transport por puerto"
        string gtfs_uri "GTFS compilado para el motor, S3 Raw"
        string osm_enriched_uri "extracto OSM con overrides aplicados"
        date osm_extract_date
        string dem_version
        string graph_uri "graphs/version GTFS/ en S3"
        string checksum_sha256
        string status "BUILDING | READY | ACTIVE | FAILED"
        timestamp created_at
        string created_by
    }
```

## 2. Modulo transport: esquema `transport`

Identidad estatica de vehiculos, flota y homologacion de los identificadores del AVL/telemetria con el GTFS de network. La posicion y el estado en vivo pertenecen a monitoring.

`fleet_type` es un tipo o modelo de vehiculo (p. ej. "bus padron electrico de piso bajo", "buseta alimentadora", "cabina de Metrocable"), no la flota de un operador. La accesibilidad se define en dos niveles:

- **Por tipo (`fleet_type_accessibility`)**: valor por defecto. Es lo que se usa al planificar, porque el GTFS solo sabe que tipo de vehiculo cubre un viaje (`network.trip.fleet_type_id`), no cual vehiculo.
- **Por vehiculo (`vehicle_accessibility`)**: excepciones permanentes de un vehiculo frente a su tipo (unidades sin rampa, buses adaptados). Cada campo nulo significa "igual que su tipo". La accesibilidad efectiva de un vehiculo es la de su tipo con estas excepciones aplicadas. Se usa durante el viaje, cuando monitoring ya sabe que vehiculo cubre el trip, para avisar al usuario.
- **Fallas temporales** (la rampa del bus esta dañada hoy) no van aqui: son alertas de monitoring sobre el vehiculo (`alert_entity.vehicle_key`) o reportes `VEHICLE_NOT_ACCESSIBLE` de incidents.

Regla del compilador de exportacion: un trip solo se publica con `wheelchair_accessible = 1` si su `fleet_type_id` es conocido y su tipo es accesible. Si la ruta mezcla tipos accesibles y no accesibles y no se sabe cual cubre el trip, se publica `0` (desconocido).

```mermaid
erDiagram
    fleet_type ||--o{ vehicle : "clasifica"
    fleet_type ||--o| fleet_type_accessibility : "caracteriza"
    vehicle ||--o| vehicle_accessibility : "excepciones"
    vehicle ||--o{ vehicle_identifier : "se conoce como"
    vehicle ||--o{ vehicle_route_assignment : "opera"

    fleet_type {
        string fleet_type_id PK
        string name
        string vehicle_mode "BUS | BUS_ARTICULADO | TREN_METRO | CABINA | TRANVIA"
        int capacity_seated
        int capacity_standing
    }
    fleet_type_accessibility {
        string fleet_type_id PK, FK "relacion 1 a 1"
        string low_floor "YES | NO | UNKNOWN"
        string ramp "NONE | MANUAL | AUTOMATIC | UNKNOWN"
        int wheelchair_spaces
        int priority_seats
        string audio_announcements "YES | NO | UNKNOWN"
        string visual_displays "YES | NO | UNKNOWN"
        string boarding_assistance "YES | NO | UNKNOWN"
        string data_class "OFFICIAL | CURATED | ESTIMATED | OBSERVED | ASSUMED"
        string method "FIELD_SURVEY | OPERATOR_DATA | EXPERT_ESTIMATE"
        string confidence "HIGH | MEDIUM | LOW"
        string source_ref "documento o levantamiento de origen"
        timestamp verified_at
        timestamp updated_at
    }
    vehicle {
        string vehicle_id PK "ID estable de la plataforma"
        string plate
        string agency_id "ref logica a network.agency"
        string fleet_type_id FK
        string status "ACTIVE | INACTIVE"
        timestamp created_at
        timestamp updated_at
    }
    vehicle_accessibility {
        string vehicle_id PK, FK "relacion 1 a 1; solo existe si el vehiculo difiere de su tipo"
        string low_floor "YES | NO | UNKNOWN; nulo = igual que el tipo"
        string ramp "NONE | MANUAL | AUTOMATIC | UNKNOWN; nulo = igual que el tipo"
        int wheelchair_spaces "nulo = igual que el tipo"
        int priority_seats "nulo = igual que el tipo"
        string audio_announcements "YES | NO | UNKNOWN; nulo = igual que el tipo"
        string visual_displays "YES | NO | UNKNOWN; nulo = igual que el tipo"
        string boarding_assistance "YES | NO | UNKNOWN; nulo = igual que el tipo"
        string reason "p. ej. UNIDAD_ANTIGUA | ADAPTADO | OTRO"
        string data_class "OFFICIAL | CURATED | ESTIMATED | OBSERVED | ASSUMED"
        string method "FIELD_SURVEY | OPERATOR_DATA | EXPERT_ESTIMATE"
        string confidence "HIGH | MEDIUM | LOW"
        string source_ref
        timestamp verified_at
        timestamp updated_at
    }
    vehicle_identifier {
        uuid identifier_id PK
        string vehicle_id FK
        string source_system "UK con source_vehicle_id y valid_from"
        string source_vehicle_id "idvehiculo del AVL"
        string source_plate "placavehiculo tal como llega"
        date valid_from
        date valid_to "nulo si sigue vigente"
        string match_method "MANUAL | PLATE_MATCH | IMPORTED"
    }
    vehicle_route_assignment {
        uuid assignment_id PK
        string vehicle_id FK
        string route_id "ref logica a network.route"
        date valid_from
        date valid_to "nulo si sigue vigente"
        string source
    }
    source_route_mapping {
        uuid mapping_id PK
        string source_system
        string source_code_type "IDRUTA | CODIGO_RUTA | CODIGORUTA | RUTAOT"
        string source_code "UK con source_system y source_code_type"
        string route_id "ref logica a network.route"
        int direction_id "nulo si el codigo no la distingue"
        string confidence "HIGH | MEDIUM | LOW"
        string gtfs_version "version de network con la que se valido"
        date valid_from
        date valid_to
        string notes
    }
```

## 3. Modulo monitoring: esquema `monitoring`

```mermaid
erDiagram
    active_alert ||--o{ alert_entity : "afecta"
    trip_update ||--o{ stop_time_update : "paradas"
    active_alert ||--o{ outbox_event : "publica, aggregate_id sin FK"

    vehicle_state {
        string vehicle_key PK "columna generada: source_id || ':' || source_vehicle_id; clave de particion en Kafka"
        string source_id "sistema que envia la telemetria"
        string source_vehicle_id "idvehiculo tal como llega"
        string vehicle_id "ref logica a transport.vehicle; nulo si no hay match"
        string route_id "ref logica a network.route"
        int direction_id
        string trip_id "ref logica a network.trip; nulo si no hay match"
        string match_status "MATCHED | ROUTE_ONLY | UNMATCHED"
        float match_confidence
        float lat
        float lon
        float bearing
        float speed_mps
        string occupancy_status "enum de GTFS-RT; nulo si no hay dato fiable"
        timestamp event_ts "instante de captura del GPS"
        timestamp ingest_ts
        timestamp last_seen_at "base del calculo de frescura"
        string freshness_status "FRESH | STALE | OFFLINE"
        string source_mode "LIVE | REPLAY | SIMULATED"
        string quality_flags "INVALID_COORD | OUT_OF_ORDER | DUPLICATE | OTROS"
        string last_event_id "para no sobrescribir con eventos mas viejos"
        string gtfs_version
        timestamp updated_at
    }
    active_alert {
        uuid alert_id PK
        string origin_type "INCIDENT_REPORT | MANUAL"
        string origin_ref "report_id, ref logica a incidents.report"
        string cause "enum GTFS-RT, p. ej. TECHNICAL_PROBLEM | CONSTRUCTION | MAINTENANCE"
        string effect "enum GTFS-RT, p. ej. ACCESSIBILITY_ISSUE | DETOUR | NO_SERVICE | SIGNIFICANT_DELAYS"
        string header_text
        string description_text
        timestamp active_from
        timestamp active_until "nulo si es indefinida"
        string status "ACTIVE | CLEARED | EXPIRED"
        timestamp created_at
        timestamp updated_at
        timestamp cleared_at
    }
    alert_entity {
        uuid alert_entity_id PK
        uuid alert_id FK
        string route_id "ref logica a network.route; solo una referencia por fila"
        string stop_id "ref logica a network.stop"
        string trip_id "ref logica a network.trip"
        string equipment_id "ref logica a network.equipment"
        string vehicle_key
    }
    trip_update {
        string trip_id PK "ref logica a network.trip"
        string start_date PK "fecha de servicio AAAAMMDD"
        string route_id
        int direction_id
        string vehicle_key
        string schedule_relationship "SCHEDULED | ADDED | CANCELED"
        int delay_s "retraso general, opcional"
        string source "FEED | ML_MODEL"
        string model_version "nulo si viene del feed"
        timestamp generated_at
    }
    stop_time_update {
        string trip_id PK, FK
        string start_date PK, FK
        int stop_sequence PK
        string stop_id
        timestamp predicted_arrival
        timestamp predicted_departure
        int arrival_delay_s
        timestamp arrival_p10 "limite inferior del intervalo"
        timestamp arrival_p90 "limite superior del intervalo"
        string schedule_relationship "SCHEDULED | SKIPPED | NO_DATA"
    }
    processed_event {
        uuid event_id PK "event_id del EventEnvelope"
        string topic "telemetry.trip-update (Kafka) | incident.report (por puerto)"
        timestamp processed_at
    }
    outbox_event {
        uuid outbox_id PK
        string aggregate_id "alert_id"
        string topic "monitoring.operational-event"
        string event_type "ALERT_ACTIVATED | ALERT_CLEARED | VEHICLE_STALE"
        bytes payload "EventEnvelope en protobuf"
        timestamp created_at
        timestamp dispatched_at "nulo hasta entregarlo a journeys por puerto"
        timestamp published_at "nulo hasta confirmar publicacion en Kafka"
        int attempts
    }
```

## 4. Modulo journeys: esquema `journeys`

**Implementado en parte** (migracion `InitJourneys`): `journey`, `journey_constraint_snapshot` e `itinerary`. El
diagrama es el diseño completo. Lo que cambia en lo ya creado:

- **Guardar al buscar, desarmar al iniciar.** `itinerary.detail` (JSONB) y `detail_version` guardan cada
  alternativa completa. Al iniciar el viaje, solo la elegida pasa a `itinerary_leg` y sus tablas, y se borran los
  demas `detail` (por implementar).
- **`journey.gtfs_versions`** (JSONB, version vigente por feed) en lugar de `gtfs_version`. Sin `routing_export_id`
  mientras no exista `routing_export`.
- **Origen y destino admiten nulo**, para borrarlos cuando un viaje no iniciado expire. Vence 24 horas despues de lo mas tardio entre `created_at` y
  `requested_time`; se borran tambien `detail` y `journey_constraint_snapshot` (migracion `IndexPlannedJourneys`).
- En `itinerary` faltan los campos de re-ranking y tiempo real; `journey_constraint_snapshot` no tiene aun
  `max_transfers` ni `avoid_crowding`, que el perfil no declara.

```mermaid
erDiagram
    journey ||--o| journey_constraint_snapshot : "aplica"
    journey ||--o| journey_progress : "estado actual"
    journey ||--o{ itinerary : "propone"
    journey ||--o{ journey_event : "historial"
    itinerary ||--o{ itinerary_leg : "tramos"
    itinerary_leg ||--o{ leg_step : "instrucciones"
    itinerary_leg ||--o{ leg_equipment : "usa"
    itinerary_leg ||--o{ leg_stop : "pasa por"
    itinerary |o--o{ journey_event : "referencia"
    journey ||--o{ outbox_event : "publica, aggregate_id sin FK"

    journey {
        uuid journey_id PK
        uuid user_id "ref logica a users.user_profile"
        string status "PLANNED | ACTIVE | PAUSED | COMPLETED | CANCELLED | EXPIRED"
        geometry origin_geom "punto"
        string origin_label
        geometry destination_geom "punto"
        string destination_label
        timestamp requested_time
        string time_mode "DEPART_AT | ARRIVE_BY"
        string engine_id "OTP | MOTIS"
        string gtfs_version "network.feed_version.version"
        uuid routing_export_id "ref logica a network.routing_export"
        timestamp created_at
        timestamp started_at
        timestamp ended_at
        timestamp updated_at
    }
    journey_constraint_snapshot {
        uuid journey_id PK, FK
        boolean profile_applied "false si el usuario no declaro perfil"
        boolean step_free_required
        float max_slope_pct
        int max_walk_m
        int max_transfers
        float transfer_time_factor
        boolean avoid_crowding
        timestamp created_at "base para la politica de retencion; nunca sale a Kafka"
    }
    journey_progress {
        uuid journey_id PK, FK "una fila por viaje activo; se sobrescribe"
        uuid itinerary_id FK "itinerario en curso"
        int current_leg_seq
        int current_step_seq
        float last_lat "ultima posicion recibida; no se guarda historial"
        float last_lon
        float last_accuracy_m
        timestamp last_position_at
        int off_route_count "envios consecutivos fuera de ruta"
        int version "control optimista entre replicas del api"
        timestamp updated_at
    }
    itinerary {
        uuid itinerary_id PK
        uuid journey_id FK
        int rank "orden final tras el re-ranking"
        boolean is_selected
        timestamp planned_start
        timestamp planned_end
        int duration_s
        int walk_distance_m
        int transfers
        string accessibility_confidence "HIGH | MEDIUM | LOW segun proveniencia de los datos usados"
        float accessibility_score "puntaje de re-ranking"
        int arrival_uncertainty_s "nulo si no hay prediccion"
        boolean realtime_used
        string engine_itinerary_ref "identificador devuelto por el motor"
        timestamp created_at
    }
    itinerary_leg {
        uuid leg_id PK
        uuid itinerary_id FK
        int seq
        string mode "WALK | BUS | METRO | CABLE | TRAM | OTHER"
        string route_id "ref logica a network.route"
        string trip_id "ref logica a network.trip"
        string from_stop_id "ref logica a network.stop"
        string to_stop_id
        string from_name "snapshot del nombre"
        string to_name
        timestamp planned_start
        timestamp planned_end
        int distance_m
        float max_slope_pct "tramos a pie; nulo si el motor no lo expone"
        geometry geom "linestring para navegacion"
    }
    leg_equipment {
        uuid leg_id PK, FK
        string equipment_id PK "ref logica a network.equipment; indice para alertas"
    }
    leg_stop {
        uuid leg_id PK, FK
        int seq PK "orden dentro del tramo; incluye parada de subida y de bajada"
        string stop_id "ref logica a network.stop; indice para alertas"
        int stop_sequence "stop_sequence del trip en network"
        timestamp planned_arrival
    }
    leg_step {
        uuid step_id PK
        uuid leg_id FK
        int seq
        string maneuver "TURN_LEFT | TURN_RIGHT | CONTINUE | ELEVATOR | STAIRS | BOARD | ALIGHT"
        string instruction_text
        int distance_m
        float lat
        float lon
        string accessibility_note "aviso asociado al paso"
    }
    journey_event {
        uuid event_id PK
        uuid journey_id FK
        uuid itinerary_id FK "opcional"
        string event_type "PLANNED | STARTED | PAUSED | RESUMED | DEVIATION_DETECTED | ROUTE_RECALCULATED | COMPLETED | CANCELLED | EXPIRED"
        int leg_seq "tramo en el que ocurrio, opcional"
        string reason "USER_OFF_ROUTE | EQUIPMENT_OUT_OF_SERVICE | ALERT_AFFECTED | USER_REQUEST | INACTIVITY"
        uuid alert_id "ref logica a monitoring.active_alert si reason es ALERT_AFFECTED"
        string detail "texto breve sin datos personales"
        float event_lat "solo en desvios; sujeto a retencion"
        float event_lon
        timestamp occurred_at
    }
    processed_event {
        uuid event_id PK "event_id del EventEnvelope"
        string topic "monitoring.operational-event (entregado por puerto)"
        timestamp processed_at
    }
    outbox_event {
        uuid outbox_id PK
        string aggregate_id "journey_id"
        string topic "journey.lifecycle"
        string event_type
        bytes payload "EventEnvelope en protobuf; sin restricciones de accesibilidad"
        timestamp created_at
        timestamp published_at "nulo hasta confirmar publicacion en Kafka; sin consumidor por puerto"
        int attempts
    }
```

## 5. Modulo users: esquema `users`

**Implementado en parte** (migraciones `InitUsers`, `UserRegistration` y `ModuleSchemas`): `user_profile`, `legal_acceptance`,
`consent_record` y `accessibility_profile`. El diagrama es el diseño completo; las columnas de las tablas ya creadas
aun difieren en algunos campos (ver las migraciones).

Incluye la cuenta de aplicacion, las preferencias y el perfil de accesibilidad (en el codigo todavia es el modulo `accessibility`, por fusionar; ver 0.1).

Tratamiento del perfil de accesibilidad (`accessibility_profile`), dato sensible:

- Solo existe si hay un `consent_record` vigente con `purpose = ACCESSIBILITY_PROFILE`. Al revocarlo se elimina el perfil, pero no la cuenta.
- Permisos por tabla: solo los casos de uso del perfil trabajan con el rol de base de datos que tiene acceso a `accessibility_profile` (`SET LOCAL ROLE` dentro de su transaccion); el resto de casos de uso de users no puede leerla.
- Nunca viaja por Kafka ni llega a S3. journeys lo lee por el puerto de users al planificar y guarda una copia minima en `journeys.journey_constraint_snapshot`.
- Las preferencias de interfaz (`display_preference`) van aparte porque cualquier usuario puede necesitarlas sin declarar un perfil ni dar el consentimiento de dato sensible.

```mermaid
erDiagram
    user_profile ||--o| notification_preference : "configura"
    user_profile ||--o| display_preference : "configura"
    user_profile ||--o{ consent_record : "consiente"
    user_profile ||--o{ legal_acceptance : "acepta"
    user_profile ||--o| accessibility_profile : "declara, opcional"

    user_profile {
        uuid user_id PK
        string cognito_sub UK "vinculo con Cognito"
        string role "citizen | reviewer | admin; vive solo en la base de datos, sin grupos ni atributos en Cognito"
        string display_name
        string language
        string status "ACTIVE | DELETION_REQUESTED | ANONYMIZED"
        timestamp role_updated_at
        uuid role_updated_by "user_id de quien cambio el rol"
        timestamp registered_at "nulo hasta completar el registro"
        timestamp created_at
        timestamp updated_at
    }
    legal_acceptance {
        uuid acceptance_id PK
        uuid user_id FK "UK con document y version"
        string document "terms_of_service | personal_data_policy"
        int version
        timestamp accepted_at
    }
    notification_preference {
        uuid user_id PK, FK
        boolean push_enabled
        boolean email_enabled
        boolean notify_route_alerts
        boolean notify_equipment_alerts
        boolean notify_report_updates
        time quiet_hours_start
        time quiet_hours_end
        timestamp updated_at
    }
    display_preference {
        uuid user_id PK, FK
        boolean high_contrast
        float font_scale "1.0 por defecto"
        timestamp updated_at
    }
    consent_record {
        uuid consent_id PK
        uuid user_id FK
        string purpose "ACCESSIBILITY_PROFILE | JOURNEY_LOCATION | USAGE_ANALYTICS | NOTIFICATIONS"
        int policy_version
        timestamp granted_at
        timestamp revoked_at "nulo si sigue vigente; si es ACCESSIBILITY_PROFILE se elimina el perfil"
    }
    accessibility_profile {
        uuid user_id PK, FK "relacion 1 a 1; dato sensible con permisos propios"
        string mobility_aid "NONE | WHEELCHAIR | CANE | WALKER | CRUTCHES | OTHER"
        boolean step_free_required
        float max_slope_pct
        int max_walk_m
        int max_transfers
        float transfer_time_factor "multiplica el tiempo minimo de transbordo"
        boolean avoid_crowding
        boolean needs_audio_guidance
        timestamp created_at
        timestamp updated_at
    }
```

## 6. Modulo incidents: esquema `incidents`

```mermaid
erDiagram
    report ||--o{ report_status_history : "evoluciona"
    report ||--o{ outbox_event : "publica, aggregate_id sin FK"

    report {
        uuid report_id PK
        uuid user_id "ref logica a users.user_profile; nulo si la cuenta se anonimizo"
        string category "ELEVATOR_OUT_OF_SERVICE | RAMP_BLOCKED | STOP_DAMAGED | VEHICLE_NOT_ACCESSIBLE | WRONG_INFORMATION | OTHER"
        string target_type "ROUTE | STOP | STATION | EQUIPMENT | VEHICLE | OTHER"
        string target_id "ref logica a network o, si es VEHICLE, a transport.vehicle"
        string target_name_snapshot "nombre del objetivo al reportar"
        string gtfs_version "version de network con la que se valido target_id"
        string description
        geometry location "punto, opcional"
        timestamp observed_at
        string status "RECEIVED | IN_REVIEW | CONFIRMED | ATTENDED | CLOSED"
        string resolution_note
        timestamp created_at
        timestamp updated_at
        timestamp closed_at
    }
    report_status_history {
        uuid history_id PK
        uuid report_id FK
        string from_status
        string to_status
        uuid actor_id "ref logica a users.user_profile; nulo si fue el sistema"
        string actor_role "citizen | reviewer | admin | system"
        string note
        timestamp changed_at
    }
    outbox_event {
        uuid outbox_id PK
        string aggregate_id "report_id"
        string topic "incident.report"
        string event_type "REPORT_CREATED | REPORT_STATUS_CHANGED"
        bytes payload "EventEnvelope en protobuf; sin datos de accesibilidad"
        timestamp created_at
        timestamp dispatched_at "nulo hasta entregarlo a monitoring por puerto"
        timestamp published_at "nulo hasta confirmar publicacion en Kafka"
        int attempts
    }
```

## 7. Modulo auth: sin esquema

auth valida los JWT emitidos por Amazon Cognito (firma con JWKS, emisor, audiencia y expiracion). En cada peticion, `JwtAuthGuard` ejecuta `AuthenticateUserUseCase`, que llama a `ProvisionUserUseCase` de users con el `cognito_sub` del token: crea el perfil con rol `citizen` en la primera peticion o lo carga de la base de datos, y deja el usuario con su rol en la peticion para que `RolesGuard` autorice. El rol no viaja en el token: Cognito no tiene grupos ni atributos personalizados. Credenciales, contraseñas y tokens viven en Cognito; el vinculo `cognito_sub` a `user_id` y el rol de aplicacion viven en `users.user_profile`. No necesita tablas propias; la cache de claves JWKS puede vivir en memoria.

## 8. Modulo analytics: lago de datos (sin esquema PostgreSQL)

Tablas registradas en Glue Data Catalog y consultadas con Athena. Una base de Glue por zona: `raw`, `trusted`, `refined`. Las relaciones del diagrama son de derivacion entre datasets, no claves foraneas.

`vehicle_position` es la que hoy escriben lake-sink y la carga del historico (Parquet, [eventos-kafka.md](eventos-kafka.md) seccion 5.7): tiene solo lo que viaja en el evento. El vehiculo de transport, el estado y la confianza del emparejamiento con la red los calcula monitoring y no salen por Kafka; si analytics los necesita, se derivan en Refined o se agregan al evento.

```mermaid
erDiagram
    vehicle_position ||--o{ stop_arrival_observed : "se deriva de"
    stop_arrival_observed ||--o{ headway_observed : "se agrega en"
    stop_arrival_observed ||--o{ segment_travel_time : "se agrega en"
    operational_event ||--o{ equipment_outage : "se deriva de"
    report_event ||--o{ report_kpi_daily : "se agrega en"
    journey_lifecycle_event ||--o{ journey_usage_daily : "se agrega en"

    vehicle_position {
        string event_id PK "trusted (lake-sink); dedup por event_id en la compactacion"
        string event_type
        int schema_version
        timestamp event_ts "en REPLAY, reloj simulado"
        string trace_id
        string source_id
        string vehicle_key "source_id:source_vehicle_id"
        string vehicle_label
        string license_plate
        string wheelchair_accessible "WHEELCHAIR_ACCESSIBLE | UNKNOWN"
        string route_id "network.route; nulo si la ruta no esta en el GTFS"
        string trip_id "network.trip; nulo si no hay match"
        int direction_id
        string trip_start_date
        string trip_start_time
        double lat "6 decimales"
        double lon "6 decimales"
        double bearing
        double speed_mps
        string replay_run_id
        timestamp ingest_ts
        timestamp original_event_ts "instante en la fuente"
        string gtfs_version
        string source_record_ref
        string source_trip_ref
        string source_route_code
        string quality_flags "lista"
        int boarded
        int alighted
        int kafka_partition
        bigint kafka_offset
        date event_date "particion, fecha local"
        string source_mode "particion: LIVE | REPLAY | SIMULATED | HISTORICAL (carga de CSV)"
    }
    operational_event {
        string event_id PK "trusted; copia de monitoring.operational-event"
        string event_type "ALERT_ACTIVATED | ALERT_CLEARED | VEHICLE_STALE"
        string alert_id
        string cause
        string effect
        string entity_refs "route, stop, trip, equipment afectados"
        timestamp event_ts
        date event_date "particion"
    }
    report_event {
        string event_id PK "trusted; copia de incident.report"
        string report_id
        string user_pseudo_id "pseudonimizado por lake-sink"
        string event_type "REPORT_CREATED | REPORT_STATUS_CHANGED"
        string category
        string target_type
        string target_id
        string from_status
        string to_status
        timestamp event_ts
        date event_date "particion"
    }
    journey_lifecycle_event {
        string event_id PK "trusted; copia de journey.lifecycle"
        string journey_id
        string user_pseudo_id "pseudonimizado por lake-sink"
        string event_type
        string reason
        int leg_seq
        string engine_id
        string gtfs_version
        timestamp event_ts
        date event_date "particion; sin coordenadas ni restricciones"
    }
    stop_arrival_observed {
        string arrival_id PK "refined"
        string trip_id "network.trip"
        string route_id
        int direction_id
        string stop_id "network.stop"
        int stop_sequence
        date service_date "particion"
        timestamp observed_arrival_ts
        timestamp scheduled_arrival_ts "nulo en servicio por frecuencia"
        int delay_s
        string detection_method "GEOFENCE | INTERPOLATED"
        string vehicle_id
        float match_confidence
        string gtfs_version
    }
    headway_observed {
        string route_id "refined; network.route"
        int direction_id
        string stop_id "network.stop"
        date service_date
        timestamp bucket_start
        timestamp bucket_end
        int observed_headway_p50_s
        int observed_headway_p90_s
        int scheduled_headway_s "nulo si no hay frecuencia oficial"
        int sample_count
        string gtfs_version
    }
    segment_travel_time {
        string route_id "refined; network.route"
        int direction_id
        string from_stop_id "network.stop"
        string to_stop_id "network.stop"
        string day_type "WEEKDAY | SATURDAY | SUNDAY_HOLIDAY"
        string time_bucket "p. ej. 06:00-06:30"
        int travel_time_p50_s
        int travel_time_p90_s
        int sample_count
        string gtfs_version
    }
    equipment_outage {
        string outage_id PK "refined"
        string equipment_id "network.equipment"
        string stop_id "network.stop"
        timestamp started_at
        timestamp ended_at "nulo si sigue activa"
        int duration_min
        string origin_type "INCIDENT_REPORT | MANUAL"
        string origin_ref "report_id o alert_id"
        string gtfs_version
    }
    report_kpi_daily {
        date day "refined"
        string category
        string target_type
        int reports_created
        int reports_confirmed
        int reports_closed
        int time_to_review_p50_min
        int time_to_close_p50_min
    }
    journey_usage_daily {
        date day "refined; solo agregados, umbral minimo de conteo"
        string engine_id
        int journeys_planned
        int journeys_started
        int journeys_completed
        int recalculations
        int deviations
    }
```
