import { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';

/**
 * Lo minimo que Monitoreo necesita de una ruta del GTFS para emparejar posiciones.
 * Lo provee Gestion de la Red (modulo network); Monitoreo no depende de su modelo interno.
 */
export interface NetworkLine {
  /** Version vigente del GTFS de la ruta. */
  readonly version: string;
  /** shape_id -> puntos. Muchos viajes comparten un trazado. */
  readonly shapes: ReadonlyMap<string, readonly LatLon[]>;
  /** trip_id -> shape_id, o null si el viaje no tiene trazado. */
  readonly trips: ReadonlyMap<string, string | null>;
}

/** route_id -> ruta. Una ruta que no esta no existe en el GTFS vigente. */
export type NetworkSnapshot = ReadonlyMap<string, NetworkLine>;
