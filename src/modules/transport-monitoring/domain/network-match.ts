import { distanceToPolylineM, LatLon } from './geo';
import { MatchStatus, MonitoringFlag } from './vehicle-state';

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

export interface MatchInput {
  routeId: string | null;
  tripId: string | null;
  lat: number;
  lon: number;
}

export interface MatchResult {
  status: MatchStatus;
  confidence: number;
  routeId: string | null;
  tripId: string | null;
  shapeDistanceM: number | null;
  flags: string[];
}

/**
 * Empareja una posicion con el catalogo GTFS.
 *
 * - UNMATCHED:  sin ruta, o la ruta no existe en el GTFS.
 * - ROUTE_ONLY: la ruta existe, pero el viaje no existe o la posicion esta a mas de
 *               `toleranceM` del trazado (el bus se salio del recorrido oficial).
 * - MATCHED:    ruta y viaje existen y la posicion esta sobre el trazado.
 *
 * La confianza es una heuristica provisional: 1 sobre el trazado, decrece con la distancia.
 */
export function matchToNetwork(ev: MatchInput, net: NetworkCatalog | null, toleranceM: number): MatchResult {
  const unmatched = (flags: string[]): MatchResult => ({
    status: 'UNMATCHED', confidence: 0, routeId: null, tripId: null, shapeDistanceM: null, flags,
  });
  if (!net || !ev.routeId) return unmatched([]);
  if (!net.hasRoute(ev.routeId)) return unmatched([MonitoringFlag.ROUTE_NOT_IN_GTFS]);

  const flags: string[] = [];
  let candidates: readonly string[];
  if (ev.tripId && net.routeOfTrip(ev.tripId) === ev.routeId) {
    candidates = [ev.tripId];
  } else {
    if (ev.tripId) flags.push(MonitoringFlag.TRIP_NOT_IN_GTFS);
    candidates = net.tripsOfRoute(ev.routeId);
  }

  let best: { tripId: string; d: number } | null = null;
  for (const tripId of candidates) {
    const shape = net.shapeOfTrip(tripId);
    if (!shape) continue;
    const d = distanceToPolylineM([ev.lat, ev.lon], shape);
    if (!best || d < best.d) best = { tripId, d };
  }
  const distance = best ? Math.round(best.d * 10) / 10 : null;

  const tripKnown = ev.tripId !== null && candidates.length === 1 && candidates[0] === ev.tripId;
  if (best && best.d <= toleranceM && tripKnown) {
    const confidence = Math.max(0.5, 1 - best.d / (2 * toleranceM));
    return { status: 'MATCHED', confidence: round2(confidence), routeId: ev.routeId,
             tripId: ev.tripId, shapeDistanceM: distance, flags };
  }
  if (best && best.d > toleranceM) flags.push(MonitoringFlag.OFF_SHAPE);
  // Ruta conocida pero sin viaje confirmado: confianza media si esta sobre algun trazado.
  const confidence = best && best.d <= toleranceM ? 0.6 : 0.3;
  return { status: 'ROUTE_ONLY', confidence, routeId: ev.routeId, tripId: null,
           shapeDistanceM: distance, flags };
}

function round2(x: number): number {
  return Math.round(x * 100) / 100;
}
