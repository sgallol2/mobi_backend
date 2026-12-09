import { Inject, Injectable } from '@nestjs/common';
import { freshnessOf } from '../domain/freshness';
import { VehicleState } from '../domain/vehicle-state';
import {
  MONITORING_SETTINGS,
  MonitoringSettings,
  VEHICLE_STATE_REPOSITORY,
  VehicleStateFilter,
  VehicleStateRepository,
} from './ports';

/** Consultas de estado: la frescura se recalcula al leer, no depende de cuando se escribio. */
@Injectable()
export class VehicleQueryService {
  constructor(
    @Inject(VEHICLE_STATE_REPOSITORY) private readonly repo: VehicleStateRepository,
    @Inject(MONITORING_SETTINGS) private readonly settings: MonitoringSettings,
  ) {}

  async list(filter: VehicleStateFilter & { freshness?: string }, now = new Date()): Promise<VehicleState[]> {
    const rows = (await this.repo.list(filter)).map((s) => this.withFreshness(s, now));
    return filter.freshness ? rows.filter((s) => s.freshnessStatus === filter.freshness) : rows;
  }

  async get(vehicleKey: string, now = new Date()): Promise<VehicleState | null> {
    const s = await this.repo.get(vehicleKey);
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
}
