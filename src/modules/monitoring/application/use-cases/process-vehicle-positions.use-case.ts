import { Inject, Injectable, Logger } from '@nestjs/common';
import { isValidCoordinate } from '../../../../shared/domain/value-objects/geo-point.vo';
import { createVehicleState } from '../../domain/entities/vehicle-state.entity';
import { matchToNetwork } from '../../domain/services/network-match';
import { VehiclePositionEvent } from '../../domain/value-objects/vehicle-position-event.vo';
import { MONITORING_SETTINGS, MonitoringSettings } from '../monitoring-settings.token';
import { NETWORK_CATALOG, NetworkCatalogPort } from '../ports/network-catalog.port';
import {
  BatchOutcome,
  StateUpdate,
  VEHICLE_STATE_REPOSITORY,
  VehicleStateRepository,
} from '../ports/vehicle-state.repository';

export interface ProcessVehiclePositionsResult extends BatchOutcome {
  /** Eventos descartados antes de persistir (coordenada invalida o instante futuro). */
  rejected: number;
}

/** Desfase de reloj admitido. Con un instante futuro el vehiculo quedaria congelado hasta esa fecha. */
const MAX_FUTURE_MS = 5 * 60_000;

/**
 * Aplica un lote de posiciones de la telemetria (flujo 6.3, paso 6). Idempotente por event_id y
 * protegido contra eventos fuera de orden (lo garantiza el repositorio de forma atomica).
 */
@Injectable()
export class ProcessVehiclePositionsUseCase {
  private readonly log = new Logger(ProcessVehiclePositionsUseCase.name);
  private readonly warnedVersions = new Set<string>();

  constructor(
    @Inject(VEHICLE_STATE_REPOSITORY) private readonly states: VehicleStateRepository,
    @Inject(NETWORK_CATALOG) private readonly network: NetworkCatalogPort,
    @Inject(MONITORING_SETTINGS) private readonly settings: MonitoringSettings,
  ) {}

  async execute(events: VehiclePositionEvent[], now: Date = new Date()): Promise<ProcessVehiclePositionsResult> {
    const routeIds = new Set(events.flatMap((e) => e.routeId ?? []));
    const net = await this.network.linesOf(routeIds);
    const updates: StateUpdate[] = [];
    let rejected = 0;

    // Orden por instante: dentro del lote, el ultimo de cada vehiculo es el que queda.
    const ordered = [...events].sort((a, b) => a.eventTs.getTime() - b.eventTs.getTime());
    for (const ev of ordered) {
      if (!isValidCoordinate(ev.lat, ev.lon) || ev.eventTs.getTime() - now.getTime() > MAX_FUTURE_MS) {
        rejected++;
        continue;
      }
      const version = ev.routeId ? net?.get(ev.routeId)?.version : undefined;
      if (version && ev.gtfsVersion && ev.gtfsVersion !== version && !this.warnedVersions.has(ev.gtfsVersion)) {
        this.warnedVersions.add(ev.gtfsVersion);
        this.log.warn(`Evento con gtfs_version=${ev.gtfsVersion}; version vigente de la ruta ${ev.routeId}=${version}`);
      }
      const match = matchToNetwork(ev, net, this.settings.shapeToleranceM);
      const state = createVehicleState(ev, match, { networkAvailable: net !== null, now, freshness: this.settings });
      updates.push({ event: ev, state });
    }
    const outcome = updates.length ? await this.states.applyBatch(updates) : { applied: 0, duplicates: 0, stale: 0 };
    return { ...outcome, rejected };
  }
}
