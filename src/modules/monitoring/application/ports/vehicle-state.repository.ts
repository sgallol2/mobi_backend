import { VehicleState } from '../../domain/entities/vehicle-state.entity';
import { MatchStatus } from '../../domain/value-objects/match-result.vo';

export interface BatchOutcome {
  /** Eventos nuevos que actualizaron vehicle_state. */
  applied: number;
  /** event_id ya procesados (reentregas de Kafka o reintentos de la ingesta). */
  duplicates: number;
  /** Eventos nuevos pero mas viejos que el estado guardado: se registran y no sobrescriben. */
  stale: number;
}

export interface StateUpdate {
  event: { eventId: string; topic: string };
  state: VehicleState;
}

export interface VehicleStateFilter {
  routeId?: string;
  matchStatus?: MatchStatus;
}

/** Puerto de salida: persistencia del estado operacional. applyBatch debe ser atomico. */
export interface VehicleStateRepository {
  /**
   * Por cada actualizacion: registra event_id como procesado; si es nuevo, guarda el estado
   * solo si event_ts es posterior al guardado para ese vehiculo.
   */
  applyBatch(updates: StateUpdate[]): Promise<BatchOutcome>;
  list(filter: VehicleStateFilter): Promise<VehicleState[]>;
  get(vehicleKey: string): Promise<VehicleState | null>;
  /** Olvida los event_id procesados antes de ese instante. Devuelve cuantos borro. */
  purgeProcessedEvents(before: Date): Promise<number>;
}

export const VEHICLE_STATE_REPOSITORY = Symbol('VEHICLE_STATE_REPOSITORY');
