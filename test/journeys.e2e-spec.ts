import { INestApplication } from '@nestjs/common';
import { Test } from '@nestjs/testing';
import request from 'supertest';
import { DataSource } from 'typeorm';
import { configureApp } from '../src/app.setup';
import { InitUsers1765200000000 } from '../src/database/migrations/1765200000000-InitUsers';
import { InitTransportMonitoring1765300000000 } from '../src/database/migrations/1765300000000-InitTransportMonitoring';
import { ModuleSchemas1765900000000 } from '../src/database/migrations/1765900000000-ModuleSchemas';
import { UserRegistration1765400000000 } from '../src/database/migrations/1765400000000-UserRegistration';
import { InitNetwork1765500000000 } from '../src/database/migrations/1765500000000-InitNetwork';
import { InitJourneys1765700000000 } from '../src/database/migrations/1765700000000-InitJourneys';
import { IndexPlannedJourneys1765800000000 } from '../src/database/migrations/1765800000000-IndexPlannedJourneys';
import { JWKS_PROVIDER } from '../src/modules/auth/infrastructure/adapters/cognito/jwks.provider';
import { ExpireJourneysUseCase } from '../src/modules/journeys/application/use-cases/expire-journeys.use-case';
import { ROUTE_PLANNER } from '../src/modules/journeys/application/ports/route-planner.port';
import { createTestKeys, signToken } from './helpers/tokens';

/** Viajes contra PostGIS, en una base propia que la prueba crea y borra. El motor de rutas es falso. */
describe('journeys (e2e)', () => {
  const adminUrl = process.env.DATABASE_URL!;
  const database = `journeys_test_${process.pid}`;
  const planner = { plan: jest.fn() };
  let admin: DataSource;
  let app: INestApplication | undefined;
  let ds: DataSource;
  let auth: string;

  const itinerary = {
    start: '2027-01-13T12:30:00.000Z',
    end: '2027-01-13T12:50:00.000Z',
    durationS: 1200,
    walkDistanceM: 250.4,
    transfers: 0,
    legs: [],
  };
  const body = { origin: { lat: 6.3, lon: -75.55 }, destination: { lat: 6.25, lon: -75.56 } };
  const plan = () => request(app!.getHttpServer()).post('/journeys/plan').set('Authorization', auth).send(body);

  beforeAll(async () => {
    admin = await new DataSource({ type: 'postgres', url: adminUrl }).initialize();
    await admin.query(`CREATE DATABASE ${database}`);
    const url = new URL(adminUrl);
    url.pathname = `/${database}`;
    process.env.DATABASE_URL = url.toString();
    const migrations = [
      InitUsers1765200000000,
      InitTransportMonitoring1765300000000,
      UserRegistration1765400000000,
      InitNetwork1765500000000,
      InitJourneys1765700000000,
      IndexPlannedJourneys1765800000000,
      ModuleSchemas1765900000000,
    ];
    const mig = await new DataSource({ type: 'postgres', url: url.toString(), migrations }).initialize();
    await mig.runMigrations();
    await mig.undoLastMigration();
    await mig.runMigrations();
    await mig.destroy();

    // Se importa aqui: ConfigModule fija DATABASE_URL al importarse y debe ver la base de esta prueba.
    const { AppModule } = await import('../src/app.module');
    const keys = await createTestKeys();
    const moduleRef = await Test.createTestingModule({ imports: [AppModule] })
      .overrideProvider(JWKS_PROVIDER)
      .useValue(keys.jwks)
      .overrideProvider(ROUTE_PLANNER)
      .useValue(planner)
      .compile();
    app = moduleRef.createNestApplication();
    configureApp(app);
    await app.init();
    ds = app.get(DataSource);
    auth = `Bearer ${await signToken(keys.privateKey, { sub: 'viajera' })}`;
    await request(app.getHttpServer())
      .post('/me/registration')
      .set('Authorization', auth)
      .send({ acceptedTermsVersion: 1, acceptedDataPolicyVersion: 1 })
      .expect(200);
  });

  afterAll(async () => {
    await app?.close();
    process.env.DATABASE_URL = adminUrl;
    await admin.query(`DROP DATABASE IF EXISTS ${database}`);
    await admin.destroy();
  });

  beforeEach(async () => {
    await ds.query('TRUNCATE journeys.journey CASCADE');
  });

  it('planificar guarda el viaje, sus restricciones y cada alternativa con su detalle', async () => {
    planner.plan.mockResolvedValue([itinerary, { ...itinerary, durationS: 1500 }]);

    const res = await plan().expect(200);

    const [journey] = await ds.query(
      `SELECT journey_id, status, ST_Y(origin_geom) AS lat, ST_X(origin_geom) AS lon FROM journeys.journey`,
    );
    expect(journey).toEqual({ journey_id: res.body.journeyId, status: 'PLANNED', lat: 6.3, lon: -75.55 });
    const rows = await ds.query(
      `SELECT itinerary_id, rank, walk_distance_m, detail->>'durationS' AS duration FROM journeys.itinerary ORDER BY rank`,
    );
    expect(rows).toEqual([
      { itinerary_id: res.body.itineraries[0].itineraryId, rank: 1, walk_distance_m: 250, duration: '1200' },
      { itinerary_id: res.body.itineraries[1].itineraryId, rank: 2, walk_distance_m: 250, duration: '1500' },
    ]);
    const [snapshot] = await ds.query('SELECT profile_applied FROM journeys.journey_constraint_snapshot');
    expect(snapshot).toEqual({ profile_applied: false });
  });

  it('expira lo vencido y borra sus datos sensibles, pero no lo que tiene salida reciente o futura', async () => {
    planner.plan.mockResolvedValue([itinerary]);
    const old = (await plan().expect(200)).body.journeyId;
    const upcoming = (await plan().expect(200)).body.journeyId;
    await ds.query(`UPDATE journeys.journey SET created_at = now() - interval '3 days',
                    requested_time = now() - interval '3 days'`);
    await ds.query(`UPDATE journeys.journey SET requested_time = now() + interval '1 day' WHERE journey_id = $1`, [
      upcoming,
    ]);

    await expect(app!.get(ExpireJourneysUseCase).execute()).resolves.toBe(1);

    const rows = await ds.query(
      `SELECT j.journey_id, j.status, j.origin_geom IS NULL AS no_origin, j.destination_geom IS NULL AS no_destination,
              i.detail IS NULL AS no_detail, i.duration_s,
              EXISTS (SELECT 1 FROM journeys.journey_constraint_snapshot s WHERE s.journey_id = j.journey_id) AS snapshot
       FROM journeys.journey j JOIN journeys.itinerary i USING (journey_id)`,
    );
    const by = (id: string) => rows.find((r: { journey_id: string }) => r.journey_id === id);
    expect(by(old)).toMatchObject({
      status: 'EXPIRED',
      no_origin: true,
      no_destination: true,
      no_detail: true,
      duration_s: 1200,
      snapshot: false,
    });
    expect(by(upcoming)).toMatchObject({ status: 'PLANNED', no_origin: false, no_detail: false, snapshot: true });
  });

  it('si una alternativa no se puede guardar, no queda nada', async () => {
    planner.plan.mockResolvedValue([itinerary, { ...itinerary, end: 'no es una fecha' }]);

    await plan().expect(500);

    const [{ n }] = await ds.query('SELECT count(*)::int AS n FROM journeys.journey');
    expect(n).toBe(0);
  });
});
