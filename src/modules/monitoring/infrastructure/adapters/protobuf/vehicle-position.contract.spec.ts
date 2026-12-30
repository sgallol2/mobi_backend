import { readFileSync } from 'fs';
import { resolve } from 'path';
import { ProtoContracts } from '../../../../../shared/infrastructure/adapters/protobuf/proto-contracts';
import { NetworkRepository } from '../../../../network/application/ports/network.repository';
import { GetRouteLinesUseCase } from '../../../../network/application/use-cases/get-route-lines.use-case';
import { ListActiveFeedsUseCase } from '../../../../network/application/use-cases/list-active-feeds.use-case';
import { parseCsv } from '../../../../network/infrastructure/adapters/gtfs-directory/csv-parser';
import { GtfsDirectorySource } from '../../../../network/infrastructure/adapters/gtfs-directory/gtfs-directory.source';
import { StateUpdate } from '../../../application/ports/vehicle-state.repository';
import { ProcessVehiclePositionsUseCase } from '../../../application/use-cases/process-vehicle-positions.use-case';
import { VehicleState } from '../../../domain/entities/vehicle-state.entity';
import { buildVehiclePositionsFeed } from '../../../domain/services/vehicle-positions-feed';
import { NetworkModuleCatalogAdapter } from '../network/network-module-catalog.adapter';
import { ProtobufFeedEncoder } from './protobuf-feed.encoder';
import { decodeVehiclePosition, InvalidEventError } from './vehicle-position.decoder';

/**
 * Prueba de contrato entre la ingesta (Python) y Monitoreo (NestJS): los .bin de
 * libs/contracts/fixtures los produce el codificador real de la ingesta
 * (ingestion/scripts/gen_contract_fixture.py) y aqui se decodifican con los mismos .proto.
 */
const BACKEND = resolve(__dirname, '../../../../../..');
const contracts = new ProtoContracts(resolve(BACKEND, 'libs/contracts/proto'));
const fixture = (name: string) => readFileSync(resolve(BACKEND, 'libs/contracts/fixtures', name));
const TOPIC = 'telemetry.vehicle-position';

describe('contrato EventEnvelope{VehiclePosition}', () => {
  it('decodifica el mensaje de la ruta 041 que produce la ingesta', () => {
    const e = decodeVehiclePosition(contracts, fixture('vehicle_position_041.bin'), TOPIC);
    const expected = JSON.parse(fixture('vehicle_position_041.json').toString('utf8'));
    expect(e.eventId).toBe(expected.value.event_id);
    expect(e.vehicleKey).toBe(expected.key);
    expect(e.sourceId).toBe('secretaria_aranjuez');
    expect(e.sourceVehicleId).toBe('6522');
    expect(e.sourceMode).toBe('REPLAY');
    expect(e.eventTs.toISOString()).toBe('2026-12-09T12:05:00.000Z');
    expect(e.routeId).toBe('90210');
    expect(e.tripId).toBe('90210_CIRCULAR');
    expect(e.directionId).toBe(0);
    expect([e.startDate, e.startTime]).toEqual(['20261209', '07:00:00']);
    expect(e.wheelchairAccessible).toBe('WHEELCHAIR_ACCESSIBLE');
    expect(e.label).toBe('EQR887');
    expect(e.gtfsVersion).toBe('alimentadoras-2026.12.1');
    expect(e.lat).toBeCloseTo(6.285937, 5);
    expect(e.lon).toBeCloseTo(-75.550006, 5);
    expect(e.speedMps).toBeCloseTo(5, 5);
  });

  it('decodifica el mensaje sin ruta GTFS con sus banderas de calidad', () => {
    const e = decodeVehiclePosition(contracts, fixture('vehicle_position_sin_ruta.bin'), TOPIC);
    expect(e.routeId).toBeNull();
    expect(e.tripId).toBeNull();
    expect(e.wheelchairAccessible).toBe('UNKNOWN');
    expect(e.qualityFlags).toEqual(['NO_DISPATCH', 'UNKNOWN_VEHICLE', 'ROUTE_NOT_IN_GTFS']);
  });

  it('rechaza bytes que no son un EventEnvelope valido', () => {
    expect(() => decodeVehiclePosition(contracts, Buffer.from([0xff, 0xff, 0xff]), TOPIC)).toThrow(InvalidEventError);
    expect(() => decodeVehiclePosition(contracts, Buffer.alloc(0), TOPIC)).toThrow(InvalidEventError);
    const sinUuid = contracts.envelope.encode(contracts.envelope.fromObject({
      eventId: 'no-es-uuid', vehiclePosition: { vehicle: { id: 's:1' }, position: { latitude: 6.2, longitude: -75.5 } },
    })).finish();
    expect(() => decodeVehiclePosition(contracts, sinUuid, TOPIC)).toThrow(/UUID/);
  });

  it.each([['x'.repeat(65), /sourceVehicleId de mas de 64/], ['a\0b', /NUL/]])(
    'rechaza un identificador que PostgreSQL no admite (%#)',
    (id, reason) => {
      const bytes = contracts.envelope.encode(contracts.envelope.fromObject({
        eventId: '00000000-0000-5000-8000-000000000001', eventTs: { seconds: 1796817960 },
        ingestion: { sourceId: 's' },
        vehiclePosition: { vehicle: { id: `s:${id}` }, position: { latitude: 6.2, longitude: -75.5 } },
      })).finish();
      expect(() => decodeVehiclePosition(contracts, bytes, TOPIC)).toThrow(reason);
    },
  );
});

