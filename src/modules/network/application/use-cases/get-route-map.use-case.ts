import { Inject, Injectable } from '@nestjs/common';
import { NotFoundError } from '../../../../shared/domain/domain-error';
import { RouteMap } from '../../domain/entities/network-catalog.entity';
import { GTFS_FEED_SOURCE, GtfsFeedSource } from '../ports/gtfs-feed-source.port';

/** Trazados y paraderos de una ruta de la red vigente, para dibujarla en un mapa. */
@Injectable()
export class GetRouteMapUseCase {
  constructor(@Inject(GTFS_FEED_SOURCE) private readonly source: GtfsFeedSource) {}

  /** @throws NotFoundError si no hay GTFS cargado o la ruta no existe en el */
  execute(routeId: string): RouteMap {
    const map = this.source.current()?.routeMap(routeId);
    if (!map) throw new NotFoundError('Ruta no encontrada en la red vigente', { routeId });
    return map;
  }
}
