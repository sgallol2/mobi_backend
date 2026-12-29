import { Inject, Injectable } from '@nestjs/common';
import { ConflictError } from '../../../../shared/domain/domain-error';
import { diffFeeds, FeedDiff } from '../../domain/services/feed-diff';
import { FEED_VERSION_REPOSITORY, FeedVersionRepository } from '../ports/feed-version.repository';
import { requireVersion } from '../read-raw-feed';

export interface FeedComparison extends FeedDiff {
  /** Version activa con la que se compara; null en la primera carga del feed. */
  activeVersion: string | null;
  /** Ids que ya usa otro feed: impiden activar. */
  repeatedIds: string[];
}

/** Paso 4. Compara lo preparado con lo activo, para que una persona lo apruebe o lo rechace. */
@Injectable()
export class DiffFeedVersionUseCase {
  constructor(@Inject(FEED_VERSION_REPOSITORY) private readonly versions: FeedVersionRepository) {}

  async execute(feedId: string, versionName: string, limit?: number): Promise<FeedComparison> {
    const version = await requireVersion(this.versions, feedId, versionName);
    if ((await this.versions.stagedVersionId(feedId)) !== version.feedVersionId) {
      throw new ConflictError('La version no esta preparada', { feedId, version: versionName });
    }
    const active = (await this.versions.list(feedId)).find((v) => v.isActive);
    return {
      activeVersion: active?.version ?? null,
      repeatedIds: await this.versions.idsUsedByOtherFeeds(feedId),
      ...diffFeeds(
        await this.versions.snapshot(feedId, 'active'),
        await this.versions.snapshot(feedId, 'staged'),
        limit,
      ),
    };
  }
}
