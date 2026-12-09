import { Inject, Injectable, Logger } from '@nestjs/common';
import {
  BatchOutcome,
  MONITORING_SETTINGS,
  MonitoringFlag,
  MonitoringSettings,
  NETWORK_REFERENCE,
  NetworkCatalog,
  NetworkReference,
  StateUpdate,
  VEHICLE_STATE_STORE,
  VehiclePositionEvent,
  VehicleState,
  VehicleStateStore,
} from './monitoring.types';
import { freshnessOf, isValidCoordinate, matchToNetwork } from './network-match';

export interface ProcessOutcome extends BatchOutcome {
  /** Eventos descartados antes de persistir (coordenada invalida). */
  rejected: number;
}

/**
 * Estado operacional de la flota (seccion 3.3):
 * - handle(): aplica un lote de posiciones de Kafka (flujo 6.3, paso 6). Idempotente por
 *   event_id y protegido contra eventos fuera de orden (los aplica el repositorio de forma atomica).
 * - list() / get() / forRealtimeFeed(): consultas; la frescura se recalcula al leer.
 */
@Injectable()
export class VehiclePositionsService {
  private readonly log = new Logger(VehiclePositionsService.name);
  private readonly warnedVersions = new Set<string>();

  constructor(
    @Inject(VEHICLE_STATE_STORE) private readonly store: VehicleStateStore,
    @Inject(NETWORK_REFERENCE) private readonly network: NetworkReference,
    @Inject(MONITORING_SETTINGS) private readonly settings: MonitoringSettings,
  ) {}

  async handle(events: VehiclePositionEvent[], now: Date = new Date()): Promise<ProcessOutcome> {
    const net = this.network.current();
    const updates: StateUpdate[] = [];
    let rejected = 0;

    // Orden por instante: dentro del lote, el ultimo de cada vehiculo es el que queda.
    const ordered = [...events].sort((a, b) => a.eventTs.getTime() - b.eventTs.getTime());
    for (const ev of ordered) {
      if (!isValidCoordinate(ev.lat, ev.lon)) {
        rejected++;
        continue;
      }
      if (net && ev.gtfsVersion && ev.gtfsVersion !== net.version && !this.warnedVersions.has(ev.gtfsVersion)) {
        this.warnedVersions.add(ev.gtfsVersion);
        this.log.warn(`Evento con gtfs_version=${ev.gtfsVersion}; catalogo cargado=${net.version}`);
      }
      updates.push({ event: ev, state: this.toState(ev, net, now) });
    }
    const outcome = updates.length ? await this.store.applyBatch(updates) : { applied: 0, duplicates: 0, stale: 0 };
    return { ...outcome, rejected };
  }

  async list(filter: { routeId?: string; matchStatus?: string; freshness?: string }, now = new Date()): Promise<VehicleState[]> {
    const rows = (await this.store.list(filter)).map((s) => this.withFreshness(s, now));
    return filter.freshness ? rows.filter((s) => s.freshnessStatus === filter.freshness) : rows;
  }

  async get(vehicleKey: string, now = new Date()): Promise<VehicleState | null> {
    const s = await this.store.get(vehicleKey);
    return s ? this.withFreshness(s, now) : null;
  }

  /** Vehiculos para el feed GTFS-RT: con ruta del GTFS y que no esten OFFLINE. */
  async forRealtimeFeed(now = new Date()): Promise<VehicleState[]> {
    return (await this.list({}, now)).filter(
      (s) => s.matchStatus !== 'UNMATCHED' && s.freshnessStatus !== 'OFFLINE',
    );
  }

  private withFreshness(s: VehicleState, now: Date): VehicleState {
    return { ...s, freshnessStatus: freshnessOf(s.lastSeenAt, now, this.settings) };
  }

  private toState(ev: VehiclePositionEvent, net: NetworkCatalog | null, now: Date): VehicleState {
    const m = matchToNetwork(ev, net, this.settings.shapeToleranceM);
    const flags = [...new Set([...ev.qualityFlags, ...m.flags])];
    if (!net && ev.routeId) flags.push(MonitoringFlag.NETWORK_UNAVAILABLE);
    const tripMatched = m.status === 'MATCHED';
    return {
      vehicleKey: ev.vehicleKey,
      sourceId: ev.sourceId,
      sourceVehicleId: ev.sourceVehicleId,
      vehicleId: null, // homologacion con el catalogo de flota de Red: pendiente
      label: ev.label ?? ev.licensePlate,
      wheelchairAccessible: ev.wheelchairAccessible,
      routeId: m.routeId,
      directionId: m.routeId ? ev.directionId : null,
      tripId: m.tripId,
      tripStartDate: tripMatched ? ev.startDate : null,
      tripStartTime: tripMatched ? ev.startTime : null,
      matchStatus: m.status,
      matchConfidence: m.confidence,
      shapeDistanceM: m.shapeDistanceM,
      lat: ev.lat,
      lon: ev.lon,
      bearing: ev.bearing,
      speedMps: ev.speedMps,
      eventTs: ev.eventTs,
      ingestTs: ev.ingestTs,
      lastSeenAt: ev.eventTs,
      freshnessStatus: freshnessOf(ev.eventTs, now, this.settings),
      sourceMode: ev.sourceMode,
      qualityFlags: flags,
      lastEventId: ev.eventId,
      gtfsVersion: ev.gtfsVersion,
    };
  }
}
