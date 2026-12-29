import { Inject, Injectable } from '@nestjs/common';
import { RouteMap } from '../../domain/entities/network-catalog.entity';
import { NETWORK_REPOSITORY, NetworkRepository } from '../ports/network.repository';

/** Trazados y paraderos de todas las rutas vigentes, para dibujar la red completa. */
@Injectable()
export class ListRouteMapsUseCase {
  constructor(@Inject(NETWORK_REPOSITORY) private readonly network: NetworkRepository) {}

  execute(): Promise<RouteMap[]> {
    return this.network.listRouteMaps();
  }
}
