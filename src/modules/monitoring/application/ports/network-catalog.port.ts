import { NetworkSnapshot } from '../../domain/value-objects/network-snapshot.vo';

/** Puerto de salida hacia Gestion de la Red: la version vigente del GTFS (null si no hay). */
export interface NetworkCatalogPort {
  current(): NetworkSnapshot | null;
}

export const NETWORK_CATALOG = Symbol('NETWORK_CATALOG');
