import { Inject, Injectable } from '@nestjs/common';
import { Role } from '../../../users/domain/value-objects/role.vo';
import {
  AccessibilityProfile,
  ProfileInput,
  assertCanDeclareAccessibility,
  buildProfile,
} from '../../domain/entities/accessibility-profile.entity';
import { resolveConsent } from '../../domain/entities/consent.entity';
import { ACCESSIBILITY_PURPOSE } from '../../domain/value-objects/accessibility-constraints.vo';
import { ACCESSIBILITY_UNIT_OF_WORK, AccessibilityUnitOfWork } from '../ports/accessibility-unit-of-work.port';
import { ACCESSIBILITY_POLICY_VERSION } from '../policy-version.token';

/**
 * Crea o reemplaza el perfil. Si no hay consentimiento vigente, la peticion debe traer la
 * version de politica aceptada y el consentimiento se crea en la MISMA transaccion.
 */
@Injectable()
export class PutAccessibilityProfileUseCase {
  constructor(
    @Inject(ACCESSIBILITY_UNIT_OF_WORK) private readonly uow: AccessibilityUnitOfWork,
    @Inject(ACCESSIBILITY_POLICY_VERSION) private readonly currentPolicyVersion: number,
  ) {}

  async execute(input: {
    requester: { userId: string; role: Role };
    acceptedPolicyVersion?: number;
    profile: ProfileInput;
  }): Promise<AccessibilityProfile> {
    const { userId, role } = input.requester;
    assertCanDeclareAccessibility(role);

    return this.uow.runForUser(userId, async (scope) => {
      const newConsent = resolveConsent({
        userId,
        purpose: ACCESSIBILITY_PURPOSE,
        activeConsent: await scope.findActiveConsent(userId, ACCESSIBILITY_PURPOSE),
        acceptedPolicyVersion: input.acceptedPolicyVersion,
        currentPolicyVersion: this.currentPolicyVersion,
      });
      if (newConsent) await scope.saveConsent(newConsent);
      return scope.saveProfile(buildProfile(userId, input.profile));
    });
  }
}
