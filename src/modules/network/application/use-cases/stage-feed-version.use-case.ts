import { Inject, Injectable } from '@nestjs/common';
import { ConflictError } from '../../../../shared/domain/domain-error';
import { isValidated } from '../../domain/entities/feed-version.entity';
import { buildNetworkFeed } from '../../domain/services/network-feed.builder';
import { FEED_VERSION_REPOSITORY, FeedVersionRepository } from '../ports/feed-version.repository';
import { GTFS_ARCHIVE_SOURCE, GtfsArchiveSource } from '../ports/gtfs-archive.port';
import { readRawFeed, requireVersion } from '../read-raw-feed';

export interface StagedCounts {
  agencies: number;
  routes: number;
  shapes: number;
  stops: number;
  patterns: number;
  trips: number;
}

/** Paso 3. Carga la version en las tablas de preparacion. La red activa no cambia. */
@Injectable()
export class StageFeedVersionUseCase {
  constructor(
    @Inject(GTFS_ARCHIVE_SOURCE) private readonly archives: GtfsArchiveSource,
    @Inject(FEED_VERSION_REPOSITORY) private readonly versions: FeedVersionRepository,
  ) {}

  async execute(feedId: string, versionName: string): Promise<StagedCounts> {
    const version = await requireVersion(this.versions, feedId, versionName);
    if (!isValidated(version)) {
      throw new ConflictError('La version no ha pasado la validacion', { validationStatus: version.validationStatus });
    }
    const feed = buildNetworkFeed(await readRawFeed(this.archives, version));
    await this.versions.stage(version, feed);
    return {
      agencies: feed.agencies.length,
      routes: feed.routes.length,
      shapes: feed.shapes.length,
      stops: feed.stops.length,
      patterns: feed.patterns.length,
      trips: feed.trips.length,
    };
  }
}
