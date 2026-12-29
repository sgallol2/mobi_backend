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
- **Una sola version en las tablas.** Las tablas GTFS guardan solo la version activa. Las versiones anteriores quedan en S3 Raw (`feed_version.source_uri`); los demas modulos conservan `gtfs_version` y los nombres snapshot.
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

### 1.1 Carga del GTFS en el backend

**Estado actual.** El comando `npm run network:gtfs` carga los GTFS en las tablas del esquema `network` (ver "Comando de carga"), pero **nada las lee todavia**: el adaptador `GtfsDirectorySource` sigue leyendo los `.txt` descomprimidos de las carpetas de `NETWORK_GTFS_DIR` (separadas por comas; por defecto `ingestion/data/gtfs/alimentadoras-2026.12.1`) una sola vez al arrancar y arma el `NetworkCatalog` en memoria. De ahi salen `GET /network/routes`, los mapas GeoJSON y el emparejamiento de monitoring. Lo siguiente es que el mapa y monitoring lean de la base.

**Diseno objetivo (actualizado el 29 de diciembre de 2026): la base como fuente de verdad; en memoria, solo lo que usa monitoring.**

- Las tablas del esquema `network` guardan la version activa (diagramas 1A y 1B). Son la unica forma de referenciar el nucleo GTFS desde `stop_accessibility`, `equipment`, `pathway` y `data_provenance`, de combinar varios feeds (Metro y alimentadoras) y de que el compilador de exportacion (seccion 2) lea todo junto.
- **Mapa:** los endpoints de red leen de la base. Son pocos datos y la app ya puede guardar la respuesta 5 minutos (`Cache-Control`).
- **monitoring:** empareja cada posicion, asi que conserva en memoria los trazados y viajes de las lineas con telemetria, y no la red completa. Los carga de la base y los reemplaza al activar una version nueva, sin reiniciar.
- **Sin horarios en la base:** `stop_times` (unas 882.000 filas en los 4 feeds) y los calendarios los usa OTP desde los zips. De `stop_times` solo se guarda el orden de las paradas, en `route_pattern`. Si el compilador de exportacion (seccion 2) los necesita, los lee del `gtfs.zip` de la version activa.
- **Una version activa por feed** (metro, alimentadoras, integrados, buses), no una sola para todos.
- `GtfsDirectorySource` se conserva para pruebas y para correr sin base.

**Comando de carga.** Un GTFS a la vez, desde la carpeta del backend y con `DATABASE_URL` en el entorno o en `.env`:

```cmd
npm run network:gtfs -- registrar --feed metro --zip ingestion/data/gtfs/metro-2025-ext-2026.12.2/gtfs.zip
npm run network:gtfs -- validar   --feed metro --version metro-2025-ext-2026.12.2
npm run network:gtfs -- preparar  --feed metro --version metro-2025-ext-2026.12.2
npm run network:gtfs -- comparar  --feed metro --version metro-2025-ext-2026.12.2
npm run network:gtfs -- activar   --feed metro --version metro-2025-ext-2026.12.2 --aprobado-por <nombre>
npm run network:gtfs -- estado
```

| Paso | Caso de uso | Que hace |
|---|---|---|
| 1. registrar | `RegisterFeedVersion` | Crea `feed_version` inactiva con el checksum del zip. La version sale de `feed_info.txt` o de `--version`. Con `--sha256` exige ese checksum (el de `infra/otp/versions.json`). Rechaza el mismo zip con otro nombre y otro zip con la misma version |
| 2. validar | `ValidateFeedVersion` | Revisa archivos, IDs, referencias, coordenadas y valores, y guarda `validation_status`. `FAILED` impide continuar; `WARNINGS`, no |
| 3. preparar | `StageFeedVersion` | Carga la version en `network_staging` y agrupa los viajes en patrones. Reemplaza lo que ese feed tuviera preparado |
| 4. comparar | `DiffFeedVersion` | Rutas y paradas nuevas, eliminadas o cambiadas frente a la version activa, e IDs que ya usa otro feed (`--limite`: cuantas se listan, 50 por defecto) |
| 5. Revisar | — | Una persona aprueba o rechaza el resultado del paso 4 |
| 6. activar | `ActivateFeedVersion` | Reemplaza las filas de ese feed en una transaccion y registra quien aprobo. Si falla, sigue la version anterior |

Para volver a una version anterior: `preparar`, `comparar` y `activar` con esa version. Su zip debe seguir en la misma ruta.

