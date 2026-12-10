export type SourceMode = 'LIVE' | 'REPLAY' | 'SIMULATED' | 'UNSPECIFIED';
export type WheelchairAccessible = 'NO_VALUE' | 'UNKNOWN' | 'WHEELCHAIR_ACCESSIBLE' | 'WHEELCHAIR_INACCESSIBLE';

/** Una posicion reportada por la telemetria (EventEnvelope{VehiclePosition} ya decodificado). */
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
