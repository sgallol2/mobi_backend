import { Inject, Injectable } from '@nestjs/common';
import { ConflictError, UnprocessableError } from '../../../../shared/domain/domain-error';
import type { FeedVersion } from '../../domain/entities/feed-version.entity';
import { FEED_VERSION_REPOSITORY, FeedVersionRepository } from '../ports/feed-version.repository';
import { GTFS_ARCHIVE_SOURCE, GtfsArchive, GtfsArchiveSource } from '../ports/gtfs-archive.port';

export interface RegisterFeedVersionInput {
  feedId: string;
  sourceUri: string;
  /** Sin ella se usa feed_version de feed_info.txt. */
  version?: string;
  /** Checksum que debe tener el zip, p. ej. el de infra/otp/versions.json. */
  expectedChecksum?: string;
}

/** Paso 1. Registra el zip como version inactiva. Repetirlo con el mismo zip no cambia nada. */
@Injectable()
export class RegisterFeedVersionUseCase {
  constructor(
    @Inject(GTFS_ARCHIVE_SOURCE) private readonly archives: GtfsArchiveSource,
    @Inject(FEED_VERSION_REPOSITORY) private readonly versions: FeedVersionRepository,
  ) {}

  async execute(input: RegisterFeedVersionInput): Promise<{ version: FeedVersion; created: boolean }> {
    const { feedId, sourceUri, expectedChecksum } = input;
    if (!/^[a-z][a-z0-9-]{0,31}$/.test(feedId)) {
      throw new UnprocessableError('El feed debe ir en minusculas, con letras, numeros o guiones', { feedId });
    }
    const archive = await this.archives.open(sourceUri);
    const { checksum } = archive;
    if (expectedChecksum && expectedChecksum.toLowerCase() !== checksum) {
      throw new ConflictError('El zip no tiene el checksum esperado', { expected: expectedChecksum, actual: checksum });
    }
    const version = input.version || (await publishedVersion(archive));
    if (!version || version.length > 64) {
      throw new UnprocessableError('Falta la version: el zip no la trae en feed_info.txt o es muy larga', { version });
    }

    const sameZip = await this.versions.findByChecksum(checksum);
    if (sameZip) {
      if (sameZip.feedId !== feedId || sameZip.version !== version) {
        throw new ConflictError('Ese zip ya esta registrado con otro nombre', {
          feedId: sameZip.feedId,
          version: sameZip.version,
        });
      }
      if (sameZip.sourceUri !== sourceUri) await this.versions.setSource(sameZip.feedVersionId, sourceUri);
      return { version: { ...sameZip, sourceUri }, created: false };
    }
    if (await this.versions.find(feedId, version)) {
      throw new ConflictError('Esa version ya existe con otro zip: publica una version nueva', { feedId, version });
    }
    return { version: await this.versions.add({ feedId, version, sourceUri, checksum }), created: true };
  }
}

async function publishedVersion(archive: GtfsArchive): Promise<string> {
  for await (const row of archive.rows('feed_info.txt', ['feed_version'])) return row.feed_version;
  return '';
}
