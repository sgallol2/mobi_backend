import { VehicleState } from '../../domain/vehicle-state';
import { ProtoContracts } from './proto-contracts';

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
