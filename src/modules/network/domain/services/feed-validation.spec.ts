import type { RawFeed } from '../entities/network-feed.entity';
import { statusOf, validateFeed } from './feed-validation';
import { TripStops } from './route-patterns';

function feed(change: (f: RawFeed) => void = () => undefined): RawFeed {
  const tripStops = new TripStops();
  tripStops.add('T1', '1', 'P1');
  tripStops.add('T1', '2', 'P2');
  const raw: RawFeed = {
    files: new Set(['agency.txt', 'routes.txt', 'trips.txt', 'stops.txt', 'stop_times.txt', 'shapes.txt']),
    agencies: [{ agency_id: 'A', agency_name: 'Metro', agency_url: 'https://x', agency_timezone: 'America/Bogota' }],
    routes: [{ route_id: 'R1', agency_id: 'A', route_short_name: '1', route_type: '3' }],
    stops: [
      { stop_id: 'P1', stop_name: 'Uno', stop_lat: '6.24', stop_lon: '-75.58' },
      { stop_id: 'P2', stop_name: 'Dos', stop_lat: '6.25', stop_lon: '-75.57' },
    ],
    shapes: [
      { shape_id: 'S1', shape_pt_lat: '6.24', shape_pt_lon: '-75.58', shape_pt_sequence: '1' },
      { shape_id: 'S1', shape_pt_lat: '6.25', shape_pt_lon: '-75.57', shape_pt_sequence: '2' },
    ],
    trips: [{ trip_id: 'T1', route_id: 'R1', shape_id: 'S1', direction_id: '0' }],
    tripStops,
  };
  change(raw);
  return raw;
}
const codes = (raw: RawFeed) => validateFeed(raw).map((i) => `${i.file}:${i.code}`);

describe('validateFeed', () => {
  it('un GTFS correcto pasa sin avisos', () => {
    expect(validateFeed(feed())).toEqual([]);
    expect(statusOf([])).toBe('PASSED');
  });

  const errors: [string, (f: RawFeed) => void, string][] = [
    ['archivo obligatorio ausente', (f) => { f.files = new Set(['agency.txt']); }, 'gtfs.zip:MISSING_FILE'],
    ['archivo sin filas', (f) => { f.routes = []; }, 'routes.txt:EMPTY_FILE'],
    ['fila sin id', (f) => { f.stops.push({ stop_id: '', stop_lat: '6', stop_lon: '-75' }); }, 'stops.txt:MISSING_ID'],
    ['id repetido', (f) => { f.trips.push(f.trips[0]); }, 'trips.txt:DUPLICATE_ID'],
    ['texto mas largo que la columna', (f) => { f.routes[0].route_short_name = 'x'.repeat(65); }, 'routes.txt:VALUE_TOO_LONG'],
    ['agencia inexistente', (f) => { f.routes[0].agency_id = 'Z'; }, 'routes.txt:UNKNOWN_REFERENCE'],
    ['route_type vacio', (f) => { f.routes[0].route_type = ''; }, 'routes.txt:INVALID_VALUE'],
    ['coordenada vacia', (f) => { f.stops[0].stop_lat = ''; }, 'stops.txt:INVALID_POSITION'],
    ['estacion inexistente', (f) => { f.stops[0].parent_station = 'Z'; }, 'stops.txt:UNKNOWN_REFERENCE'],
    ['trazado de un punto', (f) => { f.shapes.pop(); }, 'shapes.txt:SHORT_SHAPE'],
    ['ruta inexistente', (f) => { f.trips[0].route_id = 'Z'; }, 'trips.txt:UNKNOWN_REFERENCE'],
    ['trazado inexistente', (f) => { f.trips[0].shape_id = 'Z'; }, 'trips.txt:UNKNOWN_REFERENCE'],
    ['direction_id fuera de rango', (f) => { f.trips[0].direction_id = '2'; }, 'trips.txt:INVALID_VALUE'],
    ['horario de un viaje inexistente', (f) => { f.tripStops.add('Z', '1', 'P1'); }, 'stop_times.txt:UNKNOWN_REFERENCE'],
    ['horario en una parada inexistente', (f) => { f.tripStops.add('T1', '3', 'Z'); }, 'stop_times.txt:UNKNOWN_REFERENCE'],
    ['stop_sequence repetido', (f) => { f.tripStops.add('T1', '2', 'P1'); }, 'stop_times.txt:DUPLICATE_SEQUENCE'],
    ['stop_sequence invalido', (f) => { f.tripStops.add('T1', '', 'P1'); }, 'stop_times.txt:INVALID_VALUE'],
  ];
  it.each(errors)('rechaza: %s', (_, change, expected) => {
    const issues = validateFeed(feed(change));
    expect(issues.map((i) => `${i.file}:${i.code}`)).toContain(expected);
    expect(statusOf(issues)).toBe('FAILED');
  });

  it('una ruta sin viajes, una parada sin nombre o un viaje sin trazado solo generan avisos', () => {
    const raw = feed((f) => {
      f.routes.push({ route_id: 'R2', route_short_name: '2', route_type: '3' });
      f.trips[0].shape_id = '';
      f.stops[0].stop_name = '';
    });
    expect(codes(raw)).toEqual(['trips.txt:TRIP_WITHOUT_SHAPE', 'stops.txt:STOP_WITHOUT_NAME', 'routes.txt:ROUTE_WITHOUT_TRIPS']);
    expect(statusOf(validateFeed(raw))).toBe('WARNINGS');
  });

  it('la muestra se limita a cinco ids, pero cuenta todos', () => {
    const issue = validateFeed(feed((f) => {
      for (let i = 0; i < 8; i++) f.trips.push({ trip_id: `X${i}`, route_id: 'Z', shape_id: 'S1' });
    })).find((i) => i.code === 'UNKNOWN_REFERENCE')!;
    expect(issue.count).toBe(8);
    expect(issue.sample).toHaveLength(5);
  });
});
