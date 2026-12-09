import { NetworkCatalog } from '../domain/network-match';
import { VehiclePositionEvent, VehicleState } from '../domain/vehicle-state';
import { BatchOutcome, NetworkReference, StateUpdate, VehicleStateRepository } from './ports';
import { ProcessVehiclePositionsService } from './process-vehicle-positions.service';
import { VehicleQueryService } from './vehicle-query.service';

/** Repositorio en memoria con la misma semantica que el de PostgreSQL. */
class InMemoryRepo implements VehicleStateRepository {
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
}

const catalog: NetworkCatalog = {
  version: '041-kml-2026.12.0',
  hasRoute: (r) => r === '90210',
  routeOfTrip: (t) => (t === '90210_CIRCULAR' ? '90210' : null),
  shapeOfTrip: () => [[6.28, -75.55], [6.29, -75.55]],
  tripsOfRoute: () => ['90210_CIRCULAR'],
};
const network: NetworkReference = { current: () => catalog };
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
    gtfsVersion: '041-kml-2026.12.0',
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

describe('ProcessVehiclePositionsService', () => {
  let repo: InMemoryRepo;
  let svc: ProcessVehiclePositionsService;
  beforeEach(() => {
    repo = new InMemoryRepo();
    svc = new ProcessVehiclePositionsService(repo, network, settings);
  });

  it('guarda el estado emparejado con el GTFS', async () => {
    const r = await svc.handle([ev()], NOW);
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
    await svc.handle([e], NOW);
    const r = await svc.handle([e], NOW);
    expect(r.duplicates).toBe(1);
    expect(r.applied).toBe(0);
  });

  it('un evento mas viejo no sobrescribe el estado mas reciente', async () => {
    await svc.handle([ev({ eventTs: new Date('2026-12-09T12:06:00Z'), lat: 6.286 })], NOW);
    const r = await svc.handle([ev({ eventTs: new Date('2026-12-09T12:04:00Z'), lat: 6.281 })], NOW);
    expect(r.stale).toBe(1);
    expect(repo.states.get('secretaria_aranjuez:6522')!.lat).toBe(6.286);
  });

  it('dentro de un lote queda la posicion mas reciente aunque llegue antes', async () => {
    await svc.handle([
      ev({ eventTs: new Date('2026-12-09T12:07:00Z'), lat: 6.287 }),
      ev({ eventTs: new Date('2026-12-09T12:03:00Z'), lat: 6.283 }),
    ], NOW);
    expect(repo.states.get('secretaria_aranjuez:6522')!.lat).toBe(6.287);
  });

  it('fuera del trazado queda ROUTE_ONLY con OFF_SHAPE y conserva las banderas de la ingesta', async () => {
    await svc.handle([ev({ lon: -75.545, qualityFlags: ['NO_DISPATCH'] })], NOW);
    const s = repo.states.get('secretaria_aranjuez:6522')!;
    expect(s.matchStatus).toBe('ROUTE_ONLY');
    expect(s.tripId).toBeNull();
    expect(s.qualityFlags).toEqual(['NO_DISPATCH', 'OFF_SHAPE']);
  });

  it('rechaza coordenadas invalidas sin persistirlas', async () => {
    const r = await svc.handle([ev({ lat: 0, lon: 0 })], NOW);
    expect(r.rejected).toBe(1);
    expect(repo.states.size).toBe(0);
  });

  it('si la base falla, el error sube (Kafka reentrega) y el reintento aplica el lote', async () => {
    const e = ev();
    repo.failNext = true;
    await expect(svc.handle([e], NOW)).rejects.toThrow('base no disponible');
    expect((await svc.handle([e], NOW)).applied).toBe(1);
  });

  it('las consultas recalculan la frescura y el feed excluye UNMATCHED y OFFLINE', async () => {
    await svc.handle([
      ev(),
      ev({ vehicleKey: 's:2', sourceVehicleId: '2', routeId: null, tripId: null }),
      ev({ vehicleKey: 's:3', sourceVehicleId: '3', eventTs: new Date('2026-12-09T11:00:00Z') }),
    ], NOW);
    const q = new VehicleQueryService(repo, settings);
    const later = new Date('2026-12-09T12:10:00Z');
    expect((await q.get('s:3', later))!.freshnessStatus).toBe('OFFLINE');
    expect((await q.forRealtimeFeed(later)).map((s) => s.vehicleKey)).toEqual(['secretaria_aranjuez:6522']);
  });
});
