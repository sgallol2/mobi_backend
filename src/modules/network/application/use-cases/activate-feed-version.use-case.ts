import { Inject, Injectable } from '@nestjs/common';
import { ConflictError, UnprocessableError } from '../../../../shared/domain/domain-error';
import { isValidated } from '../../domain/entities/feed-version.entity';
import { FEED_VERSION_REPOSITORY, FeedVersionRepository } from '../ports/feed-version.repository';
import { requireVersion } from '../read-raw-feed';

/**
 * Paso 5. Publica la version preparada y aprobada por una persona. Si ya estaba activa no hace nada,
 * para que un reintento no falle.
 */
@Injectable()
export class ActivateFeedVersionUseCase {
  constructor(@Inject(FEED_VERSION_REPOSITORY) private readonly versions: FeedVersionRepository) {}

  async execute(feedId: string, versionName: string, approvedBy: string): Promise<{ activated: boolean }> {
    if (!approvedBy.trim() || approvedBy.length > 128) {
      throw new UnprocessableError('Falta quien aprueba la version (hasta 128 caracteres)');
    }
    const version = await requireVersion(this.versions, feedId, versionName);
    if (version.isActive) return { activated: false };
    if (!isValidated(version)) {
      throw new ConflictError('La version no ha pasado la validacion', { validationStatus: version.validationStatus });
    }
    const repeatedIds = await this.versions.idsUsedByOtherFeeds(feedId);
    if (repeatedIds.length) {
      throw new ConflictError('Otro feed activo ya usa esos ids', { repeatedIds: repeatedIds.slice(0, 20) });
    }
    await this.versions.activate(version, approvedBy.trim());
    return { activated: true };
  }
}
