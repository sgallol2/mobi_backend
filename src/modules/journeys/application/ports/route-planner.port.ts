import type { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';
import type { CandidateItinerary } from '../../domain/entities/itinerary.entity';

export interface PlanRequest {
  origin: LatLon;
  destination: LatLon;
  departure: Date;
  wheelchair: boolean;
}

/**
 * Motor de planificacion. Lanza UnavailableError si no responde o esta ocupado, y
 * UnprocessableError si el origen o el destino quedan fuera de su mapa.
 */
export interface RoutePlanner {
  plan(request: PlanRequest): Promise<CandidateItinerary[]>;
}

export const ROUTE_PLANNER = Symbol('ROUTE_PLANNER');
