import { GtfsTables, NetworkCatalog } from './network-catalog.entity';

const tables: GtfsTables = {
  routes: [
    { route_id: 'R10', route_short_name: '10', route_long_name: 'Diez', route_type: '3', route_color: '', route_text_color: '' },
    { route_id: 'R2', route_short_name: '2', route_long_name: 'Dos', route_type: '3', route_color: 'C2185B', route_text_color: 'FFFFFF' },
  ],
  trips: [
    { route_id: 'R2', trip_id: 'ida', shape_id: 'S_IDA' },
    { route_id: 'R2', trip_id: 'vuelta', shape_id: 'S_VUELTA' },
    { route_id: 'R2', trip_id: 'ida_tarde', shape_id: 'S_IDA' },
  ],
  shapes: [
    { shape_id: 'S_IDA', shape_pt_lat: '6.2', shape_pt_lon: '-75.5', shape_pt_sequence: '2' },
    { shape_id: 'S_IDA', shape_pt_lat: '6.1', shape_pt_lon: '-75.4', shape_pt_sequence: '1' },
    { shape_id: 'S_VUELTA', shape_pt_lat: '6.2', shape_pt_lon: '-75.5', shape_pt_sequence: '1' },
  ],
  stops: [
    { stop_id: 'A', stop_code: '', stop_name: 'A', stop_lat: '6.1', stop_lon: '-75.4', wheelchair_boarding: '1' },
    { stop_id: 'B', stop_name: 'B', stop_lat: '6.15', stop_lon: '-75.45', wheelchair_boarding: '2' },
    { stop_id: 'C', stop_name: 'C', stop_lat: '6.2', stop_lon: '-75.5', wheelchair_boarding: '0' },
    { stop_id: 'EST', stop_name: 'Estacion', stop_lat: '6.2', stop_lon: '-75.5', location_type: '1' },
  ],
  stopTimes: [
    { trip_id: 'ida', stop_id: 'C', stop_sequence: '3' },
    { trip_id: 'ida', stop_id: 'A', stop_sequence: '1' },
    { trip_id: 'ida', stop_id: 'B', stop_sequence: '2' },
    { trip_id: 'vuelta', stop_id: 'C', stop_sequence: '1' },
    { trip_id: 'vuelta', stop_id: 'A', stop_sequence: '2' },
  ],
};

describe('NetworkCatalog', () => {
  const catalog = new NetworkCatalog('v1', tables);

  it('lista las rutas por nombre corto en orden numerico', () => {
    expect(catalog.listRoutes().map((r) => r.shortName)).toEqual(['2', '10']);
    expect(catalog.listRoutes()[1]).toEqual({
      routeId: 'R10', shortName: '10', longName: 'Diez', type: 3, color: null, textColor: null,
    });
  });

  it('arma el mapa de la ruta: trazados sin repetir y paraderos en orden de recorrido', () => {
    const map = catalog.routeMap('R2')!;
    expect(map.version).toBe('v1');
    expect(map.route.color).toBe('C2185B');
    expect(map.shapes).toEqual([
      { shapeId: 'S_IDA', points: [[6.1, -75.4], [6.2, -75.5]] },
      { shapeId: 'S_VUELTA', points: [[6.2, -75.5]] },
    ]);
    expect(map.stops.map((s) => s.stopId)).toEqual(['A', 'B', 'C']);
  });

  it('traduce wheelchair_boarding y deja fuera las estaciones (location_type 1)', () => {
    const stops = catalog.routeMap('R2')!.stops;
    expect(stops.map((s) => s.wheelchairBoarding)).toEqual(['ACCESSIBLE', 'NOT_ACCESSIBLE', 'UNKNOWN']);
    expect(stops[0]).toMatchObject({ code: null, desc: null, lat: 6.1, lon: -75.4 });
    expect(catalog.summary.stops).toBe(3);
  });

  it('devuelve null para una ruta inexistente y un mapa vacio si la ruta no tiene viajes', () => {
    expect(catalog.routeMap('NOPE')).toBeNull();
    expect(catalog.routeMap('R10')).toMatchObject({ shapes: [], stops: [] });
  });

  it('funciona sin stops ni stop_times (GTFS que solo trae trazados)', () => {
    const sinParaderos = new NetworkCatalog('v1', { routes: tables.routes, trips: tables.trips, shapes: tables.shapes });
    expect(sinParaderos.routeMap('R2')!.stops).toEqual([]);
  });
});
