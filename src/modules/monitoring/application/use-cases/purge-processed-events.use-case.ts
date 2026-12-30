import { Inject, Injectable } from '@nestjs/common';
import { VEHICLE_STATE_REPOSITORY, VehicleStateRepository } from '../ports/vehicle-state.repository';

const DAY_MS = 24 * 60 * 60_000;

/**
 * Los event_id solo sirven mientras Kafka pueda reentregar el mensaje (72 h de retencion en AWS). Si uno mas
 * viejo volviera a llegar, tampoco cambiaria nada: vehicle_state no acepta posiciones anteriores a la guardada.
 */
export const PROCESSED_EVENT_RETENTION_DAYS = 7;

@Injectable()
export class PurgeProcessedEventsUseCase {
  constructor(@Inject(VEHICLE_STATE_REPOSITORY) private readonly states: VehicleStateRepository) {}

  execute(now: Date = new Date()): Promise<number> {
    return this.states.purgeProcessedEvents(new Date(now.getTime() - PROCESSED_EVENT_RETENTION_DAYS * DAY_MS));
  }
}
