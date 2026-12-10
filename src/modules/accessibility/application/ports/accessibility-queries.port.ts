import { AccessibilityProfile } from '../../domain/entities/accessibility-profile.entity';
import { Consent } from '../../domain/entities/consent.entity';

/** Puerto de salida: consultas de solo lectura. */
export interface AccessibilityQueries {
  findProfile(userId: string): Promise<AccessibilityProfile | null>;
  /** Mas reciente primero. */
  listConsents(userId: string): Promise<Consent[]>;
}

export const ACCESSIBILITY_QUERIES = Symbol('ACCESSIBILITY_QUERIES');
