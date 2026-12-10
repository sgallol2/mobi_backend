import { Inject, Injectable } from '@nestjs/common';
import { ACCESSIBILITY_PURPOSE } from '../../domain/value-objects/accessibility-constraints.vo';
import { ACCESSIBILITY_UNIT_OF_WORK, AccessibilityUnitOfWork } from '../ports/accessibility-unit-of-work.port';

/** Revocar el consentimiento borra el perfil; el registro de consentimiento se conserva con su fecha de revocacion. */
@Injectable()
export class RevokeAccessibilityConsentUseCase {
  constructor(@Inject(ACCESSIBILITY_UNIT_OF_WORK) private readonly uow: AccessibilityUnitOfWork) {}

  execute(userId: string): Promise<void> {
    return this.uow.runForUser(userId, async (scope) => {
      await scope.deleteProfile(userId);
      await scope.revokeActiveConsents(userId, ACCESSIBILITY_PURPOSE, new Date());
    });
  }
}
