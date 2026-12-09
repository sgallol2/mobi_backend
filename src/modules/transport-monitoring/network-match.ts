/**
 * Reglas puras de Monitoreo (sin NestJS ni base de datos): distancia al trazado, emparejamiento
 * con el GTFS y frescura. Se prueban en network-match.spec.ts.
 */
import { FreshnessStatus, LatLon, MatchStatus, MonitoringFlag, MonitoringSettings, NetworkCatalog } from './monitoring.types';

// --- Geometria -------------------------------------------------------------------------------

const R = 6_371_008.8; // radio medio de la Tierra (m)
const RAD = Math.PI / 180;

/** Proyeccion plana local: suficiente para distancias de decenas de metros en una ciudad. */
function project(p: LatLon, lat0: number): [number, number] {
  return [p[1] * RAD * R * Math.cos(lat0 * RAD), p[0] * RAD * R];
}

/** Distancia minima (m) de un punto a una polilinea. Infinity si la linea esta vacia. */
export function distanceToPolylineM(p: LatLon, line: readonly LatLon[]): number {
  if (line.length === 0) return Infinity;
  const lat0 = p[0];
  const [px, py] = project(p, lat0);
  if (line.length === 1) {
    const [x, y] = project(line[0], lat0);
    return Math.hypot(px - x, py - y);
  }
  let min = Infinity;
  let [ax, ay] = project(line[0], lat0);
  for (let i = 1; i < line.length; i++) {
    const [bx, by] = project(line[i], lat0);
    const dx = bx - ax;
    const dy = by - ay;
    const len2 = dx * dx + dy * dy;
    const t = len2 === 0 ? 0 : Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / len2));
    const d = Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
    if (d < min) min = d;
    ax = bx;
    ay = by;
  }
  return min;
}

export function isValidCoordinate(lat: number, lon: number): boolean {
  return (
    Number.isFinite(lat) && Number.isFinite(lon) &&
    Math.abs(lat) <= 90 && Math.abs(lon) <= 180 &&
    !(lat === 0 && lon === 0)
  );
}

// --- Emparejamiento con el GTFS -------------------------------------------------------------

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
export function matchToNetwork(
  ev: { routeId: string | null; tripId: string | null; lat: number; lon: number },
  net: NetworkCatalog | null,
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
  for (const tripId of candidates) {
    const shape = net.shapeOfTrip(tripId);
    if (!shape) continue;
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

// --- Frescura -------------------------------------------------------------------------------

/**
 * Umbrales por defecto calibrados con la telemetria de la Secretaria: los pings son eventos de
 * puerta con mediana de 71 s entre registros (p90 cercano a 3 min).
 */
export const DEFAULT_FRESHNESS = { freshS: 180, staleS: 900 };

export function freshnessOf(
  lastSeenAt: Date,
  now: Date,
  t: Pick<MonitoringSettings, 'freshS' | 'staleS'>,
): FreshnessStatus {
  const age = (now.getTime() - lastSeenAt.getTime()) / 1000;
  if (age <= t.freshS) return 'FRESH';
  if (age <= t.staleS) return 'STALE';
  return 'OFFLINE';
}
