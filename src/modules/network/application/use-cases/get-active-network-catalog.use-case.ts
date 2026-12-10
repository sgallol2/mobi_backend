import { Inject, Injectable } from '@nestjs/common';
import { NetworkCatalog } from '../../domain/entities/network-catalog.entity';
import { GTFS_FEED_SOURCE, GtfsFeedSource } from '../ports/gtfs-feed-source.port';

/** API publica del modulo: el catalogo de la red vigente (null si no hay GTFS cargado). */
@Injectable()
export class GetActiveNetworkCatalogUseCase {
  constructor(@Inject(GTFS_FEED_SOURCE) private readonly source: GtfsFeedSource) {}

  execute(): NetworkCatalog | null {
    return this.source.current();
  }
}
