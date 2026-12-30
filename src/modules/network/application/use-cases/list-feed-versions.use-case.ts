import { Inject, Injectable } from '@nestjs/common';
import type { FeedVersion } from '../../domain/entities/feed-version.entity';
import { FEED_VERSION_REPOSITORY, FeedVersionRepository } from '../ports/feed-version.repository';

/** Versiones registradas, de un feed o de todos. */
@Injectable()
export class ListFeedVersionsUseCase {
  constructor(@Inject(FEED_VERSION_REPOSITORY) private readonly versions: FeedVersionRepository) {}

  execute(feedId?: string): Promise<FeedVersion[]> {
    return this.versions.list(feedId);
  }
}
