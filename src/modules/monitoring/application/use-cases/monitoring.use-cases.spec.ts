import { NotFoundError } from '../../../../shared/domain/domain-error';
import { VehicleState } from '../../domain/entities/vehicle-state.entity';
import { NetworkSnapshot } from '../../domain/value-objects/network-snapshot.vo';
import { VehiclePositionEvent } from '../../domain/value-objects/vehicle-position-event.vo';
import { NetworkCatalogPort } from '../ports/network-catalog.port';
import { BatchOutcome, StateUpdate, VehicleStateRepository } from '../ports/vehicle-state.repository';
import { GetVehiclePositionsFeedUseCase } from './get-vehicle-positions-feed.use-case';
import { GetVehicleStateUseCase } from './get-vehicle-state.use-case';
import { ListVehicleStatesUseCase } from './list-vehicle-states.use-case';
import { ProcessVehiclePositionsUseCase } from './process-vehicle-positions.use-case';
import { PurgeProcessedEventsUseCase } from './purge-processed-events.use-case';

/** Repositorio en memoria con la misma semantica que el de PostgreSQL. */
class InMemoryVehicleStateRepository implements VehicleStateRepository {
  processed = new Set<string>();
  states = new Map<string, VehicleState>();
  failNext = false;

  async applyBatch(updates: StateUpdate[]): Promise<BatchOutcome> {
    if (this.failNext) {
      this.failNext = false;
      throw new Error('base no disponible');
    }
    const out = { applied: 0, duplicates: 0, stale: 0 };
    for (const u of updates) {
      if (this.processed.has(u.event.eventId)) { out.duplicates++; continue; }
      this.processed.add(u.event.eventId);
      const prev = this.states.get(u.state.vehicleKey);
      if (prev && prev.eventTs >= u.state.eventTs) { out.stale++; continue; }
      this.states.set(u.state.vehicleKey, u.state);
      out.applied++;
    }
    return out;
  }
  async list() { return [...this.states.values()]; }
  async get(k: string) { return this.states.get(k) ?? null; }
  purgeProcessedEvents = jest.fn(async (_: Date) => 3);
}

const catalog: NetworkSnapshot = new Map([['90210', {
  version: 'alimentadoras-2026.12.1',
  shapes: new Map([['S', [[6.28, -75.55], [6.29, -75.55]]]]),
  trips: new Map([['90210_CIRCULAR', 'S']]),
}]]);
const linesOf = jest.fn(async (_: ReadonlySet<string>): Promise<NetworkSnapshot | null> => catalog);
const network: NetworkCatalogPort = { linesOf };
const settings = { shapeToleranceM: 50, freshS: 180, staleS: 900 };
const NOW = new Date('2026-12-09T12:10:00Z');

let n = 0;
function ev(o: Partial<VehiclePositionEvent> = {}): VehiclePositionEvent {
  n++;
  return {
    eventId: `00000000-0000-5000-8000-${String(n).padStart(12, '0')}`,
    topic: 'telemetry.vehicle-position',
    eventTs: new Date('2026-12-09T12:09:00Z'),
    vehicleKey: 'secretaria_aranjuez:6522',
    sourceId: 'secretaria_aranjuez',
    sourceVehicleId: '6522',
    sourceMode: 'REPLAY',
    ingestTs: NOW,
    gtfsVersion: 'alimentadoras-2026.12.1',
    label: 'EQR887',
    licensePlate: 'EQR887',
    wheelchairAccessible: 'WHEELCHAIR_ACCESSIBLE',
    routeId: '90210',
    tripId: '90210_CIRCULAR',
    directionId: 0,
    startDate: '20261209',
    startTime: '07:00:00',
    lat: 6.285,
    lon: -75.55,
    bearing: null,
    speedMps: 5,
    qualityFlags: [],
    ...o,
  };
}

