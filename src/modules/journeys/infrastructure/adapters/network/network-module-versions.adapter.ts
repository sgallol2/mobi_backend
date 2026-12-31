import { Injectable } from '@nestjs/common';
import { ListActiveFeedsUseCase } from '../../../../network/application/use-cases/list-active-feeds.use-case';
import { NetworkVersionsPort } from '../../../application/ports/network-versions.port';

/** Adaptador del puerto hacia Gestion de la Red dentro del monolito. */
@Injectable()
export class NetworkModuleVersionsAdapter implements NetworkVersionsPort {
  constructor(private readonly listActiveFeeds: ListActiveFeedsUseCase) {}

  async activeVersions(): Promise<Record<string, string>> {
    const feeds = await this.listActiveFeeds.execute();
    return Object.fromEntries(feeds.map((f) => [f.feedId, f.version]));
  }
}