**Para automatizarlo (Airflow).** Cada paso es un proceso aparte que no pregunta nada y se puede repetir. En la imagen del backend es `node dist/cli/network-gtfs <paso> ...`.

- La ultima linea de la salida es un objeto JSON con `ok` y el resultado o el `error`.
- Codigos de salida: `0` correcto; `1` fallo tecnico u otra carga en curso (se puede reintentar); `2` parametros incorrectos; `3` rechazado por los datos o el estado de la version (reintentar no sirve).
- Un bloqueo en PostgreSQL impide que dos procesos preparen o activen a la vez.
- La aprobacion humana va entre `comparar` y `activar`. Las reglas quedan en el backend; Airflow solo ordena los pasos.
- OTP y la base deben usar las mismas versiones: el comando no reconstruye el grafo.

**Donde esta el codigo.** Reglas en `src/modules/network/domain/services/`, casos de uso en `application/use-cases/`, zip y PostgreSQL en `infrastructure/adapters/{gtfs-zip,postgres}/`, parametros y JSON en `presentation/cli/`. `src/cli/` arranca el comando sin levantar el API, Kafka ni el catalogo en memoria.

**Medido con los 4 feeds** (29 de diciembre de 2026, en local): 99.343 viajes en 202 patrones; los cinco pasos tardan entre 4 y 8 s por feed. Rutas, puntos de los trazados, paradas y viajes coinciden con el catalogo en memoria. Pico de memoria de `preparar`: 278 MB con el feed del Metro.

**Pendiente del diseno.**

- Zips en S3: otro adaptador del puerto `GtfsArchiveSource`.
- Validador de MobilityData y su reporte (`validation_report_uri`), ademas de la validacion propia.
- En la comparacion, filas de extension cuyo ID desaparece y posibles cambios de ID (misma posicion o nombre con otro ID).
- `data_provenance` desde `provenance.json`, `trip.fleet_type_id`, `pathway`, `level` y `transfer`, cuando existan esas tablas.
- `ExportRoutingData` (pasos 7 y 8): compilador y grafo (seccion 2).

**Cambio a PostGIS en local.** `docker-compose.yml` usa `postgis/postgis:16-3.5`. Un volumen nuevo no necesita nada. Uno creado con `postgres:16` conserva los datos, pero la imagen trae otra version de glibc y hay que reconstruir los indices de texto una vez:

```cmd
docker compose up -d postgres
docker compose exec postgres reindexdb -U mobi --all
docker compose exec postgres psql -U mobi -d postgres -c "ALTER DATABASE user_incidents REFRESH COLLATION VERSION" -c "ALTER DATABASE user_incidents_test REFRESH COLLATION VERSION" -c "ALTER DATABASE postgres REFRESH COLLATION VERSION" -c "ALTER DATABASE template1 REFRESH COLLATION VERSION"
npm run migration:run
```

**Decisiones pendientes.**

- **Integridad con la extension.** Si `stop_accessibility`, `equipment` o `pathway` tienen clave foranea real hacia `stop`, el reemplazo del paso 6 falla cuando una parada desaparece. Opciones: referencias logicas validadas en el paso 4, o claves diferibles con los huerfanos resueltos antes de activar.
- **Recarga entre procesos.** Con `APP_ROLE` `api` y `worker` en procesos separados, la activacion debe llegar a los dos (p. ej. `LISTEN/NOTIFY` de PostgreSQL o un evento por el outbox).
- **Cuando hacerlo.** La prueba de concepto del motor no lo necesita: OTP lee los zips fijados en `versions.json`. Es necesario cuando empiece la exportacion con accesibilidad (seccion 2) o la carga del Metro en network.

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

**Antes del motor (exclusiones fijas, sin costo extra en tiempo).** El compilador traduce `stop_accessibility` a `wheelchair_boarding`, la accesibilidad del tipo de vehiculo a `wheelchair_accessible` y `street_attribute_override` a etiquetas OSM. El modo silla de ruedas solo se activa si el perfil exige acceso sin escalones (`step_free_required`); para otros perfiles (p. ej. baston) seria demasiado estricto y las restricciones se aplican en el post-proceso.

Que hace el motor con el modo silla lo fija el `router-config` del servidor, no la solicitud (prueba T1). OTP ofrece dos comportamientos y un mismo parametro decide lo desconocido y lo no accesible ([pruebas T1 y T2](../poc/routing/README.md)):

- **Estricto** (por defecto en OTP): excluye lo no accesible **y lo desconocido**. Con los datos actuales (viajes del Metro sin `wheelchair_accessible`, paradas de alimentadoras desconocidas) una persona en silla no recibe transporte publico.
- **Con costos**: penaliza lo desconocido y lo no accesible, pero ofrece lo no accesible si no hay otra opcion.

