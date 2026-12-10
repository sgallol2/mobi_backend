import { AccessibilityProfile } from '../../../domain/entities/accessibility-profile.entity';
import { Consent } from '../../../domain/entities/consent.entity';
import { AccessibilityProfileOrmEntity } from './accessibility-profile.orm-entity';
import { ConsentRecordOrmEntity } from './consent-record.orm-entity';

export function toProfile(e: AccessibilityProfileOrmEntity): AccessibilityProfile {
  return {
    userId: e.userId,
    mobilityMode: e.mobilityMode,
    stepFreeRequired: e.stepFreeRequired,
    maxSlopePct: e.maxSlopePct,
    maxWalkM: e.maxWalkM,
    transferTimeFactor: e.transferTimeFactor,
    audioGuidance: e.audioGuidance,
    highContrast: e.highContrast,
    updatedAt: e.updatedAt,
  };
}

export function toConsent(e: ConsentRecordOrmEntity): Consent {
  return {
    consentId: e.consentId,
    userId: e.userId,
    purpose: e.purpose,
    policyVersion: e.policyVersion,
    grantedAt: e.grantedAt,
    revokedAt: e.revokedAt,
  };
}
