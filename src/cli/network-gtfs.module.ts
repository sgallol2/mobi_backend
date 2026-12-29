import { Module } from '@nestjs/common';
import { TypeOrmModule } from '@nestjs/typeorm';
import { FEED_VERSION_REPOSITORY } from '../modules/network/application/ports/feed-version.repository';
import { GTFS_ARCHIVE_SOURCE } from '../modules/network/application/ports/gtfs-archive.port';
import { ActivateFeedVersionUseCase } from '../modules/network/application/use-cases/activate-feed-version.use-case';
import { DiffFeedVersionUseCase } from '../modules/network/application/use-cases/diff-feed-version.use-case';
import { ListFeedVersionsUseCase } from '../modules/network/application/use-cases/list-feed-versions.use-case';
import { RegisterFeedVersionUseCase } from '../modules/network/application/use-cases/register-feed-version.use-case';
import { StageFeedVersionUseCase } from '../modules/network/application/use-cases/stage-feed-version.use-case';
import { ValidateFeedVersionUseCase } from '../modules/network/application/use-cases/validate-feed-version.use-case';
import { GtfsZipSource } from '../modules/network/infrastructure/adapters/gtfs-zip/gtfs-zip.source';
import { PostgresFeedVersionRepository } from '../modules/network/infrastructure/adapters/postgres/postgres-feed-version.repository';
import { NetworkGtfsCli } from '../modules/network/presentation/cli/network-gtfs.cli';

/**
 * Carga del GTFS estatico en la base (npm run network:gtfs). Va aparte de NetworkModule: el comando solo
 * necesita la base y no levanta el API, Kafka ni el catalogo en memoria.
 */
@Module({
  imports: [
    TypeOrmModule.forRootAsync({
      useFactory: () => ({ type: 'postgres' as const, url: process.env.DATABASE_URL, retryAttempts: 1 }),
    }),
  ],
  providers: [
    { provide: GTFS_ARCHIVE_SOURCE, useClass: GtfsZipSource },
    { provide: FEED_VERSION_REPOSITORY, useClass: PostgresFeedVersionRepository },
    RegisterFeedVersionUseCase,
    ValidateFeedVersionUseCase,
    StageFeedVersionUseCase,
    DiffFeedVersionUseCase,
    ActivateFeedVersionUseCase,
    ListFeedVersionsUseCase,
    NetworkGtfsCli,
  ],
})
export class NetworkGtfsModule {}
