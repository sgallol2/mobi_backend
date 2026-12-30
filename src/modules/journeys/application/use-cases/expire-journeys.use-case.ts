import { Inject, Injectable } from '@nestjs/common';
import { JOURNEY_REPOSITORY, JourneyRepository } from '../ports/journey.repository';

/** Tiempo que se conserva un viaje sin iniciar, desde lo mas tardio entre la busqueda y la salida pedida. */
export const PLANNED_TTL_MS = 24 * 60 * 60 * 1000;
export const EXPIRE_BATCH = 500;

@Injectable()
export class ExpireJourneysUseCase {
  constructor(@Inject(JOURNEY_REPOSITORY) private readonly journeys: JourneyRepository) {}

  /** Expira por tandas todo lo vencido y devuelve cuantos viajes fueron. */
  async execute(now = new Date()): Promise<number> {
    const cutoff = new Date(now.getTime() - PLANNED_TTL_MS);
    let total = 0;
    let expired: number;
    do {
      expired = await this.journeys.expirePlanned(cutoff, EXPIRE_BATCH);
      total += expired;
    } while (expired === EXPIRE_BATCH);
    return total;
  }
}
