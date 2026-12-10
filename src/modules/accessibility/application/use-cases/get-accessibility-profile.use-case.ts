import { Inject, Injectable } from '@nestjs/common';
import { NotFoundError } from '../../../../shared/domain/domain-error';
import { AccessibilityProfile } from '../../domain/entities/accessibility-profile.entity';
import { ACCESSIBILITY_QUERIES, AccessibilityQueries } from '../ports/accessibility-queries.port';

@Injectable()
export class GetAccessibilityProfileUseCase {
  constructor(@Inject(ACCESSIBILITY_QUERIES) private readonly queries: AccessibilityQueries) {}

  /** Sin perfil = la persona no declaro necesidades (no significa "accesible"). */
  async execute(userId: string): Promise<AccessibilityProfile> {
    const profile = await this.queries.findProfile(userId);
    if (!profile) throw new NotFoundError('No hay perfil de accesibilidad declarado');
    return profile;
  }
}
