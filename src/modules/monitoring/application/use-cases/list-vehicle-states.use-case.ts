import { Inject, Injectable } from '@nestjs/common';
import { VehicleState, withCurrentFreshness } from '../../domain/entities/vehicle-state.entity';
import { FreshnessStatus } from '../../domain/value-objects/freshness.vo';
import { MONITORING_SETTINGS, MonitoringSettings } from '../monitoring-settings.token';
import { VEHICLE_STATE_REPOSITORY, VehicleStateFilter, VehicleStateRepository } from '../ports/vehicle-state.repository';

/** Estado operacional de la flota, con la frescura recalculada al momento de consultar. */
@Injectable()
export class ListVehicleStatesUseCase {
  constructor(
    @Inject(VEHICLE_STATE_REPOSITORY) private readonly states: VehicleStateRepository,
    @Inject(MONITORING_SETTINGS) private readonly settings: MonitoringSettings,
  ) {}

  async execute(
    filter: VehicleStateFilter & { freshness?: FreshnessStatus } = {},
    now: Date = new Date(),
  ): Promise<VehicleState[]> {
    const { freshness, ...stored } = filter;
    const rows = (await this.states.list(stored)).map((s) => withCurrentFreshness(s, now, this.settings));
    return freshness ? rows.filter((s) => s.freshnessStatus === freshness) : rows;
  }
}
