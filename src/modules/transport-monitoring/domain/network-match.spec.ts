import { freshnessOf } from './freshness';
import { distanceToPolylineM, isValidCoordinate, LatLon } from './geo';
import { matchToNetwork, NetworkCatalog } from './network-match';

// Trazado recto de ~1.1 km hacia el norte sobre la longitud -75.55.
const SHAPE: LatLon[] = [[6.28, -75.55], [6.29, -75.55]];
const METRO_POR_GRADO_LON = 110_574; // aprox. a la latitud de Medellin

const catalog: NetworkCatalog = {
  version: 'v1',
  hasRoute: (r) => r === '90210',
  routeOfTrip: (t) => (t === '90210_CIRCULAR' ? '90210' : null),
  shapeOfTrip: (t) => (t === '90210_CIRCULAR' ? SHAPE : null),
  tripsOfRoute: (r) => (r === '90210' ? ['90210_CIRCULAR'] : []),
};

const at = (metrosAlEste: number) => ({ lat: 6.285, lon: -75.55 + metrosAlEste / METRO_POR_GRADO_LON });

describe('distanceToPolylineM', () => {
  it('mide la distancia perpendicular al segmento', () => {
    const p = at(30);
    expect(distanceToPolylineM([p.lat, p.lon], SHAPE)).toBeGreaterThan(29);
    expect(distanceToPolylineM([p.lat, p.lon], SHAPE)).toBeLessThan(31);
  });
  it('fuera de los extremos mide al vertice mas cercano', () => {
    expect(distanceToPolylineM([6.2701, -75.55], SHAPE)).toBeGreaterThan(1000);
  });
});

describe('matchToNetwork', () => {
  it('MATCHED: ruta y viaje existen y el bus esta sobre el trazado', () => {
    const m = matchToNetwork({ routeId: '90210', tripId: '90210_CIRCULAR', ...at(10) }, catalog, 50);
    expect(m.status).toBe('MATCHED');
    expect(m.tripId).toBe('90210_CIRCULAR');
    expect(m.confidence).toBeGreaterThan(0.85);
    expect(m.flags).toEqual([]);
  });

  it('ROUTE_ONLY con OFF_SHAPE: el bus se salio del recorrido oficial', () => {
    const m = matchToNetwork({ routeId: '90210', tripId: '90210_CIRCULAR', ...at(300) }, catalog, 50);
    expect(m.status).toBe('ROUTE_ONLY');
    expect(m.routeId).toBe('90210');
    expect(m.tripId).toBeNull();
    expect(m.flags).toContain('OFF_SHAPE');
    expect(m.shapeDistanceM).toBeGreaterThan(290);
  });

  it('ROUTE_ONLY con TRIP_NOT_IN_GTFS: el viaje no existe pero la ruta si', () => {
    const m = matchToNetwork({ routeId: '90210', tripId: 'OTRO', ...at(5) }, catalog, 50);
    expect(m.status).toBe('ROUTE_ONLY');
    expect(m.flags).toEqual(['TRIP_NOT_IN_GTFS']);
    expect(m.confidence).toBe(0.6); // sobre el trazado de la ruta
  });

  it('UNMATCHED: sin ruta o ruta desconocida', () => {
    expect(matchToNetwork({ routeId: null, tripId: null, ...at(0) }, catalog, 50).status).toBe('UNMATCHED');
    const m = matchToNetwork({ routeId: '999', tripId: null, ...at(0) }, catalog, 50);
    expect(m.status).toBe('UNMATCHED');
    expect(m.flags).toEqual(['ROUTE_NOT_IN_GTFS']);
  });

  it('sin catalogo de la red todo queda UNMATCHED', () => {
    expect(matchToNetwork({ routeId: '90210', tripId: null, ...at(0) }, null, 50).status).toBe('UNMATCHED');
  });
});

describe('freshness y coordenadas', () => {
  const t = { freshS: 180, staleS: 900 };
  const now = new Date('2026-12-09T12:00:00Z');
  it('clasifica por segundos desde la ultima posicion', () => {
    expect(freshnessOf(new Date('2026-12-09T11:58:00Z'), now, t)).toBe('FRESH');
    expect(freshnessOf(new Date('2026-12-09T11:50:00Z'), now, t)).toBe('STALE');
    expect(freshnessOf(new Date('2026-12-09T11:40:00Z'), now, t)).toBe('OFFLINE');
  });
  it('rechaza (0,0) y valores fuera de rango', () => {
    expect(isValidCoordinate(0, 0)).toBe(false);
    expect(isValidCoordinate(91, 0)).toBe(false);
    expect(isValidCoordinate(6.28, -75.55)).toBe(true);
  });
});
