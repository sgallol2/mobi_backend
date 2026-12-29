import type {
  CandidateItinerary,
  CandidateLeg,
  JourneyWarning,
  ReviewedItinerary,
} from '../entities/itinerary.entity';

/** La misma pendiente maxima que usa OTP (no se puede cambiar por solicitud). */
export const MAX_SLOPE = 0.083;
/** El relieve tiene ~30 m de resolucion: medir en tramos mas cortos solo mide ruido. */
const SLOPE_WINDOW_M = 30;

export function isSteep(elevation: CandidateLeg['elevation']): boolean {
  let from = 0;
  for (let i = 1; i < elevation.length; i++) {
    const run = elevation[i][0] - elevation[from][0];
    if (run < SLOPE_WINDOW_M) continue;
    if (Math.abs(elevation[i][1] - elevation[from][1]) / run > MAX_SLOPE) return true;
    from = i;
  }
  return false;
}

function legWarnings(leg: CandidateLeg): JourneyWarning[] {
  if (leg.transit) return leg.accessibility.includes('UNKNOWN') ? ['ACCESSIBILITY_UNKNOWN'] : [];
  return isSteep(leg.elevation) ? ['STEEP_SLOPE_ESTIMATED'] : [];
}

/**
 * Post-proceso de lo que propone el motor. Sin acceso sin escalones no se filtra ni se advierte.
 * Con el: se descarta lo que se sabe no accesible y se advierte lo desconocido y las cuestas.
 */
export function reviewItineraries(
  candidates: CandidateItinerary[],
  stepFreeRequired: boolean,
): ReviewedItinerary[] {
  return candidates
    .filter((it) => !stepFreeRequired || !it.legs.some((l) => l.accessibility.includes('NOT_ACCESSIBLE')))
    .map((it) => {
      const legs = it.legs.map(({ transit, accessibility, elevation, ...leg }) => ({
        ...leg,
        warnings: stepFreeRequired ? legWarnings({ ...leg, transit, accessibility, elevation }) : [],
      }));
      return { ...it, legs, warnings: [...new Set(legs.flatMap((l) => l.warnings))] };
    });
}
