import { resolve } from 'path';
import { NotFoundError } from '../../../shared/domain/domain-error';
import { GetRouteMapUseCase } from '../application/use-cases/get-route-map.use-case';
import { ListRoutesUseCase } from '../application/use-cases/list-routes.use-case';
import { GtfsDirectorySource } from '../infrastructure/adapters/gtfs-directory/gtfs-directory.source';
import { NetworkController } from './network.controller';
import { StopFeature, toRouteGeoJson } from './route-geojson';

describe('toRouteGeoJson', () => {
  const geo = toRouteGeoJson({
    version: 'v1',
    route: { routeId: 'R', shortName: '1', longName: null, type: 3, color: 'C2185B', textColor: null },
    shapes: [{ shapeId: 'S', points: [[6.1234567, -75.5], [6.3, -75.4]] }],
    stops: [{ stopId: 'A', code: null, name: 'A', desc: null, lat: 6.2, lon: -75.6, wheelchairBoarding: 'UNKNOWN' }],
  });

  it('usa [lon, lat], redondea a 6 decimales y calcula el bbox con trazados y paraderos', () => {
    expect(geo.features[0].geometry.coordinates).toEqual([[-75.5, 6.123457], [-75.4, 6.3]]);
    expect(geo.features[1].geometry.coordinates).toEqual([-75.6, 6.2]);
    expect(geo.bbox).toEqual([-75.6, 6.123457, -75.4, 6.3]);
  });

  it('marca cada feature con kind y un id estable', () => {
    expect(geo.features.map((f) => [f.id, f.properties.kind])).toEqual([['shape:S', 'shape'], ['stop:A', 'stop']]);
    expect(geo.features[1].properties).toEqual({
      kind: 'stop', sequence: 1, stopId: 'A', code: null, name: 'A', desc: null, wheelchairBoarding: 'UNKNOWN',
    });
  });

  it('omite el bbox si la ruta no tiene geometria', () => {
    expect(toRouteGeoJson({ version: 'v1', route: geo.route, shapes: [], stops: [] })).not.toHaveProperty('bbox');
  });
});

describe('NetworkController con el GTFS de las alimentadoras', () => {
  const source = new GtfsDirectorySource(resolve(__dirname, '../../../../ingestion/data/gtfs/alimentadoras-kml-2026.12.0'));
  const controller = new NetworkController(new ListRoutesUseCase(source), new GetRouteMapUseCase(source));

  it('lista las cinco rutas, entre ellas la 041', () => {
    const { version, routes } = controller.routes();
    expect(version).toBe('alimentadoras-kml-2026.12.0');
    expect(routes.map((r) => r.shortName).sort()).toEqual(['022', '023', '024', '041', '042']);
    expect(routes).toContainEqual(
      { routeId: '90210', shortName: '041', longName: 'Aranjuez Guadalupe', type: 3, color: 'C2185B', textColor: 'FFFFFF' });
  });

  it('devuelve el trazado circular y los 39 paraderos en orden', () => {
    const geo = controller.routeGeoJson('90210');
    const shapes = geo.features.filter((f) => f.properties.kind === 'shape');
    const stops = geo.features.filter((f): f is StopFeature => f.properties.kind === 'stop');
    expect(shapes).toHaveLength(1);
    expect(shapes[0].geometry.coordinates).toHaveLength(863);
    expect(stops).toHaveLength(39);
    expect(stops[0].properties).toMatchObject({ stopId: '54409', sequence: 1 });
    expect(stops.map((s) => s.properties.sequence)).toEqual(Array.from({ length: 39 }, (_, i) => i + 1));
    // Medellin: el encuadre cae dentro del bbox del motor de rutas (infra/otp/versions.json)
    const [minLon, minLat, maxLon, maxLat] = geo.bbox!;
    expect(minLon).toBeGreaterThan(-75.8);
    expect(maxLon).toBeLessThan(-75.25);
    expect(minLat).toBeGreaterThan(5.98);
    expect(maxLat).toBeLessThan(6.5);
  });

  it('responde NotFound para una ruta que no existe', () => {
    expect(() => controller.routeGeoJson('041')).toThrow(NotFoundError);
  });

  it('sin GTFS cargado: lista vacia y NotFound', () => {
    const empty = new GtfsDirectorySource(undefined);
    const c = new NetworkController(new ListRoutesUseCase(empty), new GetRouteMapUseCase(empty));
    expect(c.routes()).toEqual({ version: null, routes: [] });
    expect(() => c.routeGeoJson('90210')).toThrow(NotFoundError);
  });
});
