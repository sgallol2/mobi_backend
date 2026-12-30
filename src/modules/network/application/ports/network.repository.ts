import type { RouteInfo, RouteMap } from '../../domain/entities/network-catalog.entity';
import type { RouteLine } from '../../domain/entities/route-line.entity';

/** Version vigente de un feed (metro, alimentadoras, integrados, buses). */
export interface ActiveFeed {
  feedId: string;
  version: string;
}

/**
 * Consultas sobre la red vigente guardada en la base. Es de solo lectura: las versiones se publican con
 * FeedVersionRepository.
 */
export interface NetworkRepository {
  activeFeeds(): Promise<ActiveFeed[]>;
  /** Rutas de todos los feeds, ordenadas por nombre corto. */
  listRoutes(): Promise<RouteInfo[]>;
  /** Trazados y paraderos de la ruta, o null si no existe. */
  findRouteMap(routeId: string): Promise<RouteMap | null>;
  /** Como findRouteMap, de todas las rutas y en el orden de listRoutes. */
  listRouteMaps(): Promise<RouteMap[]>;
  /** Trazados y viajes de esas rutas, sin paraderos. Las que no existen no salen. */
  findRouteLines(routeIds: string[]): Promise<RouteLine[]>;
}

export const NETWORK_REPOSITORY = Symbol('NETWORK_REPOSITORY');
