# Motor de rutas, actualizacion del GTFS y fases posteriores

Complementa a [esquemas-datos.md](esquemas-datos.md), que define las tablas de cada modulo, y a [eventos-kafka.md](eventos-kafka.md). Aqui estan los procesos que usan esas tablas: como se actualiza la red, como llegan los datos al motor de planificacion, como journeys planifica con ellos y lo que queda para fases posteriores.

## 1. Proceso de actualizacion del GTFS y carga de la extension

En el piloto no hay un modulo especializado de importacion: se usan migraciones, seeders y cargas controladas, y la actualizacion la ejecuta el equipo de desarrollo con un comando. Cada paso es un caso de uso del modulo network, para que en una fase posterior el panel administrativo los invoque sin reescribir la logica.

```mermaid
flowchart TB
    A["1. Registrar<br/>sube gtfs.zip a S3 Raw<br/>crea feed_version inactiva con checksum"]
    B{"2. Validar<br/>validador GTFS de MobilityData<br/>guarda validation_status y reporte"}
    C["3. Cargar en tablas temporales<br/>genera frequency_id, transfer_id, stop.geom<br/>crea data_provenance del lote<br/>copia fleet_type_id por trip_id o regla por ruta"]
    D["4. Comparar con la version activa<br/>rutas, paradas y viajes nuevos o eliminados<br/>extension huerfana: stop_accessibility, equipment,<br/>pathways o transfers cuyo ID ya no existe"]
    E{"5. Revision humana<br/>del reporte de diferencias"}
    F["6. Activar en una transaccion<br/>reemplaza las tablas GTFS<br/>is_active pasa a la nueva version<br/>la extension no se toca: esta anclada a los IDs"]
    G["7. Exportar al motor<br/>routing_export, compilador y grafo en S3"]
    H["8. Desplegar el grafo<br/>el servidor del motor carga la nueva version<br/>routing_export pasa a ACTIVE"]
    X["Version descartada<br/>queda registrada con su reporte"]

    A --> B
    B -->|PASSED o WARNINGS| C
    B -->|FAILED| X
    C --> D --> E
    E -->|aprobada| F
    E -->|rechazada| X
    F --> G --> H
```

Reglas del proceso:

- **IDs estables.** Las referencias de journeys, incidents, monitoring, transport y el lago dependen de que `route_id`, `stop_id`, `trip_id` y `pathway_id` no cambien entre versiones. Si el operador cambia IDs, el paso 4 lo detecta y hay que mapearlos antes de activar.
- **Una sola version en las tablas.** Las tablas GTFS guardan solo la version activa. Las versiones anteriores quedan en S3 Raw (`feed_version.s3_uri`); los demas modulos conservan `gtfs_version` y los nombres snapshot.
- **Extension huerfana.** Las filas de extension cuyo ID desaparece no se borran automaticamente: se listan en el reporte del paso 4 para que se reasignen o se den de baja.
- **Pathways y levels.** Son archivos GTFS, pero si el zip del operador no los trae se construyen por levantamiento y se cargan como la extension; el paso 6 no debe borrarlos si la nueva version tampoco los trae.

Origen de los datos que no vienen en el zip:

| Datos | Fuente | Carga en el piloto | Fase posterior |
|---|---|---|---|
| `stop_accessibility`, `equipment` | Levantamiento en campo, informacion del operador, etiquetas de OSM | Plantillas CSV en S3 Raw (zona de accesibilidad) cargadas con scripts | Formularios del panel por puertos de network |
| `street_attribute_override` | Curaduria, levantamientos, reportes ciudadanos confirmados | Igual, con `status = PENDING_REVIEW` | Revision y aprobacion en el panel |
| `pathway`, `level` (si no vienen en el zip) | Levantamiento en estaciones | Plantillas CSV con el formato de `pathways.txt` y `levels.txt` | Panel |
| `transport.fleet_type_accessibility` | Datos de flota del operador | Script de transport | Panel por puertos de transport |
| `data_provenance` | Generada por cada carga | Automatica | Automatica |
| `frequency_id`, `transfer_id`, `stop.geom`, `provenance_id` en tablas GTFS | Generados por el importador | Automatica (paso 3) | Automatica |
| `trip.fleet_type_id` | Copia de la version anterior por `trip_id` o regla por ruta | Paso 3 | Paso 3, editable en el panel |

## 2. Flujo: de las tablas de network y transport al calculo de rutas

