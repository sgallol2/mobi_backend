# Monitoreo del Transporte (`transport-monitoring`)

Paso 6 del flujo de ingesta 6.3: consume `telemetry.vehicle-position` y mantiene en PostgreSQL
el estado operacional mas reciente de cada vehiculo (seccion 3.3). Modulo del monolito NestJS
con la misma estructura plana que los demas modulos y esquema propio (`transport_monitoring`).

```
Kafka telemetry.vehicle-position ──► VehiclePositionConsumer (lotes por particion)
   EventEnvelope{VehiclePosition}        │ decodifica con libs/contracts/proto
                                         ▼
                         ProcessVehiclePositionsService
                           valida coordenadas, empareja con el GTFS, calcula frescura
                                         ▼
                         PostgreSQL transport_monitoring
                           processed_event (idempotencia) + vehicle_state (1 fila por vehiculo)
                                         ▼
GET /monitoring/vehicles                  GET /monitoring/gtfs-rt/vehicle-positions
(admin, reviewer)                         (publico, FeedMessage GTFS-RT)
```

| Archivo | Contenido |
|---|---|
| `transport-monitoring.module.ts` | Registro del modulo y configuracion (variables de entorno) |
| `monitoring.controller.ts`, `dto/` | Endpoints HTTP |
| `vehicle-positions.service.ts` | Aplica lotes de posiciones y responde consultas |
| `vehicle-position.consumer.ts` | Consumidor Kafka |
| `vehicle-state.entity.ts`, `vehicle-state.repository.ts` | Tablas y SQL (deduplicacion y proteccion de orden) |
| `network-match.ts` | Reglas puras: distancia al trazado, emparejamiento con el GTFS, frescura |
| `gtfs-catalog.ts` | Lee el GTFS de disco (reemplazable por el servicio de Red) |
| `proto-contracts.ts` | Decodifica `EventEnvelope` y arma el feed GTFS-RT |
| `monitoring.types.ts` | Tipos e interfaces del modulo |

Las reglas de `network-match.ts` no dependen de NestJS ni de la base, y el servicio depende de
interfaces (`VehicleStateStore`, `NetworkReference`): asi se prueban sin infraestructura.

## Reglas

- **Idempotencia**: cada `event_id` se registra en `processed_event` en la misma transaccion que
  actualiza el estado. Una reentrega de Kafka o un reintento de la ingesta no se aplica dos veces.
- **Fuera de orden**: el upsert solo escribe si `event_ts` es posterior al guardado
  (`WHERE vehicle_state.event_ts < EXCLUDED.event_ts`). Un evento viejo queda registrado y no
  sobrescribe.
- **Offsets**: se confirman despues de guardar el lote. Si la base falla, el lote se reentrega.
  Un mensaje que no cumple el contrato se registra en el log y se salta.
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

## Catalogo de la red (provisional)

Gestion de la Red aun no existe. El puerto `NetworkReference` lo implementa
`GtfsDirectoryReference`, que lee el GTFS descomprimido de `MONITORING_GTFS_DIR` (el que genera
`ingestion/tools/gtfs_041`). Cuando exista el servicio de Red se reemplaza por gRPC o una cache
sin tocar el caso de uso.

## Configuracion

Ver `.env.example`. Sin `KAFKA_BROKERS` el consumidor no arranca y el resto del backend funciona
igual. Sin `MONITORING_GTFS_DIR` todas las posiciones quedan `UNMATCHED`.

## Pruebas

```cmd
npx jest src/modules/transport-monitoring
```

- `network-match.spec.ts`: distancia al trazado, emparejamiento, frescura.
- `vehicle-positions.service.spec.ts`: idempotencia, fuera de orden,
  reintento tras fallo de la base, feed.
- `proto-contracts.spec.ts`: **prueba de contrato con la ingesta**. Decodifica
  los mensajes que produce el codificador de Python (`libs/contracts/fixtures`), verifica que los
  39 paraderos oficiales queden `MATCHED` contra el GTFS de la 041 y que el feed GTFS-RT se
  pueda volver a leer.

## Prueba de punta a punta (local)

Postgres del `docker-compose.yml` del backend y un Kafka de un nodo (KRaft) aparte:

```cmd
docker compose up -d
docker run -d --name mobi-kafka -p 9092:9092 apache/kafka:3.9.1
docker exec mobi-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --create --topic telemetry.vehicle-position --partitions 3
rem Con DATABASE_URL, KAFKA_BROKERS y MONITORING_GTFS_DIR en .env (ver .env.example)
npm run migration:run
npm run build
npm run start:prod
rem En otra terminal: replay real de la 041 hacia Kafka (ventana que termine "ahora")
set KAFKA_BOOTSTRAP=localhost:9092
ingestion\.venv\Scripts\python -m ingestion simular --config ingestion\config\replay_041.local.json ^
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
`monitoring.operational-event`, homologacion de `vehicle_id` con la flota de Red, purga de
`processed_event` y el consumidor historico a S3/Parquet.

## Cambios al diagrama (por confirmar con el equipo)

`vehicle_state` agrega `label`, `wheelchair_accessible`, `trip_start_date`, `trip_start_time` y
`shape_distance_m`. `quality_flags` es `text[]`.
