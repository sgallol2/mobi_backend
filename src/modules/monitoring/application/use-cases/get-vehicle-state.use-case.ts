import { Inject, Injectable } from '@nestjs/common';
import { NotFoundError } from '../../../../shared/domain/domain-error';
import { VehicleState, withCurrentFreshness } from '../../domain/entities/vehicle-state.entity';
import { MONITORING_SETTINGS, MonitoringSettings } from '../monitoring-settings.token';
import { VEHICLE_STATE_REPOSITORY, VehicleStateRepository } from '../ports/vehicle-state.repository';

@Injectable()
export class GetVehicleStateUseCase {
  constructor(
    @Inject(VEHICLE_STATE_REPOSITORY) private readonly states: VehicleStateRepository,
    @Inject(MONITORING_SETTINGS) private readonly settings: MonitoringSettings,
  ) {}

  /** @throws NotFoundError si el vehiculo nunca ha reportado */
  async execute(vehicleKey: string, now: Date = new Date()): Promise<VehicleState> {
    const s = await this.states.get(vehicleKey);
    if (!s) throw new NotFoundError('Vehiculo sin estado registrado');
    return withCurrentFreshness(s, now, this.settings);
  }
}
