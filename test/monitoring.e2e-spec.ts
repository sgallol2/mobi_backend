import { DataSource } from 'typeorm';
import { InitTransportMonitoring1765300000000 } from '../src/database/migrations/1765300000000-InitTransportMonitoring';
import { PurgeProcessedEventsUseCase } from '../src/modules/monitoring/application/use-cases/purge-processed-events.use-case';
import { ProcessVehiclePositionsUseCase } from '../src/modules/monitoring/application/use-cases/process-vehicle-positions.use-case';
import { VehiclePositionEvent } from '../src/modules/monitoring/domain/value-objects/vehicle-position-event.vo';
import { ProcessedEventOrmEntity } from '../src/modules/monitoring/infrastructure/adapters/typeorm/processed-event.orm-entity';
import { TypeOrmVehicleStateRepository } from '../src/modules/monitoring/infrastructure/adapters/typeorm/typeorm-vehicle-state.repository';
import { VehicleStateOrmEntity } from '../src/modules/monitoring/infrastructure/adapters/typeorm/vehicle-state.orm-entity';

/** Requiere Postgres. DESTRUYE y recrea la base de pruebas al empezar, como app.e2e-spec.ts. */
describe('monitoring contra PostgreSQL (e2e)', () => {
  const NOW = new Date('2026-12-30T12:00:00Z');
  let ds: DataSource;
  let repo: TypeOrmVehicleStateRepository;
  let process_: ProcessVehiclePositionsUseCase;

  const event = (n: number, o: Partial<VehiclePositionEvent> = {}): VehiclePositionEvent => ({
    eventId: `00000000-0000-5000-8000-${String(n).padStart(12, '0')}`,
    topic: 'telemetry.vehicle-position', eventTs: NOW, vehicleKey: 's:1', sourceId: 's', sourceVehicleId: '1',
    sourceMode: 'LIVE', ingestTs: NOW, gtfsVersion: null, label: null, licensePlate: null,
    wheelchairAccessible: 'UNKNOWN', routeId: null, tripId: null, directionId: null, startDate: null, startTime: null,
    lat: 6.28, lon: -75.55, bearing: null, speedMps: null, qualityFlags: [], ...o,
  });

  beforeAll(async () => {
    ds = new DataSource({
      type: 'postgres',
      url: process.env.DATABASE_URL,
      entities: [VehicleStateOrmEntity, ProcessedEventOrmEntity],
      migrations: [InitTransportMonitoring1765300000000],
    });
    await ds.initialize();
    await ds.query('DROP SCHEMA IF EXISTS transport_monitoring CASCADE');
    await ds.dropDatabase();
    await ds.runMigrations();
    repo = new TypeOrmVehicleStateRepository(ds);
    process_ = new ProcessVehiclePositionsUseCase(repo, { linesOf: async () => null }, {
      shapeToleranceM: 50, freshS: 180, staleS: 900,
    });
  });
  afterAll(() => ds?.destroy());

  it('una posicion futura no congela el vehiculo: la siguiente se guarda', async () => {
    const future = event(1, { eventTs: new Date('2027-12-30T12:00:00Z') });
    expect(await process_.execute([future], NOW)).toMatchObject({ rejected: 1, applied: 0 });
    expect((await process_.execute([event(2)], NOW)).applied).toBe(1);
    expect((await repo.get('s:1'))!.eventTs).toEqual(NOW);
  });

  it('admite ids del largo maximo; uno mas largo haria fallar el lote, por eso los filtra el decodificador', async () => {
    const id = (length: number) => ({ vehicleKey: `s:${'x'.repeat(length)}`, sourceVehicleId: 'x'.repeat(length) });
    expect((await process_.execute([event(3, id(64))], NOW)).applied).toBe(1);
    await expect(process_.execute([event(4, id(65))], NOW)).rejects.toThrow(/too long/);
  });

  it('la purga borra en tandas solo lo vencido', async () => {
    await ds.query('TRUNCATE transport_monitoring.processed_event');
    await ds.query(`
      INSERT INTO transport_monitoring.processed_event (event_id, topic, processed_at)
      SELECT gen_random_uuid(), 't', $1::timestamptz - CASE WHEN n <= 20001 THEN interval '8 days' ELSE interval '6 days' END
        FROM generate_series(1, 20004) n`, [NOW]);
    expect(await new PurgeProcessedEventsUseCase(repo).execute(NOW)).toBe(20001);
    expect(await ds.getRepository(ProcessedEventOrmEntity).count()).toBe(3);
  });
});
