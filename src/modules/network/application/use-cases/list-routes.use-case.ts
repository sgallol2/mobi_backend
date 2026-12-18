import { Inject, Injectable } from '@nestjs/common';
import { RouteInfo } from '../../domain/entities/network-catalog.entity';
import { GTFS_FEED_SOURCE, GtfsFeedSource } from '../ports/gtfs-feed-source.port';

export interface RouteList {
  /** feed_version del GTFS vigente, o null si no hay GTFS cargado. */
  version: string | null;
  routes: RouteInfo[];
}

/** Rutas de la red vigente (lista vacia si no hay GTFS cargado). */
@Injectable()
export class ListRoutesUseCase {
  constructor(@Inject(GTFS_FEED_SOURCE) private readonly source: GtfsFeedSource) {}

  execute(): RouteList {
    const catalog = this.source.current();
    return { version: catalog?.version ?? null, routes: catalog?.listRoutes() ?? [] };
  }
}
