import { resolve } from 'path';
import { INestApplication } from '@nestjs/common';
import { Test } from '@nestjs/testing';
import request from 'supertest';
import { configureApp } from '../../../app.setup';
import { NotFoundError } from '../../../shared/domain/domain-error';
import { DomainErrorFilter } from '../../../shared/presentation/domain-error.filter';
import { NETWORK_REPOSITORY, NetworkRepository } from '../application/ports/network.repository';
import { GetRouteMapUseCase } from '../application/use-cases/get-route-map.use-case';
import { ListRouteMapsUseCase } from '../application/use-cases/list-route-maps.use-case';
import { ListRoutesUseCase } from '../application/use-cases/list-routes.use-case';
import { GtfsDirectorySource } from '../infrastructure/adapters/gtfs-directory/gtfs-directory.source';
import { NetworkController } from './network.controller';
import { NetworkStopFeature, StopFeature, toNetworkGeoJson, toRouteGeoJson } from './route-geojson';

/** La red de un directorio GTFS detras del puerto de la base. */
function repositoryOf(source: GtfsDirectorySource): NetworkRepository {
  const catalog = source.current();
  return {
    activeFeeds: async () => (catalog ? [{ feedId: 'alimentadoras', version: catalog.version }] : []),
    listRoutes: async () => catalog?.listRoutes() ?? [],
    findRouteMap: async (id) => catalog?.routeMap(id) ?? null,
    listRouteMaps: async () => catalog?.listRoutes().map((r) => catalog.routeMap(r.routeId)!) ?? [],
    findRouteLines: async () => [],
  };
}
const controllerOf = (network: NetworkRepository) =>
  new NetworkController(new ListRoutesUseCase(network), new GetRouteMapUseCase(network), new ListRouteMapsUseCase(network));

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

describe('toNetworkGeoJson', () => {
  const route = (routeId: string) => ({ routeId, shortName: routeId, longName: null, type: 3, color: null, textColor: null });
  const stop = (stopId: string) =>
    ({ stopId, code: null, name: stopId, desc: null, lat: 6.2, lon: -75.6, wheelchairBoarding: 'UNKNOWN' as const });
  const geo = toNetworkGeoJson([
    { version: 'm1', route: route('1'), shapes: [{ shapeId: 'S1', points: [[6.1, -75.5], [6.3, -75.4]] }], stops: [stop('A'), stop('B')] },
    { version: 'b1', route: route('2'), shapes: [{ shapeId: 'S2', points: [[6.1, -75.7], [6.3, -75.4]] }], stops: [stop('B')] },
  ]);

  it('cada paradero sale una vez, con las rutas que lo usan', () => {
    expect(geo.features.map((f) => f.id)).toEqual(['shape:S1', 'shape:S2', 'stop:A', 'stop:B']);
    expect((geo.features[3] as NetworkStopFeature).properties.routeIds).toEqual(['1', '2']);
  });

  it('cada ruta lleva la version de su feed y el bbox cubre todas', () => {
    expect(geo.routes.map((r) => [r.routeId, r.gtfsVersion])).toEqual([['1', 'm1'], ['2', 'b1']]);
    expect(geo.bbox).toEqual([-75.7, 6.1, -75.4, 6.3]);
  });
});

describe('NetworkController con el GTFS de las alimentadoras', () => {
  const source = new GtfsDirectorySource(resolve(__dirname, '../../../../ingestion/data/gtfs/alimentadoras-2026.12.1'));
  const controller = controllerOf(repositoryOf(source));

  it('lista las cinco rutas, entre ellas la 041', async () => {
    const { version, routes } = await controller.routes();
    expect(version).toBe('alimentadoras-2026.12.1');
    expect(routes.map((r) => r.shortName).sort()).toEqual(['022', '023', '024', '041', '042']);
    expect(routes).toContainEqual(
      { routeId: '90210', shortName: '041', longName: 'Aranjuez Guadalupe', type: 3, color: 'C2185B', textColor: 'FFFFFF' });
  });

  it('devuelve el trazado circular y los 39 paraderos en orden', async () => {
    const geo = await controller.routeGeoJson('90210');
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

  it('responde NotFound para una ruta que no existe', async () => {
    await expect(controller.routeGeoJson('041')).rejects.toThrow(NotFoundError);
  });

  it('sin GTFS cargado: lista vacia y NotFound', async () => {
    const c = controllerOf(repositoryOf(new GtfsDirectorySource(undefined)));
    expect(await c.routes()).toEqual({ version: null, feeds: [], routes: [] });
    expect(await c.networkGeoJson()).toEqual({ type: 'FeatureCollection', routes: [], features: [] });
    await expect(c.routeGeoJson('90210')).rejects.toThrow(NotFoundError);
  });

  describe('por HTTP', () => {
    let app: INestApplication;
    beforeAll(async () => {
      const moduleRef = await Test.createTestingModule({
        controllers: [NetworkController],
        providers: [
          { provide: NETWORK_REPOSITORY, useValue: repositoryOf(source) },
          ListRoutesUseCase, GetRouteMapUseCase, ListRouteMapsUseCase,
        ],
      }).compile();
      app = moduleRef.createNestApplication();
      configureApp(app);
      app.useGlobalFilters(new DomainErrorFilter());
      await app.init();
    });
    afterAll(() => app.close());

    it.each(['/network/routes/geojson', '/network/routes/90210/geojson'])('%s sale comprimido y como GeoJSON', async (path) => {
      const res = await request(app.getHttpServer()).get(path).set('Accept-Encoding', 'gzip').expect(200);
      expect(res.headers).toMatchObject({ 'content-encoding': 'gzip', 'cache-control': 'public, max-age=300' });
      expect(res.headers['content-type']).toContain('application/geo+json');
    });

    it('el 404 no sale como GeoJSON ni se guarda en cache', async () => {
      const res = await request(app.getHttpServer()).get('/network/routes/041/geojson').expect(404);
      expect(res.headers['content-type']).toContain('application/json');
      expect(res.headers['cache-control']).toBeUndefined();
    });
  });
});
