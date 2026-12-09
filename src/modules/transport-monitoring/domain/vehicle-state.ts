/**
 * Modelo del estado operacional de un vehiculo (tabla transport_monitoring.vehicle_state).
 * Una fila por vehiculo: la ultima posicion aceptada.
 */

export type MatchStatus = 'MATCHED' | 'ROUTE_ONLY' | 'UNMATCHED';
export type FreshnessStatus = 'FRESH' | 'STALE' | 'OFFLINE';
export type SourceMode = 'LIVE' | 'REPLAY' | 'SIMULATED' | 'UNSPECIFIED';
export type WheelchairAccessible = 'NO_VALUE' | 'UNKNOWN' | 'WHEELCHAIR_ACCESSIBLE' | 'WHEELCHAIR_INACCESSIBLE';

/** Lo que Monitoreo necesita de un EventEnvelope{VehiclePosition}, ya decodificado. */
export interface VehiclePositionEvent {
  eventId: string;
  topic: string;
  eventTs: Date;
  vehicleKey: string;
  sourceId: string;
  sourceVehicleId: string;
  sourceMode: SourceMode;
  ingestTs: Date | null;
  gtfsVersion: string | null;
  label: string | null;
  licensePlate: string | null;
  wheelchairAccessible: WheelchairAccessible;
  routeId: string | null;
  tripId: string | null;
  directionId: number | null;
  startDate: string | null;
  startTime: string | null;
  lat: number;
  lon: number;
  bearing: number | null;
  speedMps: number | null;
  qualityFlags: string[];
}

export interface VehicleState {
  vehicleKey: string;
  sourceId: string;
  sourceVehicleId: string;
  vehicleId: string | null;
  label: string | null;
  wheelchairAccessible: WheelchairAccessible;
  routeId: string | null;
  directionId: number | null;
  tripId: string | null;
  tripStartDate: string | null;
  tripStartTime: string | null;
  matchStatus: MatchStatus;
  matchConfidence: number;
  shapeDistanceM: number | null;
  lat: number;
  lon: number;
  bearing: number | null;
  speedMps: number | null;
  eventTs: Date;
  ingestTs: Date | null;
  lastSeenAt: Date;
  freshnessStatus: FreshnessStatus;
  sourceMode: SourceMode;
  qualityFlags: string[];
  lastEventId: string;
  gtfsVersion: string | null;
}

/** Banderas que agrega Monitoreo (las de la ingesta llegan en ingestion.quality_flags). */
export const MonitoringFlag = {
  OFF_SHAPE: 'OFF_SHAPE',
  TRIP_NOT_IN_GTFS: 'TRIP_NOT_IN_GTFS',
  ROUTE_NOT_IN_GTFS: 'ROUTE_NOT_IN_GTFS',
  INVALID_COORD: 'INVALID_COORD',
  NETWORK_UNAVAILABLE: 'NETWORK_UNAVAILABLE',
} as const;
