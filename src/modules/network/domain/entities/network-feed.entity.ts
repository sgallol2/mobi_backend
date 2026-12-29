import type { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';
import type { TripStops } from '../services/route-patterns';

export type GtfsRow = Record<string, string>;

/** Un GTFS recien leido, sin interpretar. */
export interface RawFeed {
  files: ReadonlySet<string>;
  agencies: GtfsRow[];
  routes: GtfsRow[];
  shapes: GtfsRow[];
  stops: GtfsRow[];
  trips: GtfsRow[];
  /** stop_times.txt reducido al orden de paradas de cada viaje. */
  tripStops: TripStops;
}

export interface FeedAgency {
  agencyId: string;
  name: string;
  url: string;
  timezone: string;
  lang: string | null;
  phone: string | null;
}

export interface FeedRoute {
  routeId: string;
  agencyId: string;
  shortName: string | null;
  longName: string | null;
  desc: string | null;
  type: number;
  color: string | null;
  textColor: string | null;
  sortOrder: number | null;
}

export interface FeedShape {
  shapeId: string;
  points: LatLon[];
}

export interface FeedStop {
  stopId: string;
  code: string | null;
  name: string | null;
  desc: string | null;
  lat: number;
  lon: number;
  locationType: number;
  parentStation: string | null;
  wheelchairBoarding: number;
}

/** Lo que comparten los viajes de una ruta con el mismo sentido, trazado y paradas. */
export interface RoutePattern {
  routeId: string;
  directionId: number | null;
  shapeId: string | null;
  stopIds: readonly string[];
}

export interface FeedTrip {
  tripId: string;
  /** Posicion de su patron en NetworkFeed.patterns. */
  pattern: number;
  headsign: string | null;
  wheelchairAccessible: number;
}

/** Lo que la base guarda de un GTFS: sin horarios ni calendarios. */
export interface NetworkFeed {
  agencies: FeedAgency[];
  routes: FeedRoute[];
  shapes: FeedShape[];
  stops: FeedStop[];
  patterns: RoutePattern[];
  trips: FeedTrip[];
}
