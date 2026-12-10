import { UnprocessableError } from '../../../../shared/domain/domain-error';

export interface Consent {
  readonly consentId: string;
  readonly userId: string;
  readonly purpose: string;
  readonly policyVersion: number;
  readonly grantedAt: Date;
  readonly revokedAt: Date | null;
}

export type NewConsent = Pick<Consent, 'userId' | 'purpose' | 'policyVersion'>;

export class ConsentRequiredError extends UnprocessableError {
  constructor(currentPolicyVersion: number) {
    super('Se requiere aceptar la politica vigente para crear el perfil de accesibilidad', {
      code: 'CONSENT_REQUIRED',
      currentPolicyVersion,
    });
  }
}

/**
 * Regla central: no puede existir perfil sin un consentimiento vigente.
 * - Si ya hay uno vigente, no se pide ni se duplica (devuelve null).
 * - Si no, la peticion debe traer la version de politica vigente; devuelve el consentimiento a crear.
 */
export function resolveConsent(input: {
  userId: string;
  purpose: string;
  activeConsent: Consent | null;
  acceptedPolicyVersion?: number;
  currentPolicyVersion: number;
}): NewConsent | null {
  if (input.activeConsent) return null;
  if (input.acceptedPolicyVersion !== input.currentPolicyVersion) {
    throw new ConsentRequiredError(input.currentPolicyVersion);
  }
  return { userId: input.userId, purpose: input.purpose, policyVersion: input.currentPolicyVersion };
}
