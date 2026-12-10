import { VehicleState } from '../../domain/entities/vehicle-state.entity';

/** Lo que la API muestra del estado de un vehiculo (sin trazas internas como last_event_id). */
export class VehicleStateResponseDto {
  vehicleKey: string;
  label: string | null;
  wheelchairAccessible: VehicleState['wheelchairAccessible'];
  routeId: string | null;
  directionId: number | null;
  tripId: string | null;
  tripStartDate: string | null;
  tripStartTime: string | null;
  matchStatus: VehicleState['matchStatus'];
  matchConfidence: number;
  shapeDistanceM: number | null;
  lat: number;
  lon: number;
  speedMps: number | null;
  eventTs: Date;
  lastSeenAt: Date;
  freshnessStatus: VehicleState['freshnessStatus'];
  sourceMode: VehicleState['sourceMode'];
  qualityFlags: string[];
  gtfsVersion: string | null;

  static from(s: VehicleState): VehicleStateResponseDto {
    return {
      vehicleKey: s.vehicleKey,
      label: s.label,
      wheelchairAccessible: s.wheelchairAccessible,
      routeId: s.routeId,
      directionId: s.directionId,
      tripId: s.tripId,
      tripStartDate: s.tripStartDate,
      tripStartTime: s.tripStartTime,
      matchStatus: s.matchStatus,
      matchConfidence: s.matchConfidence,
      shapeDistanceM: s.shapeDistanceM,
      lat: s.lat,
      lon: s.lon,
      speedMps: s.speedMps,
      eventTs: s.eventTs,
      lastSeenAt: s.lastSeenAt,
      freshnessStatus: s.freshnessStatus,
      sourceMode: s.sourceMode,
      qualityFlags: s.qualityFlags,
      gtfsVersion: s.gtfsVersion,
    };
  }
}