```mermaid
flowchart TB
    subgraph RED["network: fuente de verdad de la red"]
        CORE["Nucleo GTFS<br/>route, trip, stop_time, frequency,<br/>stop, pathway, transfer, shape"]
        EXT["Accesibilidad de infraestructura<br/>stop_accessibility, equipment,<br/>street_attribute_override"]
        PROV["data_provenance<br/>fuente, metodo, confianza"]
        COMP["Compilador de exportacion<br/>reglas conservadoras:<br/>desconocido nunca se publica como accesible"]
    end

    TRA["transport<br/>fleet_type, fleet_type_accessibility<br/>(puerto en proceso)"]

    subgraph ART["routing_export en S3 Raw: unicas entradas que el motor entiende"]
        GTFS["GTFS compilado<br/>wheelchair_boarding, wheelchair_accessible,<br/>pathways, transfers, tts_stop_name"]
        OSM["OSM enriquecido<br/>wheelchair, incline, surface, width<br/>segun overrides"]
        DEM["Modelo de elevacion"]
    end

    BUILD["Construccion del grafo<br/>contenedor bajo demanda,<br/>versionado en S3 graphs/version/"]
    ENGINE["Motor de planificacion<br/>OTP o MOTIS en EC2"]
    MON["monitoring<br/>endpoint GTFS-RT:<br/>VehiclePosition, TripUpdate, Alert"]

    subgraph VIA["journeys: RoutePlanner"]
        REQ["1. RoutingRequest<br/>origen, destino, hora, wheelchair on/off<br/>y parametros que el motor acepta por solicitud"]
        POST["3. Post-proceso propio<br/>filtra y reordena los candidatos con datos<br/>que el motor no entiende"]
    end

    ACC["users<br/>accessibility_profile"]
    RED2["network por puerto<br/>stop_accessibility, equipment, proveniencia"]
    MON2["monitoring por puerto<br/>alertas activas, predicciones"]
    OUT["Itinerarios ordenados<br/>con accessibility_confidence"]

    subgraph LAKE["Lago de datos (S3), leido por analytics"]
        OBS["Hechos observados (Refined)<br/>stop_arrival_observed,<br/>headway_observed, segment_travel_time"]
    end

    CORE --> COMP
    EXT --> COMP
    PROV --> COMP
    TRA -->|puerto| COMP
    COMP --> GTFS
    COMP --> OSM
    COMP --> DEM
    GTFS --> BUILD
    OSM --> BUILD
    DEM --> BUILD
    BUILD --> ENGINE
    MON -->|HTTP, polling, por validar| ENGINE
    ACC -->|puerto| REQ
    REQ -->|HTTP GraphQL o REST| ENGINE
    ENGINE -->|2. itinerarios candidatos| POST
    ACC -->|puerto| POST
    RED2 --> POST
    MON2 --> POST
    POST --> OUT
    MON -.->|Kafka y lake-sink| OBS
```

## 3. Estrategia de planificacion: motor mas post-proceso

El motor solo conoce lo que el compilador de exportacion pudo traducir a GTFS y OSM. El resto de los datos de accesibilidad se aplica en journeys, en dos momentos.

**Antes del motor (exclusiones fijas, sin costo extra en tiempo).** El compilador traduce `stop_accessibility` a `wheelchair_boarding`, la accesibilidad del tipo de vehiculo a `wheelchair_accessible` y `street_attribute_override` a etiquetas OSM. Con el modo silla de ruedas activo, el motor evita o penaliza lo marcado como no accesible y penaliza lo desconocido. El modo silla de ruedas solo se activa si el perfil exige acceso sin escalones (`step_free_required`); para otros perfiles (p. ej. baston) seria demasiado estricto y las restricciones se aplican en el post-proceso.

**Despues del motor (post-proceso en journeys):**

1. Pedir mas alternativas de las que se mostraran (p. ej. 8 a 10 para mostrar 3 a 5).
2. Reunir los IDs de paradas, rutas, trips y equipos de todas las alternativas y hacer una sola consulta por modulo: network (`stop_accessibility`, `equipment`, proveniencia, con cache en memoria porque solo cambia al activar una version), monitoring (alertas activas sobre esos IDs y predicciones) y users (perfil de accesibilidad, una vez).
3. Descartar las alternativas que violan una restriccion obligatoria: equipo o parada con alerta activa, parada sin acceso sin escalones si el perfil lo exige, pendiente, caminata o transbordos por encima de los limites del usuario.
4. Reordenar las restantes por criterios de preferencia (confianza de los datos, ocupacion, incertidumbre de llegada) y calcular `accessibility_score`, `accessibility_confidence` y `rank`.
5. Si no queda ninguna: volver a consultar al motor excluyendo lo problematico (rutas o trips; la exclusion de paradas por solicitud esta por verificar); si aun asi no hay resultados, mostrar las mas cercanas con advertencias explicitas. Nunca se presenta como accesible algo que no lo es.