describe('ProcessVehiclePositionsUseCase', () => {
  let repo: InMemoryVehicleStateRepository;
  let process: ProcessVehiclePositionsUseCase;
  beforeEach(() => {
    repo = new InMemoryVehicleStateRepository();
    process = new ProcessVehiclePositionsUseCase(repo, network, settings);
  });

  it('guarda el estado emparejado con el GTFS', async () => {
    const r = await process.execute([ev()], NOW);
    expect(r).toEqual({ applied: 1, duplicates: 0, stale: 0, rejected: 0 });
    const s = repo.states.get('secretaria_aranjuez:6522')!;
    expect(s.matchStatus).toBe('MATCHED');
    expect(s.tripId).toBe('90210_CIRCULAR');
    expect(s.tripStartTime).toBe('07:00:00');
    expect(s.wheelchairAccessible).toBe('WHEELCHAIR_ACCESSIBLE');
    expect(s.freshnessStatus).toBe('FRESH');
  });

  it('es idempotente: un event_id repetido no se aplica dos veces', async () => {
    const e = ev();
    await process.execute([e], NOW);
    const r = await process.execute([e], NOW);
    expect(r.duplicates).toBe(1);
    expect(r.applied).toBe(0);
  });

  it('un evento mas viejo no sobrescribe el estado mas reciente', async () => {
    await process.execute([ev({ eventTs: new Date('2026-12-09T12:06:00Z'), lat: 6.286 })], NOW);
    const r = await process.execute([ev({ eventTs: new Date('2026-12-09T12:04:00Z'), lat: 6.281 })], NOW);
    expect(r.stale).toBe(1);
    expect(repo.states.get('secretaria_aranjuez:6522')!.lat).toBe(6.286);
  });

  it('dentro de un lote queda la posicion mas reciente aunque llegue antes', async () => {
    await process.execute([
      ev({ eventTs: new Date('2026-12-09T12:07:00Z'), lat: 6.287 }),
      ev({ eventTs: new Date('2026-12-09T12:03:00Z'), lat: 6.283 }),
    ], NOW);
    expect(repo.states.get('secretaria_aranjuez:6522')!.lat).toBe(6.287);
  });

  it('fuera del trazado queda ROUTE_ONLY con OFF_SHAPE y conserva las banderas de la ingesta', async () => {
    await process.execute([ev({ lon: -75.545, qualityFlags: ['NO_DISPATCH'] })], NOW);
    const s = repo.states.get('secretaria_aranjuez:6522')!;
    expect(s.matchStatus).toBe('ROUTE_ONLY');
    expect(s.tripId).toBeNull();
    expect(s.qualityFlags).toEqual(['NO_DISPATCH', 'OFF_SHAPE']);
  });

  it('sin catalogo de la red marca NETWORK_UNAVAILABLE', async () => {
    const offline = new ProcessVehiclePositionsUseCase(repo, { linesOf: async () => null }, settings);
    await offline.execute([ev()], NOW);
    const s = repo.states.get('secretaria_aranjuez:6522')!;
    expect(s.matchStatus).toBe('UNMATCHED');
    expect(s.qualityFlags).toEqual(['NETWORK_UNAVAILABLE']);
  });

  it('pide a la red solo las rutas del lote, una vez por lote', async () => {
    linesOf.mockClear();
    await process.execute([ev(), ev({ vehicleKey: 's:9' }), ev({ routeId: null, tripId: null })], NOW);
    expect(linesOf.mock.calls).toEqual([[new Set(['90210'])]]);
  });

  it('rechaza coordenadas invalidas sin persistirlas', async () => {
    const r = await process.execute([ev({ lat: 0, lon: 0 })], NOW);
    expect(r.rejected).toBe(1);
    expect(repo.states.size).toBe(0);
  });

  it('rechaza un instante futuro, que congelaria el vehiculo, y admite un desfase de reloj', async () => {
    const future = ev({ eventTs: new Date('2027-12-09T12:09:00Z') });
    expect(await process.execute([future], NOW)).toMatchObject({ rejected: 1, applied: 0 });
    expect((await process.execute([ev({ eventTs: new Date('2026-12-09T12:14:00Z') })], NOW)).applied).toBe(1);
  });

  it('la purga olvida los eventos procesados hace mas de 7 dias', async () => {
    expect(await new PurgeProcessedEventsUseCase(repo).execute(NOW)).toBe(3);
    expect(repo.purgeProcessedEvents).toHaveBeenCalledWith(new Date('2026-12-02T12:10:00Z'));
  });

  it('si la base falla, el error sube (Kafka reentrega) y el reintento aplica el lote', async () => {
    const e = ev();
    repo.failNext = true;
    await expect(process.execute([e], NOW)).rejects.toThrow('base no disponible');
    expect((await process.execute([e], NOW)).applied).toBe(1);
  });
});

describe('consultas de Monitoreo', () => {
  const encode = jest.fn(() => new Uint8Array([1, 2, 3]));
  let repo: InMemoryVehicleStateRepository;
  let list: ListVehicleStatesUseCase;
  const later = new Date('2026-12-09T12:10:00Z');

  beforeEach(async () => {
    repo = new InMemoryVehicleStateRepository();
    list = new ListVehicleStatesUseCase(repo, settings);
    await new ProcessVehiclePositionsUseCase(repo, network, settings).execute([
      ev(),
      ev({ vehicleKey: 's:2', sourceVehicleId: '2', routeId: null, tripId: null }),
      ev({ vehicleKey: 's:3', sourceVehicleId: '3', eventTs: new Date('2026-12-09T11:00:00Z') }),
    ], NOW);
  });

  it('ListVehicleStates recalcula la frescura y filtra por ella', async () => {
    expect((await list.execute({ freshness: 'OFFLINE' }, later)).map((s) => s.vehicleKey)).toEqual(['s:3']);
  });

  it('GetVehicleState devuelve el estado o NotFoundError', async () => {
    const get = new GetVehicleStateUseCase(repo, settings);
    expect((await get.execute('s:3', later)).freshnessStatus).toBe('OFFLINE');
    await expect(get.execute('nadie', later)).rejects.toBeInstanceOf(NotFoundError);
  });

  it('el feed excluye UNMATCHED y OFFLINE, y en protobuf delega en el codificador', async () => {
    const feed = new GetVehiclePositionsFeedUseCase(list, { encode });
    const json = (await feed.execute('json', later)) as { entity: { id: string }[] };
    expect(json.entity.map((e) => e.id)).toEqual(['secretaria_aranjuez:6522']);
    await expect(feed.execute('protobuf', later)).resolves.toEqual(new Uint8Array([1, 2, 3]));
    expect(encode).toHaveBeenCalledWith(expect.objectContaining({ entity: [expect.objectContaining({ id: 'secretaria_aranjuez:6522' })] }));
  });
});
