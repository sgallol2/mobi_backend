import { buildRoutePatterns, TripStops } from './route-patterns';

const trip = (trip_id: string, extra = {}) => ({ trip_id, route_id: 'R1', direction_id: '0', shape_id: 'S1', ...extra });

function stops(calls: Record<string, [number, string][]>): TripStops {
  const t = new TripStops();
  for (const [tripId, list] of Object.entries(calls)) for (const [n, stop] of list) t.add(tripId, String(n), stop);
  return t;
}

describe('buildRoutePatterns', () => {
  it('los viajes con la misma ruta, sentido, trazado y paradas comparten patron', () => {
    const calls = stops({ a: [[1, 'X'], [2, 'Y']], b: [[10, 'X'], [20, 'Y']] });
    const { patterns, trips } = buildRoutePatterns([trip('a'), trip('b')], calls);
    expect(patterns).toEqual([{ routeId: 'R1', directionId: 0, shapeId: 'S1', stopIds: ['X', 'Y'] }]);
    expect(trips.map((t) => t.pattern)).toEqual([0, 0]);
  });

  it.each([
    ['ruta', { route_id: 'R2' }],
    ['sentido', { direction_id: '1' }],
    ['trazado', { shape_id: 'S2' }],
  ])('separa los viajes con distinto %s', (_, extra) => {
    const calls = stops({ a: [[1, 'X'], [2, 'Y']], b: [[1, 'X'], [2, 'Y']] });
    expect(buildRoutePatterns([trip('a'), trip('b', extra)], calls).patterns).toHaveLength(2);
  });

  it('separa los viajes con distintas paradas', () => {
    const calls = stops({ a: [[1, 'X'], [2, 'Y']], b: [[1, 'X'], [2, 'Z']] });
    expect(buildRoutePatterns([trip('a'), trip('b')], calls).patterns).toHaveLength(2);
  });

  it('ordena por stop_sequence aunque las filas vengan desordenadas', () => {
    const calls = stops({ a: [[10, 'Z'], [2, 'Y'], [1, 'X']] });
    expect(buildRoutePatterns([trip('a')], calls).patterns[0].stopIds).toEqual(['X', 'Y', 'Z']);
  });

  it('las columnas opcionales vacias o ausentes quedan sin dato', () => {
    const { patterns, trips } = buildRoutePatterns([{ trip_id: 'a', route_id: 'R1', direction_id: '' }], stops({}));
    expect(patterns[0]).toEqual({ routeId: 'R1', directionId: null, shapeId: null, stopIds: [] });
    expect(trips[0]).toEqual({ tripId: 'a', pattern: 0, headsign: null, wheelchairAccessible: 0 });
  });
});
