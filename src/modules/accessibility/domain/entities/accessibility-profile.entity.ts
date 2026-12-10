import { ForbiddenError } from '../../../../shared/domain/domain-error';
import { Role } from '../../../users/domain/value-objects/role.vo';

export interface AccessibilityProfile {
  readonly userId: string;
  readonly mobilityMode: string;
  readonly stepFreeRequired: boolean;
  readonly maxSlopePct: number | null;
  readonly maxWalkM: number | null;
  readonly transferTimeFactor: number;
  readonly audioGuidance: boolean;
  readonly highContrast: boolean;
  /** null hasta que se persiste. */
  readonly updatedAt: Date | null;
}

/** Lo que la persona declara. Los opcionales omitidos toman su valor por defecto (PUT = reemplazo completo). */
export interface ProfileInput {
  mobilityMode: string;
  stepFreeRequired?: boolean;
  maxSlopePct?: number | null;
  maxWalkM?: number | null;
  transferTimeFactor?: number;
  audioGuidance?: boolean;
  highContrast?: boolean;
}

export function buildProfile(userId: string, input: ProfileInput): AccessibilityProfile {
  return {
    userId,
    mobilityMode: input.mobilityMode,
    stepFreeRequired: input.stepFreeRequired ?? false,
    maxSlopePct: input.maxSlopePct ?? null,
    maxWalkM: input.maxWalkM ?? null,
    transferTimeFactor: input.transferTimeFactor ?? 1,
    audioGuidance: input.audioGuidance ?? false,
    highContrast: input.highContrast ?? false,
    updatedAt: null,
  };
}

/** Solo el rol citizen declara necesidades de accesibilidad (reviewer y admin no tienen perfil). */
export function assertCanDeclareAccessibility(role: Role): void {
  if (role !== Role.Citizen) {
    throw new ForbiddenError('Solo el rol citizen puede declarar un perfil de accesibilidad');
  }
}
