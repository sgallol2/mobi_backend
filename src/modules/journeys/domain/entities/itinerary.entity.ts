export type Accessibility = 'UNKNOWN' | 'ACCESSIBLE' | 'NOT_ACCESSIBLE';

export type JourneyWarning = 'ACCESSIBILITY_UNKNOWN' | 'STEEP_SLOPE_ESTIMATED';

export interface LegPlace {
  name: string;
  lat: number;
  lon: number;
}

export interface LegRoute {
  /** Sin el prefijo de feed de OTP: es el route_id que usa network. */
  routeId: string;
  shortName: string | null;
  longName: string | null;
  color: string | null;
}

export interface Leg {
  mode: string;
  start: string;
  end: string;
  distanceM: number;
  from: LegPlace;
  to: LegPlace;
  route: LegRoute | null;
  /** Trazado del tramo (polyline codificada, precision 5), solo entre subida y bajada. */
  geometry: string;
}

/** Tramo tal como lo propone el motor, con lo que hace falta para revisarlo. */
export interface CandidateLeg extends Leg {
  transit: boolean;
  /** Del viaje y de las paradas de subida y bajada; vacio en tramos a pie. */
  accessibility: Accessibility[];
  /** Perfil de altura de un tramo a pie, en orden: [metros desde el inicio, altura]. */
  elevation: readonly (readonly [number, number])[];
}

export interface CandidateItinerary {
  start: string;
  end: string;
  durationS: number;
  walkDistanceM: number;
  transfers: number;
  legs: CandidateLeg[];
}

export interface ReviewedItinerary extends Omit<CandidateItinerary, 'legs'> {
  warnings: JourneyWarning[];
  legs: (Leg & { warnings: JourneyWarning[] })[];
}
