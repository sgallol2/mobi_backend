import { existsSync } from 'fs';
import { isAbsolute, join, resolve } from 'path';
import * as protobuf from 'protobufjs';
import { SourceMode, VehiclePositionEvent, VehicleState, WheelchairAccessible } from './monitoring.types';

/**
 * Contratos publicados (libs/contracts/proto) cargados en tiempo de ejecucion con protobufjs:
 * el mismo .proto que usa la ingesta en Python, sin codigo generado que mantener sincronizado.
 */
export class ProtoContracts {
  readonly envelope: protobuf.Type;
  readonly feedMessage: protobuf.Type;

  constructor(protoDir: string) {
    const dir = resolve(protoDir);
    const root = new protobuf.Root();
    // Imports relativos a la carpeta de contratos; google/protobuf/* los resuelve protobufjs.
    root.resolvePath = (_origin, target) =>
      isAbsolute(target) || target.startsWith('google/protobuf/') ? target : join(dir, target);
    const entry = join(dir, 'mobi/events/v1/envelope.proto');
    if (!existsSync(entry)) throw new Error(`No se encuentra el contrato ${entry}`);
    root.loadSync(entry, { keepCase: false });
    root.resolveAll();
    this.envelope = root.lookupType('mobi.events.v1.EventEnvelope');
    this.feedMessage = root.lookupType('transit_realtime.FeedMessage');
  }
}

export class InvalidEventError extends Error {}

type Ts = { seconds?: string | number; nanos?: number } | undefined;

function toDate(ts: Ts): Date | null {
  if (!ts || ts.seconds === undefined) return null;
  return new Date(Number(ts.seconds) * 1000 + Math.floor((ts.nanos ?? 0) / 1e6));
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const nz = (s: string | undefined | null): string | null => (s === undefined || s === null || s === '' ? null : s);

/** EventEnvelope (bytes) -> VehiclePositionEvent. Lanza InvalidEventError si no cumple el contrato. */
export function decodeVehiclePosition(contracts: ProtoContracts, bytes: Uint8Array, topic: string): VehiclePositionEvent {
  let o: any;
  try {
    const msg = contracts.envelope.decode(bytes);
    o = contracts.envelope.toObject(msg, { longs: String, enums: String, defaults: false, oneofs: true });
  } catch (e) {
    throw new InvalidEventError(`Mensaje protobuf invalido: ${(e as Error).message}`);
  }
  const vp = o.vehiclePosition;
  if (!o.eventId) throw new InvalidEventError('Falta event_id');
  // processed_event.event_id es uuid: un id invalido haria fallar el lote completo en cada reentrega.
  if (!UUID.test(o.eventId)) throw new InvalidEventError(`event_id no es un UUID: ${o.eventId}`);
  if (!vp) throw new InvalidEventError(`El evento ${o.eventId} no trae vehicle_position`);
  const vehicleKey: string | undefined = vp.vehicle?.id;
  if (!vehicleKey) throw new InvalidEventError(`El evento ${o.eventId} no trae vehicle.id`);
  if (!vp.position || vp.position.latitude === undefined || vp.position.longitude === undefined) {
    throw new InvalidEventError(`El evento ${o.eventId} no trae posicion`);
  }
  const eventTs =
    toDate(o.eventTs) ?? (vp.timestamp !== undefined ? new Date(Number(vp.timestamp) * 1000) : null);
  if (!eventTs) throw new InvalidEventError(`El evento ${o.eventId} no trae instante`);

  const ing = o.ingestion ?? {};
  const sourceId: string = ing.sourceId || vehicleKey.split(':')[0];
  const prefix = `${sourceId}:`;
  return {
    eventId: o.eventId,
    topic,
    eventTs,
    vehicleKey,
    sourceId,
    sourceVehicleId: vehicleKey.startsWith(prefix) ? vehicleKey.slice(prefix.length) : vehicleKey,
    sourceMode: (ing.sourceMode ?? 'UNSPECIFIED').replace('SOURCE_MODE_', '') as SourceMode,
    ingestTs: toDate(ing.ingestTs),
    gtfsVersion: nz(ing.gtfsVersion),
    label: nz(vp.vehicle.label),
    licensePlate: nz(vp.vehicle.licensePlate),
    wheelchairAccessible: (vp.vehicle.wheelchairAccessible ?? 'NO_VALUE') as WheelchairAccessible,
    routeId: nz(vp.trip?.routeId),
    tripId: nz(vp.trip?.tripId),
    directionId: vp.trip?.directionId ?? null,
    startDate: nz(vp.trip?.startDate),
    startTime: nz(vp.trip?.startTime),
    lat: vp.position.latitude,
    lon: vp.position.longitude,
    bearing: vp.position.bearing ?? null,
    speedMps: vp.position.speed ?? null,
    qualityFlags: ing.qualityFlags ?? [],
  };
}

// --- Feed GTFS-Realtime -----------------------------------------------------------------------

/**
 * Arma un FeedMessage GTFS-Realtime (FULL_DATASET) con la ultima posicion de cada vehiculo.
 * Es el feed que consumiria el motor de planificacion (seccion 3.3).
 */
export function buildVehiclePositionsFeed(states: VehicleState[], now: Date): Record<string, unknown> {
  return {
    header: {
      gtfsRealtimeVersion: '2.0',
      incrementality: 'FULL_DATASET',
      timestamp: Math.floor(now.getTime() / 1000),
    },
    entity: states.map((s) => ({
      id: s.vehicleKey,
      vehicle: {
        trip: s.routeId
          ? {
              routeId: s.routeId,
              ...(s.tripId ? { tripId: s.tripId } : {}),
              ...(s.directionId !== null ? { directionId: s.directionId } : {}),
              ...(s.tripStartDate ? { startDate: s.tripStartDate } : {}),
              ...(s.tripStartTime ? { startTime: s.tripStartTime } : {}),
              scheduleRelationship: 'SCHEDULED',
            }
          : undefined,
        vehicle: {
          id: s.vehicleKey,
          ...(s.label ? { label: s.label } : {}),
          wheelchairAccessible: s.wheelchairAccessible,
        },
        position: {
          latitude: s.lat,
          longitude: s.lon,
          ...(s.bearing !== null ? { bearing: s.bearing } : {}),
          ...(s.speedMps !== null ? { speed: s.speedMps } : {}),
        },
        timestamp: Math.floor(s.eventTs.getTime() / 1000),
      },
    })),
  };
}

export function encodeFeed(contracts: ProtoContracts, feed: Record<string, unknown>): Uint8Array {
  const err = contracts.feedMessage.verify(contracts.feedMessage.fromObject(feed));
  if (err) throw new Error(`FeedMessage invalido: ${err}`);
  return contracts.feedMessage.encode(contracts.feedMessage.fromObject(feed)).finish();
}
