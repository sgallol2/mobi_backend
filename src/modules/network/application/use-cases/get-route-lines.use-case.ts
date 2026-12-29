import { Inject, Injectable } from '@nestjs/common';
import { RouteLine } from '../../domain/entities/route-line.entity';
import { NETWORK_REPOSITORY, NetworkRepository } from '../ports/network.repository';

/** API publica del modulo: trazados y viajes de esas rutas. Las que no existen no salen. */
@Injectable()
export class GetRouteLinesUseCase {
  constructor(@Inject(NETWORK_REPOSITORY) private readonly network: NetworkRepository) {}

  execute(routeIds: string[]): Promise<RouteLine[]> {
    return routeIds.length ? this.network.findRouteLines(routeIds) : Promise.resolve([]);
  }
}
