import { Inject, Injectable } from '@nestjs/common';
import { NotFoundError } from '../../../../shared/domain/domain-error';
import { RouteMap } from '../../domain/entities/network-catalog.entity';
import { NETWORK_REPOSITORY, NetworkRepository } from '../ports/network.repository';

/** Trazados y paraderos de una ruta de la red vigente, para dibujarla en un mapa. */
@Injectable()
export class GetRouteMapUseCase {
  constructor(@Inject(NETWORK_REPOSITORY) private readonly network: NetworkRepository) {}

  /** @throws NotFoundError si la ruta no existe en la red vigente */
  async execute(routeId: string): Promise<RouteMap> {
    const map = await this.network.findRouteMap(routeId);
    if (!map) throw new NotFoundError('Ruta no encontrada en la red vigente', { routeId });
    return map;
  }
}
