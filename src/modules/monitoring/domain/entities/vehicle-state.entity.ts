import { FreshnessStatus, FreshnessThresholds, freshnessOf } from '../value-objects/freshness.vo';
import { MatchResult, MatchStatus } from '../value-objects/match-result.vo';
import { MonitoringFlag } from '../value-objects/quality-flag.vo';
import { SourceMode, VehiclePositionEvent, WheelchairAccessible } from '../value-objects/vehicle-position-event.vo';

/** Estado operacional mas reciente de un vehiculo (una fila por vehiculo). */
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

/**
 * Estado que deja una posicion ya emparejada con la red. Si no hay catalogo de la red y la
 * posicion traia ruta, queda marcada NETWORK_UNAVAILABLE.
 */
export function createVehicleState(
  ev: VehiclePositionEvent,
  match: MatchResult,
  ctx: { networkAvailable: boolean; now: Date; freshness: FreshnessThresholds },
): VehicleState {
  const flags = [...new Set([...ev.qualityFlags, ...match.flags])];
  if (!ctx.networkAvailable && ev.routeId) flags.push(MonitoringFlag.NETWORK_UNAVAILABLE);
  const tripMatched = match.status === 'MATCHED';
  return {
    vehicleKey: ev.vehicleKey,
    sourceId: ev.sourceId,
    sourceVehicleId: ev.sourceVehicleId,
    vehicleId: null, // homologacion con la flota (modulo transport): pendiente
    label: ev.label ?? ev.licensePlate,
    wheelchairAccessible: ev.wheelchairAccessible,
    routeId: match.routeId,
    directionId: match.routeId ? ev.directionId : null,
    tripId: match.tripId,
    tripStartDate: tripMatched ? ev.startDate : null,
    tripStartTime: tripMatched ? ev.startTime : null,
    matchStatus: match.status,
    matchConfidence: match.confidence,
    shapeDistanceM: match.shapeDistanceM,
    lat: ev.lat,
    lon: ev.lon,
    bearing: ev.bearing,
    speedMps: ev.speedMps,
    eventTs: ev.eventTs,
    ingestTs: ev.ingestTs,
    lastSeenAt: ev.eventTs,
    freshnessStatus: freshnessOf(ev.eventTs, ctx.now, ctx.freshness),
    sourceMode: ev.sourceMode,
    qualityFlags: flags,
    lastEventId: ev.eventId,
    gtfsVersion: ev.gtfsVersion,
  };
}

/** La frescura no se confia a lo guardado: se recalcula al leer desde last_seen_at. */
export function withCurrentFreshness(s: VehicleState, now: Date, t: FreshnessThresholds): VehicleState {
  return { ...s, freshnessStatus: freshnessOf(s.lastSeenAt, now, t) };
}

/** Entra al feed GTFS-RT: tiene ruta del GTFS y no esta OFFLINE. */
export function isPublishableInFeed(s: VehicleState): boolean {
  return s.matchStatus !== 'UNMATCHED' && s.freshnessStatus !== 'OFFLINE';
}
