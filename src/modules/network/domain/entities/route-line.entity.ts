import type { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';

/** Lo necesario para ubicar un vehiculo en una ruta: sus trazados y que viaje usa cada uno. */
export interface RouteLine {
  routeId: string;
  feedId: string;
  /** Version vigente de su feed. */
  version: string;
  /** shape_id -> puntos. */
  shapes: ReadonlyMap<string, readonly LatLon[]>;
  /** trip_id -> shape_id, o null si el viaje no tiene trazado. */
  trips: ReadonlyMap<string, string | null>;
}
