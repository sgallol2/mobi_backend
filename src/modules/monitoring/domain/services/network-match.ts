import { distanceToPolylineM } from '../../../../shared/domain/value-objects/geo-point.vo';
import { MatchResult } from '../value-objects/match-result.vo';
import { NetworkSnapshot } from '../value-objects/network-snapshot.vo';
import { MonitoringFlag } from '../value-objects/quality-flag.vo';

/**
 * Empareja una posicion con las rutas del GTFS. Sin viaje conocido compara una vez con cada trazado de la
 * ruta, no con cada viaje: miles de viajes comparten unos pocos trazados.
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
  const line = net.get(ev.routeId);
  if (!line) return unmatched([MonitoringFlag.ROUTE_NOT_IN_GTFS]);

  const flags: string[] = [];
  // undefined: el viaje no es de la ruta; null: es de la ruta, pero no tiene trazado.
  const tripShapeId = ev.tripId ? line.trips.get(ev.tripId) : undefined;
  const tripKnown = tripShapeId !== undefined;
  if (ev.tripId && !tripKnown) flags.push(MonitoringFlag.TRIP_NOT_IN_GTFS);

  let best: number | null = null;
  for (const [shapeId, points] of line.shapes) {
    if (tripKnown && shapeId !== tripShapeId) continue;
    const d = distanceToPolylineM([ev.lat, ev.lon], points);
    if (best === null || d < best) best = d;
  }
  const distance = best === null ? null : Math.round(best * 10) / 10;

  if (best !== null && best <= toleranceM && tripKnown) {
    const confidence = Math.round(Math.max(0.5, 1 - best / (2 * toleranceM)) * 100) / 100;
    return { status: 'MATCHED', confidence, routeId: ev.routeId, tripId: ev.tripId, shapeDistanceM: distance, flags };
  }
  if (best !== null && best > toleranceM) flags.push(MonitoringFlag.OFF_SHAPE);
  // Ruta conocida pero sin viaje confirmado: confianza media si esta sobre algun trazado.
  const confidence = best !== null && best <= toleranceM ? 0.6 : 0.3;
  return { status: 'ROUTE_ONLY', confidence, routeId: ev.routeId, tripId: null, shapeDistanceM: distance, flags };
}
