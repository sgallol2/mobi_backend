import { ForbiddenError, UnprocessableError } from '../../../../shared/domain/domain-error';
import { Role } from '../../../users/domain/value-objects/role.vo';
import { AccessibilityProfile } from '../../domain/entities/accessibility-profile.entity';
import { Consent, ConsentRequiredError, NewConsent } from '../../domain/entities/consent.entity';
import { AccessibilityScope, AccessibilityUnitOfWork } from '../ports/accessibility-unit-of-work.port';
import { PutAccessibilityProfileUseCase } from './put-accessibility-profile.use-case';
import { RevokeAccessibilityConsentUseCase } from './revoke-accessibility-consent.use-case';

/** Fake en memoria del puerto: la atomicidad y el bloqueo por usuario son del adaptador (e2e). */
class InMemoryUow implements AccessibilityUnitOfWork {
  consents: Consent[] = [];
  profiles = new Map<string, AccessibilityProfile>();
  lockedFor: string[] = [];

  runForUser<T>(userId: string, work: (scope: AccessibilityScope) => Promise<T>): Promise<T> {
    this.lockedFor.push(userId);
    const scope: AccessibilityScope = {
      findActiveConsent: async (uid, purpose) =>
        this.consents.find((c) => c.userId === uid && c.purpose === purpose && c.revokedAt === null) ?? null,
      saveConsent: async (n: NewConsent) => {
        const c: Consent = { ...n, consentId: `c${this.consents.length + 1}`, grantedAt: new Date(), revokedAt: null };
        this.consents.push(c);
        return c;
      },
      saveProfile: async (p) => {
        this.profiles.set(p.userId, p);
        return p;
      },
      deleteProfile: async (uid) => void this.profiles.delete(uid),
      revokeActiveConsents: async (uid, purpose, at) => {
        this.consents = this.consents.map((c) =>
          c.userId === uid && c.purpose === purpose && c.revokedAt === null ? { ...c, revokedAt: at } : c,
        );
      },
    };
    return work(scope);
  }
}

const citizen = { userId: 'u1', role: Role.Citizen };
const wheelchair = { mobilityMode: 'wheelchair', stepFreeRequired: true, maxSlopePct: 6, maxWalkM: 300 };

describe('PutAccessibilityProfileUseCase', () => {
  let uow: InMemoryUow;
  let put: PutAccessibilityProfileUseCase;
  beforeEach(() => {
    uow = new InMemoryUow();
    put = new PutAccessibilityProfileUseCase(uow, 1);
  });

  it('sin consentimiento vigente y sin aceptar la politica: error y no se guarda nada', async () => {
    const err = await put.execute({ requester: citizen, profile: wheelchair }).catch((e) => e);
    expect(err).toBeInstanceOf(ConsentRequiredError);
    expect(err).toBeInstanceOf(UnprocessableError);
    expect(err.details).toEqual({ code: 'CONSENT_REQUIRED', currentPolicyVersion: 1 });
    expect(uow.consents).toHaveLength(0);
    expect(uow.profiles.size).toBe(0);
  });

  it('aceptar una version distinta de la vigente tampoco sirve', async () => {
    await expect(
      put.execute({ requester: citizen, acceptedPolicyVersion: 99, profile: wheelchair }),
    ).rejects.toBeInstanceOf(ConsentRequiredError);
    expect(uow.consents).toHaveLength(0);
  });

  it('aceptando la politica vigente crea consentimiento y perfil juntos', async () => {
    const profile = await put.execute({ requester: citizen, acceptedPolicyVersion: 1, profile: wheelchair });
    expect(profile).toMatchObject({ userId: 'u1', mobilityMode: 'wheelchair', stepFreeRequired: true });
    expect(uow.consents).toEqual([
      expect.objectContaining({ userId: 'u1', purpose: 'accessibility_profile', policyVersion: 1, revokedAt: null }),
    ]);
    expect(uow.lockedFor).toEqual(['u1']);
  });

  it('con consentimiento vigente actualiza sin pedir la politica ni duplicar el consentimiento', async () => {
    await put.execute({ requester: citizen, acceptedPolicyVersion: 1, profile: wheelchair });
    const updated = await put.execute({ requester: citizen, profile: { mobilityMode: 'walking' } });
    expect(updated).toMatchObject({ mobilityMode: 'walking', stepFreeRequired: false, maxSlopePct: null, transferTimeFactor: 1 });
    expect(uow.consents).toHaveLength(1);
  });

  it.each([Role.Reviewer, Role.Admin])('el rol %s no puede tener perfil', async (role) => {
    await expect(
      put.execute({ requester: { userId: 'u2', role }, acceptedPolicyVersion: 1, profile: wheelchair }),
    ).rejects.toBeInstanceOf(ForbiddenError);
    expect(uow.consents).toHaveLength(0);
    expect(uow.lockedFor).toHaveLength(0);
  });
});

describe('RevokeAccessibilityConsentUseCase', () => {
  it('borra el perfil, conserva el consentimiento con revoked_at y obliga a consentir de nuevo', async () => {
    const uow = new InMemoryUow();
    const put = new PutAccessibilityProfileUseCase(uow, 1);
    const revoke = new RevokeAccessibilityConsentUseCase(uow);

    await put.execute({ requester: citizen, acceptedPolicyVersion: 1, profile: wheelchair });
    await revoke.execute('u1');

    expect(uow.profiles.size).toBe(0);
    expect(uow.consents).toHaveLength(1);
    expect(uow.consents[0].revokedAt).toBeInstanceOf(Date);

    await expect(put.execute({ requester: citizen, profile: wheelchair })).rejects.toBeInstanceOf(ConsentRequiredError);
    await put.execute({ requester: citizen, acceptedPolicyVersion: 1, profile: wheelchair });
    expect(uow.consents).toHaveLength(2); // historial conservado
  });

  it('es idempotente: revocar sin nada que revocar no falla', async () => {
    await expect(new RevokeAccessibilityConsentUseCase(new InMemoryUow()).execute('u1')).resolves.toBeUndefined();
  });
});
