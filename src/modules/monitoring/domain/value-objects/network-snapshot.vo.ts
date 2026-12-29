import { LatLon } from '../../../../shared/domain/value-objects/geo-point.vo';

/**
 * Lo minimo que Monitoreo necesita de una version del GTFS para emparejar posiciones.
 * Lo provee Gestion de la Red (modulo network); Monitoreo no depende de su modelo interno.
 */
export interface NetworkSnapshot {
  readonly version: string;
  hasRoute(routeId: string): boolean;
  /** route_id del viaje, o null si el viaje no existe. */
  routeOfTrip(tripId: string): string | null;
  /** Trazado del viaje, o null si no tiene. Los viajes del mismo trazado devuelven el mismo arreglo. */
  shapeOfTrip(tripId: string): readonly LatLon[] | null;
  /** Viajes de la ruta, para buscar el trazado mas cercano si el evento no trae viaje. */
  tripsOfRoute(routeId: string): readonly string[];
}
