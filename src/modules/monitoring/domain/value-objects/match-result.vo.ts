export type MatchStatus = 'MATCHED' | 'ROUTE_ONLY' | 'UNMATCHED';

export const MATCH_STATUSES: readonly MatchStatus[] = ['MATCHED', 'ROUTE_ONLY', 'UNMATCHED'];

/** Resultado de emparejar una posicion con el catalogo de la red. */
export interface MatchResult {
  status: MatchStatus;
  confidence: number;
  routeId: string | null;
  tripId: string | null;
  shapeDistanceM: number | null;
  flags: string[];
}
