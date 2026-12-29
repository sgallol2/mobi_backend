import { Inject, Injectable } from '@nestjs/common';
import { RouteInfo } from '../../domain/entities/network-catalog.entity';
import { ActiveFeed, NETWORK_REPOSITORY, NetworkRepository } from '../ports/network.repository';

export interface RouteList {
  /** Versiones vigentes unidas con "+": cambia si cambia cualquiera. Null si no hay GTFS cargado. */
  version: string | null;
  feeds: ActiveFeed[];
  routes: RouteInfo[];
}

/** Rutas de la red vigente (lista vacia si no hay GTFS cargado). */
@Injectable()
export class ListRoutesUseCase {
  constructor(@Inject(NETWORK_REPOSITORY) private readonly network: NetworkRepository) {}

  async execute(): Promise<RouteList> {
    const [feeds, routes] = await Promise.all([this.network.activeFeeds(), this.network.listRoutes()]);
    return { version: feeds.map((f) => f.version).join('+') || null, feeds, routes };
  }
}
