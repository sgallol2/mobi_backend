import type { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';
import type { ReviewedItinerary } from './itinerary.entity';

/** Copia de las necesidades con que se planifico. Es dato sensible: nunca sale a Kafka. */
export interface ConstraintSnapshot {
  /** false si la persona no habia declarado un perfil. */
  profileApplied: boolean;
  stepFreeRequired: boolean;
  maxSlopePct: number | null;
  maxWalkM: number | null;
  transferTimeFactor: number | null;
}

/** Viaje planificado y aun sin iniciar. Las alternativas van en el orden en que se muestran. */
export interface NewJourney {
  userId: string;
  origin: LatLon;
  destination: LatLon;
  requestedTime: Date;
  /** Version vigente de cada feed en network al planificar, p. ej. { metro: 'metro-2025-ext-2026.12.2' }. */
  gtfsVersions: Record<string, string>;
  constraints: ConstraintSnapshot;
  itineraries: ReviewedItinerary[];
}
