# Monitoreo del Transporte (`monitoring`)

Paso 6 del flujo de ingesta 6.3: consume `telemetry.vehicle-position` y mantiene en PostgreSQL
el estado operacional mas reciente de cada vehiculo (seccion 3.3). Modulo hexagonal del monolito
(ver `docs/architecture.md`) con esquema propio (`transport_monitoring`, nombre historico que se
conserva junto con el consumer group `transport-monitoring`).

```
Kafka telemetry.vehicle-position ──► VehiclePositionConsumer (lotes por particion)
   EventEnvelope{VehiclePosition}        │ decodifica con libs/contracts/proto
                                         ▼
                         ProcessVehiclePositionsUseCase ◄── NetworkCatalogPort ◄── modulo network
                           valida coordenadas, empareja con el GTFS, calcula frescura
                                         ▼
                         PostgreSQL transport_monitoring
                           processed_event (idempotencia) + vehicle_state (1 fila por vehiculo)
                                         ▼
GET /monitoring/vehicles                  GET /monitoring/gtfs-rt/vehicle-positions
(admin, reviewer)                         (publico, FeedMessage GTFS-RT)
```

| Capa | Archivos |
|---|---|
| `domain/` | `entities/vehicle-state.entity.ts` (construccion del estado, frescura al leer, politica del feed), `value-objects/` (evento, emparejamiento, frescura, banderas, vista de la red), `services/network-match.ts` y `services/vehicle-positions-feed.ts` |
| `application/` | `use-cases/` (`process-vehicle-positions`, `list-vehicle-states`, `get-vehicle-state`, `get-vehicle-positions-feed`, `purge-processed-events`), `ports/` (`vehicle-state.repository`, `network-catalog.port`, `feed-encoder.port`), `monitoring-settings.token.ts` |
| `infrastructure/adapters/` | `typeorm/` (tablas, SQL de deduplicacion y orden), `kafka/` (consumidor), `scheduler/` (purga diaria), `protobuf/` (decodificador del envelope, codificador GTFS-RT), `network/` (adaptador hacia el modulo network) |
| `presentation/` | `monitoring.controller.ts`, `dto/` |

El dominio no depende de NestJS ni de la base, y los casos de uso dependen de puertos
(`VEHICLE_STATE_REPOSITORY`, `NETWORK_CATALOG`, `FEED_ENCODER`): asi se prueban sin infraestructura.

## Reglas

- **Idempotencia**: cada `event_id` se registra en `processed_event` en la misma transaccion que
  actualiza el estado. Una reentrega de Kafka o un reintento de la ingesta no se aplica dos veces.
- **Fuera de orden**: el upsert solo escribe si `event_ts` es posterior al guardado
  (`WHERE vehicle_state.event_ts < EXCLUDED.event_ts`). Un evento viejo queda registrado y no
  sobrescribe.
- **Offsets**: se confirman despues de guardar el lote. Si la base falla, el lote se reentrega.
  Un mensaje que no cumple el contrato, o trae un texto que no cabe en su columna, se registra en
  el log y se salta.
- **Instantes futuros**: una posicion mas de 5 minutos por delante del reloj se rechaza; si se
  guardara, las reales se descartarian por viejas hasta esa fecha.
- **Purga**: `processed_event` conserva 7 dias (Kafka retiene 72 h en AWS).
  `ProcessedEventPurgeScheduler` la purga al arrancar y cada dia, con `APP_ROLE=all` o `worker`.
- **Emparejamiento con el GTFS** (`match_status`):

  | Estado | Cuando | `trip_id` |
  |---|---|---|
  | `MATCHED` | Ruta y viaje existen y la posicion esta a menos de `MONITORING_SHAPE_TOLERANCE_M` (50 m) del trazado | Si |
  | `ROUTE_ONLY` | La ruta existe pero el viaje no (`TRIP_NOT_IN_GTFS`) o el bus esta fuera del trazado (`OFF_SHAPE`) | No |
  | `UNMATCHED` | Sin ruta o ruta fuera del GTFS (`ROUTE_NOT_IN_GTFS`) | No |

  `match_confidence` es una heuristica provisional (1 sobre el trazado, baja con la distancia).
  `shape_distance_m` guarda la distancia al trazado oficial.
- **Frescura**: se recalcula al consultar desde `last_seen_at` (instante de la ultima posicion
  aceptada): `FRESH` hasta 180 s, `STALE` hasta 900 s, despues `OFFLINE`. Calibrado con la
  telemetria de la Secretaria (un ping cada 71 s en mediana).
- **Feed GTFS-RT**: incluye los vehiculos con ruta del GTFS que no estan `OFFLINE`. Para viajes por
  frecuencias informa `trip_id`, `start_date` y `start_time` (salida del despacho).

## Catalogo de la red

Lo provee el modulo `network` (Gestion de la Red) desde la base. Monitoreo no conoce su modelo: declara el puerto
`NetworkCatalogPort` y `NetworkModuleCatalogAdapter` llama a `GetRouteLinesUseCase` y `ListActiveFeedsUseCase`. Si Red
pasa a gRPC o a una cache, solo cambia ese adaptador.

- **Solo las rutas con telemetria**: cada ruta se pide la primera vez que llega un evento suyo y queda en memoria. No hay que
  configurar cuales son.
- **Version nueva**: cada minuto, como maximo, revisa las versiones vigentes y descarta las rutas del feed que cambio; se
  vuelven a pedir con su siguiente evento. No hace falta reiniciar.
