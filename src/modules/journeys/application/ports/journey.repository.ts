import type { NewJourney } from '../../domain/entities/journey.entity';

export interface SavedJourney {
  journeyId: string;
  /** En el mismo orden que NewJourney.itineraries. */
  itineraryIds: string[];
}

export interface JourneyRepository {
  /** Guarda el viaje, sus restricciones y sus alternativas en una transaccion. */
  savePlanned(journey: NewJourney): Promise<SavedJourney>;
  /**
   * Pasa a EXPIRED hasta `limit` viajes PLANNED cuya busqueda y salida pedida son anteriores a `cutoff`, y borra
   * sus datos sensibles en la misma transaccion. Devuelve cuantos fueron; 0 si otro proceso lo esta haciendo.
   */
  expirePlanned(cutoff: Date, limit: number): Promise<number>;
}

export const JOURNEY_REPOSITORY = Symbol('JOURNEY_REPOSITORY');
