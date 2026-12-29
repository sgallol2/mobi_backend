import { distanceToPolylineM } from '../../../../shared/domain/value-objects/geo-point.vo';
import { MatchResult } from '../value-objects/match-result.vo';
import { NetworkSnapshot } from '../value-objects/network-snapshot.vo';
import { MonitoringFlag } from '../value-objects/quality-flag.vo';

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
export function matchToNetwork(
  ev: { routeId: string | null; tripId: string | null; lat: number; lon: number },
  net: NetworkSnapshot | null,
  toleranceM: number,
): MatchResult {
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
  // Muchos viajes comparten trazado y la distancia solo depende de este: se mide una vez por trazado.
  const measured = new Set<object>();
  for (const tripId of candidates) {
    const shape = net.shapeOfTrip(tripId);
    if (!shape || measured.has(shape)) continue;
    measured.add(shape);
    const d = distanceToPolylineM([ev.lat, ev.lon], shape);
    if (!best || d < best.d) best = { tripId, d };
  }
  const distance = best ? Math.round(best.d * 10) / 10 : null;

  const tripKnown = ev.tripId !== null && candidates.length === 1 && candidates[0] === ev.tripId;
  if (best && best.d <= toleranceM && tripKnown) {
    const confidence = Math.round(Math.max(0.5, 1 - best.d / (2 * toleranceM)) * 100) / 100;
    return { status: 'MATCHED', confidence, routeId: ev.routeId, tripId: ev.tripId, shapeDistanceM: distance, flags };
  }
  if (best && best.d > toleranceM) flags.push(MonitoringFlag.OFF_SHAPE);
  // Ruta conocida pero sin viaje confirmado: confianza media si esta sobre algun trazado.
  const confidence = best && best.d <= toleranceM ? 0.6 : 0.3;
  return { status: 'ROUTE_ONLY', confidence, routeId: ev.routeId, tripId: null, shapeDistanceM: distance, flags };
}
