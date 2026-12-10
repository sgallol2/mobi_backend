import { AccessibilityProfile } from '../../domain/entities/accessibility-profile.entity';
import { Consent, NewConsent } from '../../domain/entities/consent.entity';

/** Operaciones disponibles dentro de la transaccion de un usuario. */
export interface AccessibilityScope {
  findActiveConsent(userId: string, purpose: string): Promise<Consent | null>;
  saveConsent(consent: NewConsent): Promise<Consent>;
  /** Crea o reemplaza el perfil de esa persona. */
  saveProfile(profile: AccessibilityProfile): Promise<AccessibilityProfile>;
  deleteProfile(userId: string): Promise<void>;
  revokeActiveConsents(userId: string, purpose: string, at: Date): Promise<void>;
}

/**
 * Puerto de salida: ejecuta el trabajo de forma atomica y serializada POR USUARIO
 * (dos operaciones de consentimiento de la misma persona no se mezclan).
 */
export interface AccessibilityUnitOfWork {
  runForUser<T>(userId: string, work: (scope: AccessibilityScope) => Promise<T>): Promise<T>;
}

export const ACCESSIBILITY_UNIT_OF_WORK = Symbol('ACCESSIBILITY_UNIT_OF_WORK');
