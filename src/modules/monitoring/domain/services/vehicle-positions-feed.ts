import { VehicleState } from '../entities/vehicle-state.entity';

/** FeedMessage de GTFS-Realtime como objeto plano (nombres de campo en camelCase). */
export type GtfsRealtimeFeed = Record<string, unknown>;

/**
 * Arma un FeedMessage GTFS-Realtime (FULL_DATASET) con la ultima posicion de cada vehiculo.
 * Es el feed que consumiria el motor de planificacion (seccion 3.3).
 */
export function buildVehiclePositionsFeed(states: VehicleState[], now: Date): GtfsRealtimeFeed {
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
