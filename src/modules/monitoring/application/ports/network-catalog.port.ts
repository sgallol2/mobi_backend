import { NetworkSnapshot } from '../../domain/value-objects/network-snapshot.vo';

/** Puerto de salida hacia Gestion de la Red. */
export interface NetworkCatalogPort {
  /** Las rutas pedidas que existen en el GTFS vigente, o null si no hay ningun GTFS cargado. */
  linesOf(routeIds: ReadonlySet<string>): Promise<NetworkSnapshot | null>;
}

export const NETWORK_CATALOG = Symbol('NETWORK_CATALOG');