- **Emparejamiento por trazado**: sin viaje conocido, compara la posicion una vez con cada trazado de la ruta, no con cada
  viaje. En la linea 1 de Metroplus (2.006 viajes, 2 trazados) paso de 15 ms a 0,02 ms por posicion, con el mismo resultado.

## Configuracion

Ver `.env.example`. Sin `KAFKA_BROKERS` el consumidor no arranca y el resto del backend funciona
igual. Con `APP_ROLE=api` tampoco: el consumidor corre solo en los roles `all` y `worker`
(ver `docs/architecture.md`, "Roles del proceso"). Sin ningun GTFS cargado en la base
(`npm run network:gtfs`, ver `src/modules/network/README.md`) todas las posiciones quedan `UNMATCHED` con
`NETWORK_UNAVAILABLE`. Los umbrales `MONITORING_*` se validan al arrancar.

## Pruebas

```cmd
npx jest src/modules/monitoring src/modules/network
```

- `domain/services/network-match.spec.ts`, `domain/value-objects/freshness.vo.spec.ts`: emparejamiento y frescura.
- `infrastructure/adapters/network/network-module-catalog.adapter.spec.ts`: carga de rutas y cambio de version.
- `application/use-cases/monitoring.use-cases.spec.ts`: idempotencia, fuera de orden,
  reintento tras fallo de la base, red no disponible, consultas y feed.
- `infrastructure/adapters/protobuf/vehicle-position.contract.spec.ts`: **prueba de contrato con la
  ingesta**. Decodifica los mensajes que produce el codificador de Python (`libs/contracts/fixtures`),
  verifica que los 39 paraderos oficiales queden `MATCHED` contra el GTFS de la 041 (leido de
  sus archivos) y que el feed GTFS-RT se pueda volver a leer.

## Prueba de punta a punta con Docker

```cmd
npm run docker:full
rem Tras 1-2 minutos (primer tick del replay y su paso por el normalizador):
curl localhost:3000/monitoring/gtfs-rt/vehicle-positions.json
docker compose exec postgres psql -U mobi -d user_incidents -c "select match_status, count(*) from transport_monitoring.vehicle_state group by 1"
```

La seccion siguiente es la variante manual (backend en el host y Kafka aparte).

## Prueba de punta a punta (local)

Postgres del `docker-compose.yml` del backend y un Kafka de un nodo (KRaft) aparte:

```cmd
docker compose up -d
docker run -d --name mobi-kafka -p 9092:9092 apache/kafka:3.9.1
docker exec mobi-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --create --topic telemetry.vehicle-position --partitions 3
rem Con DATABASE_URL y KAFKA_BROKERS en .env (ver .env.example)
npm run migration:run
rem Cargar las alimentadoras: ver "Cargar la red" en src/modules/network/README.md
npm run build
npm run start:prod
rem En otra terminal: replay real de la 041 hacia Kafka (ventana que termine "ahora"). Con
rem --normalizador, el replay y el normalizador corren en el mismo proceso y solo se publica en
rem telemetry.vehicle-position (y telemetry.raw.rejected si hay rechazos).
set KAFKA_BOOTSTRAP=localhost:9092
ingestion\.venv\Scripts\python -m ingestion simular --config ingestion\config\replay_041.local.json ^
  --normalizador ingestion\config\normalizador.local.json ^
  --desde 2026-12-09T13:45:00-05:00 --hasta 2026-12-09T14:16:00-05:00 --salida kafka
curl localhost:3000/monitoring/gtfs-rt/vehicle-positions.json
```

Resultado del 9 de diciembre de 2026 (replay del 19 de marzo, 13:45-14:16):

| Verificacion | Resultado |
|---|---|
| Publicacion y consumo | 875 eventos en 3 particiones; lag 0; 875 filas en `processed_event` |
| Estado de la 041 (21 buses) | 9 `MATCHED` (5.6 m del trazado en promedio, max 13.9 m) y 12 `ROUTE_ONLY` con `OFF_SHAPE` (320 m en promedio): el desvio de la operacion frente al KML queda visible |
| Otras rutas | 56 vehiculos `UNMATCHED` (no estan en el GTFS) |
| Feed GTFS-RT | 15 vehiculos (los demas ya `OFFLINE`); lo lee sin errores `gtfs-realtime-bindings` |
| Reintento de la ingesta (mismo tramo otra vez) | 875 duplicados descartados; `processed_event` sigue en 875 |
| Evento nuevo pero mas viejo que el estado | Se registra y no cambia `vehicle_state` |
| Mensaje que no es protobuf | Se registra en el log y se salta; la particion sigue avanzando |
| `GET /monitoring/vehicles` sin token | 401 |

Notas: kafkajs emite `TimeoutNegativeWarning` con Node 24 (inofensivo, problema conocido de la
libreria) y un `group coordinator is not available` la primera vez que arranca un broker nuevo.
Las coordenadas viajan como `float` de 32 bits en GTFS-RT (precision ~1 m).

## Fuera de alcance por ahora

Alertas (`active_alert`, `incident.report`), `trip_update`, outbox y
`monitoring.operational-event`, homologacion de `vehicle_id` con la flota de Red y el consumidor historico a S3/Parquet.

## Cambios al diagrama (por confirmar con el equipo)

`vehicle_state` agrega `label`, `wheelchair_accessible`, `trip_start_date`, `trip_start_time` y
`shape_distance_m`. `quality_flags` es `text[]`.
