import { Inject, Injectable, Logger } from '@nestjs/common';
import { freshnessOf } from '../domain/freshness';
import { isValidCoordinate } from '../domain/geo';
import { matchToNetwork } from '../domain/network-match';
import { MonitoringFlag, VehiclePositionEvent, VehicleState } from '../domain/vehicle-state';
import {
  BatchOutcome,
  MONITORING_SETTINGS,
  MonitoringSettings,
  NETWORK_REFERENCE,
  NetworkReference,
  StateUpdate,
  VEHICLE_STATE_REPOSITORY,
  VehicleStateRepository,
} from './ports';

export interface ProcessOutcome extends BatchOutcome {
  /** Eventos descartados antes de persistir (coordenada invalida). */
  rejected: number;
}

/**
 * Caso de uso (flujo 6.3, paso 6): actualizar el estado operacional con un lote de posiciones.
 * Idempotente por event_id y protegido contra eventos fuera de orden (los aplica el repositorio
 * de forma atomica).
 */
@Injectable()
export class ProcessVehiclePositionsService {
  private readonly log = new Logger(ProcessVehiclePositionsService.name);
  private warnedVersions = new Set<string>();

  constructor(
    @Inject(VEHICLE_STATE_REPOSITORY) private readonly repo: VehicleStateRepository,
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
    const outcome = updates.length ? await this.repo.applyBatch(updates) : { applied: 0, duplicates: 0, stale: 0 };
    return { ...outcome, rejected };
  }

  private toState(ev: VehiclePositionEvent, net: ReturnType<NetworkReference['current']>, now: Date): VehicleState {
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