describe('GTFS de la ingesta como catalogo de la red (integracion network -> monitoring)', () => {
  const dir = resolve(BACKEND, 'ingestion/data/gtfs/alimentadoras-2026.12.1');
  const catalog = new GtfsDirectorySource(dir).current()!;
  /** El GTFS de la ingesta detras del puerto que en produccion lee de la base. */
  const repository = {
    activeFeeds: async () => [{ feedId: 'alimentadoras', version: catalog.version }],
    findRouteLines: async (ids: string[]) => ids.filter((id) => catalog.hasRoute(id)).map((routeId) => ({
      routeId,
      feedId: 'alimentadoras',
      version: catalog.version,
      shapes: new Map(catalog.routeMap(routeId)!.shapes.map((s) => [s.shapeId, s.points])),
      trips: new Map(parseCsv(readFileSync(resolve(dir, 'trips.txt'), 'utf8'))
        .filter((t) => t.route_id === routeId).map((t) => [t.trip_id, t.shape_id])),
    })),
  } as Partial<NetworkRepository> as NetworkRepository;
  const network = new NetworkModuleCatalogAdapter(new GetRouteLinesUseCase(repository), new ListActiveFeedsUseCase(repository));

  it('carga rutas, viajes y trazados del feed generado', () => {
    expect(catalog.summary).toEqual({
      version: 'alimentadoras-2026.12.1', routes: 5, trips: 5, shapes: 5, stops: 238,
    });
  });

  it('todos los paraderos de la 041 quedan MATCHED y el mensaje de la ingesta tambien', async () => {
    const enLa041 = new Set(parseCsv(readFileSync(resolve(dir, 'stop_times.txt'), 'utf8'))
      .filter((st) => st.trip_id === '90210_CIRCULAR').map((st) => st.stop_id));
    const stops = parseCsv(readFileSync(resolve(dir, 'stops.txt'), 'utf8')).filter((s) => enLa041.has(s.stop_id));
    expect(stops).toHaveLength(39);
    const saved: StateUpdate[] = [];
    const repo = {
      applyBatch: async (u: StateUpdate[]) => { saved.push(...u); return { applied: u.length, duplicates: 0, stale: 0 }; },
      list: async () => saved.map((u) => u.state),
      get: async () => null,
      purgeProcessedEvents: async () => 0,
    };
    const process = new ProcessVehiclePositionsUseCase(repo, network, { shapeToleranceM: 50, freshS: 180, staleS: 900 });
    const base = decodeVehiclePosition(contracts, fixture('vehicle_position_041.bin'), TOPIC);
    await process.execute(stops.map((s, i) => ({
      ...base, eventId: `${base.eventId.slice(0, -4)}${String(i).padStart(4, '0')}`,
      vehicleKey: `stop:${s.stop_id}`, lat: Number(s.stop_lat), lon: Number(s.stop_lon),
    })));
    await process.execute([base]);
    expect(saved.every((u) => u.state.matchStatus === 'MATCHED')).toBe(true);
    expect(Math.max(...saved.map((u) => u.state.shapeDistanceM!))).toBeLessThan(10);
  });

  it('arma un FeedMessage GTFS-RT que se vuelve a leer igual', () => {
    const e = decodeVehiclePosition(contracts, fixture('vehicle_position_041.bin'), TOPIC);
    const state: VehicleState = { ...e, vehicleId: null, tripStartDate: e.startDate, tripStartTime: e.startTime,
      matchStatus: 'MATCHED', matchConfidence: 1, shapeDistanceM: 0, lastSeenAt: e.eventTs,
      freshnessStatus: 'FRESH', lastEventId: e.eventId };
    const bytes = new ProtobufFeedEncoder(contracts).encode(buildVehiclePositionsFeed([state], new Date('2026-12-09T12:06:00Z')));
    const feed: any = contracts.feedMessage.toObject(contracts.feedMessage.decode(bytes), { enums: String, longs: Number });
    expect(feed.header).toEqual({ gtfsRealtimeVersion: '2.0', incrementality: 'FULL_DATASET', timestamp: 1796817960 });
    expect(feed.entity).toHaveLength(1);
    expect(feed.entity[0].vehicle.trip).toMatchObject({ tripId: '90210_CIRCULAR', routeId: '90210', startTime: '07:00:00' });
    expect(feed.entity[0].vehicle.vehicle.wheelchairAccessible).toBe('WHEELCHAIR_ACCESSIBLE');
  });
});
