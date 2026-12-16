# Contratos (lenguaje publicado)

Esquemas compartidos entre servicios. Ningun servicio comparte sus entidades internas: solo
estos contratos (seccion 4 de la propuesta de arquitectura).

| Archivo | Contenido |
|---|---|
| `proto/mobi/events/v1/envelope.proto` | `EventEnvelope`, `IngestionInfo`, `SourceMode`, `PassengerCounts` |
| `proto/mobi/events/v1/raw.proto` | `RawTelemetry`, `ReceiverType`: sobre de `telemetry.raw` y `telemetry.raw.rejected`. Solo lo usa la ingesta (receptores y normalizador) |
| `proto/gtfs-realtime.proto` | Especificacion oficial GTFS Realtime (`transit_realtime`), copiada de `google/transit` (`gtfs-realtime/proto/gtfs-realtime.proto`, licencia Apache 2.0). |

Reglas:

- Solo cambios compatibles: no reutilizar numeros de campo ni cambiar tipos; agregar campos
  con numeros nuevos. Un cambio de semantica sube `schema_version`.
- `IngestionInfo` campos 7-11 son una extension propuesta por la prueba de concepto de
  ingesta (trazabilidad y calidad); estan por confirmar con el equipo.

Generacion de codigo:

- Python (ingesta): `ingestion/scripts/gen_proto.py`. Si falta `gtfs-realtime.proto`, usa
  temporalmente el descriptor del paquete `gtfs-realtime-bindings` y lo advierte.
- TypeScript (Monitoreo): sin codigo generado. `src/modules/monitoring` carga estos
  `.proto` en tiempo de ejecucion con `protobufjs` (`CONTRACTS_PROTO_DIR`).

## Fixtures de contrato

`fixtures/*.bin` son `EventEnvelope{VehiclePosition}` producidos por el codificador real de la
ingesta (`ingestion/scripts/gen_contract_fixture.py`); el `.json` de al lado es su version
legible. La prueba `proto-contracts.spec.ts` de Monitoreo los decodifica: si un lado cambia el contrato
de forma incompatible, falla. Regenerarlos despues de cambiar el codificador o los `.proto`.