**Regla: no se combinan tramos de itinerarios distintos.** Cada itinerario es una cadena coherente en lugar y tiempo; pegar tramos de alternativas distintas puede dejar transbordos imposibles (el siguiente vehiculo ya salio), tramos a pie sin calcular o cambios no accesibles dentro de una estacion. Cuando la primera parte de un itinerario sirve y la segunda no, se pide al motor una ruta nueva desde el punto de empalme, a la hora de llegada a ese punto y con las exclusiones necesarias, y se une a la primera parte. Es el mismo mecanismo del recalculo de un viaje activo (`ROUTE_RECALCULATED`): se conservan los tramos ya hechos y se planifica desde la posicion actual.

| Caso | Quien lo resuelve | Costo en tiempo |
|---|---|---|
| Parada o trip que se sabe no accesible | El motor (`wheelchair_boarding = 2`, `wheelchair_accessible = 2`) | Ninguno extra |
| Accesibilidad desconocida | El motor penaliza; el post-proceso baja la confianza y avisa | Bajo |
| Parada o equipo con alerta activa | El post-proceso descarta; si no queda nada, segunda consulta con exclusiones | Bajo o una consulta extra |
| Limites personales que el motor no recibe | El post-proceso filtra | Bajo |
| Vehiculo concreto no accesible (`vehicle_accessibility` o alerta) | Durante el viaje, cuando monitoring conoce el vehiculo del trip: aviso al usuario | Bajo |
| Viaje activo afectado por una alerta nueva | journeys recibe `ALERT_ACTIVATED` por puerto desde el publicador de monitoring y recalcula ([eventos-kafka.md](eventos-kafka.md)) | Una consulta por viaje afectado |

**Por validar en la prueba de concepto:**

- Tiempo del motor segun el numero de alternativas pedidas, tiempo del post-proceso y frecuencia de la segunda consulta. Meta propuesta: p95 del tiempo total de planificacion por debajo de 3 s.
- Si la version de OTP elegida permite excluir paradas por solicitud y planificar con punto intermedio (via).
- Que parametros de accesibilidad acepta OTP por solicitud y cuales son globales del servidor.

## 4. Fases posteriores

No entra en el piloto ni en las migraciones actuales.

- **Alternativas de itinerario guardadas.** En el piloto `journeys.itinerary` guarda todas las alternativas mostradas (con `rank` e `is_selected`) para medir el re-ranking. Despues se evaluara si basta con guardar la elegida, segun el volumen y la politica de retencion.
- **Productor de predicciones.** `monitoring.trip_update` y `stop_time_update` solo guardan lo que llega por `telemetry.trip-update`, y en el piloto probablemente nadie lo produce. Falta decidir si se construye un estimador simple como proceso aparte (retraso actual del vehiculo mas `segment_travel_time` de Refined), quien lo opera y donde corre.
- **Actualizacion del GTFS desde el panel administrativo.** El panel llamara a los mismos casos de uso de network del proceso de la seccion 1.
- **Calibracion de horarios con datos observados.** Un trabajo de datos compara `headway_observed` y `segment_travel_time` con lo planificado y deja candidatos en Refined. network los importa como propuestas (`calibration_proposal`: entidad y campo objetivo, valor actual y propuesto, muestras, confianza, estado `PROPOSED | APPROVED | REJECTED | APPLIED`), una persona las revisa en el panel y, al aplicarlas, network actualiza `frequency`, `stop_time` o `transfer` con un `data_provenance` de metodo `CALIBRATED_FROM_AVL`. Vive en network porque modifica datos de red; analytics solo lee.
  - Requisitos: confirmar la semantica de los CSV de telemetria, emparejar posiciones con `trip_id`, tener historial procesado en Trusted y Refined, y una pantalla de revision.
  - Ya queda preparado: el valor `CALIBRATED_FROM_AVL`, los identificadores `frequency_id` y `transfer_id`, y la telemetria completa en S3.
