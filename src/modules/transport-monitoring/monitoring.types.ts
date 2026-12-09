/**
 * Tipos del modulo y sus interfaces hacia afuera (persistencia y catalogo de la red).
 * Estado operacional: una fila por vehiculo en transport_monitoring.vehicle_state.
 */

export type MatchStatus = 'MATCHED' | 'ROUTE_ONLY' | 'UNMATCHED';
export type FreshnessStatus = 'FRESH' | 'STALE' | 'OFFLINE';
export type SourceMode = 'LIVE' | 'REPLAY' | 'SIMULATED' | 'UNSPECIFIED';
export type WheelchairAccessible = 'NO_VALUE' | 'UNKNOWN' | 'WHEELCHAIR_ACCESSIBLE' | 'WHEELCHAIR_INACCESSIBLE';
export type LatLon = readonly [lat: number, lon: number];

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
  NETWORK_UNAVAILABLE: 'NETWORK_UNAVAILABLE',
} as const;

export interface MonitoringSettings {
  /** Distancia maxima (m) al trazado para considerar que el bus va sobre el. */
  shapeToleranceM: number;
  /** Hasta cuantos segundos sin reportar sigue FRESH. */
  freshS: number;
  /** Hasta cuantos segundos es STALE; despues, OFFLINE. */
  staleS: number;
}

/** Vista minima del GTFS estatico que necesita el emparejamiento (la provee Gestion de la Red). */
export interface NetworkCatalog {
  readonly version: string;
  hasRoute(routeId: string): boolean;
  /** route_id del viaje, o null si el viaje no existe. */
  routeOfTrip(tripId: string): string | null;
  /** Trazado del viaje (shapes.txt), o null si no tiene. */
  shapeOfTrip(tripId: string): readonly LatLon[] | null;
  /** Viajes de la ruta, para buscar el trazado mas cercano si el evento no trae viaje. */
  tripsOfRoute(routeId: string): readonly string[];
}

/** Acceso a Gestion de la Red. Hoy: GTFS en disco (gtfs-catalog.ts); despues: gRPC o cache. */
export interface NetworkReference {
  current(): NetworkCatalog | null;
}

export interface BatchOutcome {
  /** Eventos nuevos que actualizaron vehicle_state. */
  applied: number;
  /** event_id ya procesados (reentregas de Kafka o reintentos de la ingesta). */
  duplicates: number;
  /** Eventos nuevos pero mas viejos que el estado guardado: se registran y no sobrescriben. */
  stale: number;
}

export interface StateUpdate {
  event: Pick<VehiclePositionEvent, 'eventId' | 'topic'>;
  state: VehicleState;
}

/** Persistencia del estado. applyBatch debe ser atomico. */
export interface VehicleStateStore {
  /**
   * Por cada actualizacion: registra event_id en processed_event; si es nuevo, guarda el estado
   * solo si event_ts es posterior al guardado para ese vehiculo.
   */
  applyBatch(updates: StateUpdate[]): Promise<BatchOutcome>;
  list(filter: { routeId?: string; matchStatus?: string }): Promise<VehicleState[]>;
  get(vehicleKey: string): Promise<VehicleState | null>;
}

export const VEHICLE_STATE_STORE = Symbol('VEHICLE_STATE_STORE');
export const NETWORK_REFERENCE = Symbol('NETWORK_REFERENCE');
export const MONITORING_SETTINGS = Symbol('MONITORING_SETTINGS');
