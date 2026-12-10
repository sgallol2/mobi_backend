export type FreshnessStatus = 'FRESH' | 'STALE' | 'OFFLINE';

export const FRESHNESS_STATUSES: readonly FreshnessStatus[] = ['FRESH', 'STALE', 'OFFLINE'];

export interface FreshnessThresholds {
  /** Hasta cuantos segundos sin reportar sigue FRESH. */
  freshS: number;
  /** Hasta cuantos segundos es STALE; despues, OFFLINE. */
  staleS: number;
}

/**
 * Umbrales por defecto calibrados con la telemetria de la Secretaria: los pings son eventos de
 * puerta con mediana de 71 s entre registros (p90 cercano a 3 min).
 */
export const DEFAULT_FRESHNESS: FreshnessThresholds = { freshS: 180, staleS: 900 };

export function freshnessOf(lastSeenAt: Date, now: Date, t: FreshnessThresholds): FreshnessStatus {
  const age = (now.getTime() - lastSeenAt.getTime()) / 1000;
  if (age <= t.freshS) return 'FRESH';
  if (age <= t.staleS) return 'STALE';
  return 'OFFLINE';
}
