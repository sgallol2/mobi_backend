import { Inject, Injectable } from '@nestjs/common';
import type { ValidationStatus } from '../../domain/entities/feed-version.entity';
import { FeedIssue, statusOf, validateFeed } from '../../domain/services/feed-validation';
import { FEED_VERSION_REPOSITORY, FeedVersionRepository } from '../ports/feed-version.repository';
import { GTFS_ARCHIVE_SOURCE, GtfsArchiveSource } from '../ports/gtfs-archive.port';
import { readRawFeed, requireVersion } from '../read-raw-feed';

/** Paso 2. Revisa el contenido del zip y guarda el resultado en la version. */
@Injectable()
export class ValidateFeedVersionUseCase {
  constructor(
    @Inject(GTFS_ARCHIVE_SOURCE) private readonly archives: GtfsArchiveSource,
    @Inject(FEED_VERSION_REPOSITORY) private readonly versions: FeedVersionRepository,
  ) {}

  async execute(feedId: string, versionName: string): Promise<{ status: ValidationStatus; issues: FeedIssue[] }> {
    const version = await requireVersion(this.versions, feedId, versionName);
    const issues = validateFeed(await readRawFeed(this.archives, version));
    const status = statusOf(issues);
    // La version activa ya se aprobo: revisarla de nuevo solo informa.
    if (!version.isActive) await this.versions.setValidation(version.feedVersionId, status);
    return { status, issues };
  }
}
