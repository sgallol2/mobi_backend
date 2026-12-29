import { Inject, Injectable } from '@nestjs/common';
import { ActiveFeed, NETWORK_REPOSITORY, NetworkRepository } from '../ports/network.repository';

/** API publica del modulo: version vigente de cada feed. Sirve para saber si la red cambio. */
@Injectable()
export class ListActiveFeedsUseCase {
  constructor(@Inject(NETWORK_REPOSITORY) private readonly network: NetworkRepository) {}

  execute(): Promise<ActiveFeed[]> {
    return this.network.activeFeeds();
  }
}
