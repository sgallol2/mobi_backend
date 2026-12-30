import { ProtoContracts } from '../../../../../shared/infrastructure/adapters/protobuf/proto-contracts';
import {
  SourceMode,
  VehiclePositionEvent,
  WheelchairAccessible,
} from '../../../domain/value-objects/vehicle-position-event.vo';

/** El mensaje no cumple el contrato EventEnvelope{VehiclePosition}: se registra y se salta. */
export class InvalidEventError extends Error {}

type Ts = { seconds?: string | number; nanos?: number } | undefined;

function toDate(ts: Ts): Date | null {
  if (!ts || ts.seconds === undefined) return null;
  return new Date(Number(ts.seconds) * 1000 + Math.floor((ts.nanos ?? 0) / 1e6));
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const nz = (s: string | undefined | null): string | null => (s === undefined || s === null || s === '' ? null : s);

/** Largo de las columnas de vehicle_state. Un valor mas largo haria fallar el lote completo en cada reentrega. */
const MAX_LENGTH = {
  vehicleKey: 128, sourceId: 64, sourceVehicleId: 64, label: 64, licensePlate: 64, routeId: 64, tripId: 128,
  startDate: 8, startTime: 8, gtfsVersion: 64,
} as const;

function assertStorable(ev: VehiclePositionEvent): void {
  for (const [field, max] of Object.entries(MAX_LENGTH)) {
    const value = ev[field as keyof typeof MAX_LENGTH];
    if (value && value.length > max) {
      throw new InvalidEventError(`El evento ${ev.eventId} trae ${field} de mas de ${max} caracteres`);
    }
    // PostgreSQL no admite el caracter NUL en texto.
    if (value?.includes('\0')) throw new InvalidEventError(`El evento ${ev.eventId} trae ${field} con un caracter NUL`);
  }
}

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
  const event: VehiclePositionEvent = {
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
  assertStorable(event);
  return event;
}