Para cumplir "penalizar lo desconocido y nunca ofrecer lo no accesible" se usa **costos en el servidor y descarte de lo no accesible en el post-proceso** (asi quedo `infra/otp/config/router-config.piloto.json`; el descarte falta en journeys).

**La solicitud (adaptador de OTP en journeys).** Va siempre con coordenadas, no con ids de parada: con una parada no accesible como extremo, el modo estricto no devuelve nada. Del perfil, OTP recibe por solicitud:

| Campo de `accessibility_profile` | En la solicitud de OTP |
|---|---|
| `step_free_required` | `wheelchair.enabled` (solo si o no) |
| `mobility_aid` | `walk.speed` y `walk.reluctance` (tabla de valores por ayuda, por definir) |
| `max_transfers` | `transit.transfer.maximumTransfers` |
| `transfer_time_factor` | `transit.transfer.slack` (duracion base por el factor) |
| `max_slope_pct`, `max_walk_m` | No se pueden enviar: post-proceso |

La consulta pide tambien la accesibilidad de cada tramo (`trip.wheelchairAccessible`, `wheelchairBoarding`) y la elevacion de los tramos a pie, que el post-proceso necesita. Perfiles distintos en paralelo no se mezclan, asi que una instancia atiende a todos los usuarios en lo que va por solicitud.

**Dibujo del viaje planificado (decidido el 27 de diciembre de 2026):** sale de OTP (`legGeometry` de cada
tramo, solo entre donde la persona sube y baja), no de network. La consulta de journeys debe pedirlo.
Los GeoJSON de network quedan para mostrar rutas completas.

**Despues del motor (post-proceso en journeys):**

1. Pedir mas alternativas de las que se mostraran (p. ej. 8 a 10 para mostrar 3 a 5).
2. Reunir los IDs de paradas, rutas, trips y equipos de todas las alternativas y hacer una sola consulta por modulo: network (`stop_accessibility`, `equipment`, proveniencia, con cache en memoria porque solo cambia al activar una version), monitoring (alertas activas sobre esos IDs y predicciones) y users (perfil de accesibilidad, una vez).
3. Descartar las alternativas que violan una restriccion obligatoria: tramo no accesible (`trip.wheelchairAccessible` o parada `NOT_POSSIBLE`) si el perfil exige acceso sin escalones, equipo o parada con alerta activa, pendiente de algun tramo a pie por encima de `max_slope_pct` (calculada con la elevacion del tramo) o caminata por encima de `max_walk_m`. Incluye el itinerario solo a pie que el motor siempre agrega.
4. Reordenar las restantes por criterios de preferencia (confianza de los datos, ocupacion, incertidumbre de llegada) y calcular `accessibility_score`, `accessibility_confidence` y `rank`.
5. Si no queda ninguna: volver a consultar al motor excluyendo las rutas que usaban la parada (OTP no excluye paradas), o con una ventana de 60 min y 50 itinerarios si el motor no dio ninguna que cumpla los limites (en silla, solo si la persona lo pide: puede pasar de 10 s); si aun asi no hay resultados, mostrar las mas cercanas con advertencias explicitas. Nunca se presenta como accesible algo que no lo es.

**Regla: no se combinan tramos de itinerarios distintos.** Cada itinerario es una cadena coherente en lugar y tiempo; pegar tramos de alternativas distintas puede dejar transbordos imposibles (el siguiente vehiculo ya salio), tramos a pie sin calcular o cambios no accesibles dentro de una estacion. Cuando la primera parte de un itinerario sirve y la segunda no, se pide al motor una ruta nueva desde el punto de empalme, a la hora de llegada a ese punto y con las exclusiones necesarias, y se une a la primera parte. Es el mismo mecanismo del recalculo de un viaje activo (`ROUTE_RECALCULATED`): se conservan los tramos ya hechos y se planifica desde la posicion actual.

