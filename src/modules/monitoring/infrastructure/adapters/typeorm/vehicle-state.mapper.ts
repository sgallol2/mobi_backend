import { VehicleState } from '../../../domain/entities/vehicle-state.entity';
import { VehicleStateOrmEntity } from './vehicle-state.orm-entity';

/** Columnas de vehicle_state en el orden de toUpsertParams. */
export const VEHICLE_STATE_COLUMNS = [
  'vehicle_key', 'source_id', 'source_vehicle_id', 'vehicle_id', 'label', 'wheelchair_accessible',
  'route_id', 'direction_id', 'trip_id', 'trip_start_date', 'trip_start_time', 'match_status',
  'match_confidence', 'shape_distance_m', 'lat', 'lon', 'bearing', 'speed_mps', 'event_ts',
  'ingest_ts', 'last_seen_at', 'freshness_status', 'source_mode', 'quality_flags', 'last_event_id',
  'gtfs_version',
] as const;

export function toUpsertParams(s: VehicleState): unknown[] {
  return [
    s.vehicleKey, s.sourceId, s.sourceVehicleId, s.vehicleId, s.label, s.wheelchairAccessible,
    s.routeId, s.directionId, s.tripId, s.tripStartDate, s.tripStartTime, s.matchStatus,
    s.matchConfidence, s.shapeDistanceM, s.lat, s.lon, s.bearing, s.speedMps, s.eventTs,
    s.ingestTs, s.lastSeenAt, s.freshnessStatus, s.sourceMode, s.qualityFlags, s.lastEventId,
    s.gtfsVersion,
  ];
}

export function toVehicleState(e: VehicleStateOrmEntity): VehicleState {
  return {
    vehicleKey: e.vehicleKey,
    sourceId: e.sourceId,
    sourceVehicleId: e.sourceVehicleId,
    vehicleId: e.vehicleId,
    label: e.label,
    wheelchairAccessible: e.wheelchairAccessible as VehicleState['wheelchairAccessible'],
    routeId: e.routeId,
    directionId: e.directionId,
    tripId: e.tripId,
    tripStartDate: e.tripStartDate,
    tripStartTime: e.tripStartTime,
    matchStatus: e.matchStatus as VehicleState['matchStatus'],
    matchConfidence: e.matchConfidence,
    shapeDistanceM: e.shapeDistanceM,
    lat: e.lat,
    lon: e.lon,
    bearing: e.bearing,
    speedMps: e.speedMps,
    eventTs: e.eventTs,
    ingestTs: e.ingestTs,
    lastSeenAt: e.lastSeenAt,
    freshnessStatus: e.freshnessStatus as VehicleState['freshnessStatus'],
    sourceMode: e.sourceMode as VehicleState['sourceMode'],
    qualityFlags: e.qualityFlags ?? [],
    lastEventId: e.lastEventId,
    gtfsVersion: e.gtfsVersion,
  };
}
