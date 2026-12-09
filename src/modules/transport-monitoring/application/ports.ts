import { NetworkCatalog } from '../domain/network-match';
import { VehiclePositionEvent, VehicleState } from '../domain/vehicle-state';

export interface StateUpdate {
  event: Pick<VehiclePositionEvent, 'eventId' | 'topic'>;
  state: VehicleState;
}

export interface BatchOutcome {
  /** Eventos nuevos que actualizaron vehicle_state. */
  applied: number;
  /** event_id ya procesados (reentregas de Kafka o reintentos de la ingesta). */
  duplicates: number;
  /** Eventos nuevos pero mas viejos que el estado guardado: se registran y no sobrescriben. */
  stale: number;
}

export interface VehicleStateFilter {
  routeId?: string;
  matchStatus?: string;
}

/** Puerto de persistencia. Debe aplicar el lote de forma atomica. */
export interface VehicleStateRepository {
  /**
   * Por cada actualizacion: registra event_id en processed_event; si es nuevo, guarda el estado
   * solo si event_ts es posterior al guardado para ese vehiculo.
   */
  applyBatch(updates: StateUpdate[]): Promise<BatchOutcome>;
  list(filter: VehicleStateFilter): Promise<VehicleState[]>;
  get(vehicleKey: string): Promise<VehicleState | null>;
}

/** Puerto hacia Gestion de la Red (hoy: GTFS en disco; despues: gRPC o cache). */
export interface NetworkReference {
  current(): NetworkCatalog | null;
}

export const VEHICLE_STATE_REPOSITORY = Symbol('VEHICLE_STATE_REPOSITORY');
export const NETWORK_REFERENCE = Symbol('NETWORK_REFERENCE');
export const MONITORING_SETTINGS = Symbol('MONITORING_SETTINGS');

export interface MonitoringSettings {
  shapeToleranceM: number;
  freshS: number;
  staleS: number;
}