| Caso | Quien lo resuelve | Costo en tiempo |
|---|---|---|
| Parada o trip que se sabe no accesible | El motor la penaliza; el post-proceso la descarta (con costos el motor puede ofrecerla) | Bajo |
| Accesibilidad desconocida | El motor penaliza (con costos; en estricto la excluye); el post-proceso baja la confianza y avisa | Bajo |
| Parada o equipo con alerta activa | El post-proceso descarta; si no queda nada, segunda consulta con exclusiones | Bajo o una consulta extra |
| Transbordos maximos y tiempo de transbordo | El motor, por solicitud | Ninguno extra |
| Pendiente y caminata maximas personales | El post-proceso filtra | Bajo |
| Vehiculo concreto no accesible (`vehicle_accessibility` o alerta) | Durante el viaje, cuando monitoring conoce el vehiculo del trip: aviso al usuario | Bajo |
| Viaje activo afectado por una alerta nueva | journeys recibe `ALERT_ACTIVATED` por puerto desde el publicador de monitoring y recalcula ([eventos-kafka.md](eventos-kafka.md)) | Una consulta por viaje afectado |

**Por decidir** (propuesta en la [conclusion de la PoC](../poc/routing/CONCLUSION.md): una sola instancia y pendiente en el post-proceso):

- Pendiente maxima personal: post-proceso con una sola instancia o una instancia por rango de pendiente (0,9 a 1,7 GB cada una). MOTIS 2.11.4 no sirve para esto: solo usa la pendiente en bicicleta ([revision](../poc/routing/documentos/README.md)).
- Prefijo de ids: OTP devuelve `feed:id` (`metro:LA`); si network usa el mismo formato, journeys no traduce ids.

**Por validar en la prueba de concepto:**

- Tiempo del motor segun el numero de alternativas pedidas, tiempo del post-proceso y frecuencia de la segunda consulta. Meta propuesta: p95 del tiempo total de planificacion por debajo de 3 s.
- ~~Excluir paradas por solicitud y planificar con punto intermedio.~~ Probado el 2026-12-23 ([resultado](../poc/routing/resultados/via-exclusion.md)):
  - **Puntos intermedios: funcionan**, tambien en silla: subir o bajar en una parada, solo pasar por ella, varios en orden y una coordenada con tiempo de parada. OTP pone esa espera en la parada donde se sigue el viaje, no en el punto: la app debe explicarlo. Con dos puntos en silla la consulta tarda unos 6 s, frente a 1,6 s sin ellos.
  - **Excluir paradas: no se puede** en ninguna de las dos API (en Transmodel el campo existe, pero esta sin implementar y se ignora). Si se pueden excluir rutas y agencias, y viajes concretos solo en Transmodel.
  - **El descarte con segunda consulta (pasos 3 y 5) alcanza en 9 de cada 10 cierres simulados.** Limite: al cerrar una estacion se excluye la linea completa, aunque sirviera subir en la estacion vecina. Sin probar: marcar la parada como omitida con GTFS-RT, que la cerraria para todos los usuarios; no serviria para un ascensor danado, que solo afecta a algunos.
- ~~Que parametros de accesibilidad acepta OTP por solicitud y cuales son globales del servidor.~~ Respondido por T1 (tabla de arriba).

## 4. Fases posteriores

No entra en el piloto ni en las migraciones actuales.

- **Alternativas de itinerario guardadas.** En el piloto `journeys.itinerary` guarda todas las alternativas mostradas (con `rank` e `is_selected`) para medir el re-ranking. Despues se evaluara si basta con guardar la elegida, segun el volumen y la politica de retencion.
- **Productor de predicciones.** `monitoring.trip_update` y `stop_time_update` solo guardan lo que llega por `telemetry.trip-update`, y en el piloto probablemente nadie lo produce. Falta decidir si se construye un estimador simple como proceso aparte (retraso actual del vehiculo mas `segment_travel_time` de Refined), quien lo opera y donde corre.
- **Actualizacion del GTFS desde el panel administrativo.** El panel llamara a los mismos casos de uso de network del proceso de la seccion 1.
- **Calibracion de horarios con datos observados.** Un trabajo de datos compara `headway_observed` y `segment_travel_time` con lo planificado y deja candidatos en Refined. network los importa como propuestas (`calibration_proposal`: entidad y campo objetivo, valor actual y propuesto, muestras, confianza, estado `PROPOSED | APPROVED | REJECTED | APPLIED`), una persona las revisa en el panel y, al aplicarlas, network actualiza `frequency`, `stop_time` o `transfer` con un `data_provenance` de metodo `CALIBRATED_FROM_AVL`. Vive en network porque modifica datos de red; analytics solo lee.
  - Requisitos: confirmar la semantica de los CSV de telemetria, emparejar posiciones con `trip_id`, tener historial procesado en Trusted y Refined, y una pantalla de revision.
  - Ya queda preparado: el valor `CALIBRATED_FROM_AVL`, los identificadores `frequency_id` y `transfer_id`, y la telemetria completa en S3.
