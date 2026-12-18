import { ForbiddenError, UnprocessableError } from '../../../../shared/domain/domain-error';
import { LegalAcceptance } from '../../domain/entities/legal-acceptance.entity';
import { User } from '../../domain/entities/user.entity';
import { LegalDocument, LegalVersions } from '../../domain/value-objects/legal-document.vo';
import { Role } from '../../domain/value-objects/role.vo';
import { RegistrationScope, RegistrationTransaction } from '../ports/registration-transaction.port';
import { CompleteRegistrationUseCase } from './complete-registration.use-case';

const citizen = (registeredAt: Date | null = null): User => ({
  userId: 'u1',
  cognitoSub: 'sub-u1',
  role: Role.Citizen,
  language: 'es',
  roleUpdatedAt: null,
  roleUpdatedBy: null,
  registeredAt,
  createdAt: new Date('2026-01-01'),
});

const CURRENT: LegalVersions = { [LegalDocument.TermsOfService]: 2, [LegalDocument.PersonalDataPolicy]: 1 };
const versions = (terms: number, data: number): LegalVersions => ({
  [LegalDocument.TermsOfService]: terms,
  [LegalDocument.PersonalDataPolicy]: data,
});

/** Fake en memoria del puerto: la atomicidad real es del adaptador y la cubre el e2e. */
class InMemoryRegistration implements RegistrationTransaction {
  acceptances: LegalAcceptance[] = [];
  constructor(public user: User) {}
  run<T>(work: (scope: RegistrationScope) => Promise<T>): Promise<T> {
    const scope: RegistrationScope = {
      findByIdForUpdate: async (id) => (id === this.user.userId ? this.user : null),
      saveAcceptances: async (a) => void this.acceptances.push(...a),
      markRegistered: async (_id, at) => (this.user = { ...this.user, registeredAt: at }),
    };
    return work(scope);
  }
}

function setup(user: User) {
  const tx = new InMemoryRegistration(user);
  return { tx, useCase: new CompleteRegistrationUseCase(tx, CURRENT) };
}

describe('CompleteRegistrationUseCase', () => {
  it('con las versiones vigentes guarda ambas aceptaciones y marca el registro', async () => {
    const { tx, useCase } = setup(citizen());
    const result = await useCase.execute({ requester: citizen(), accepted: versions(2, 1) });
    expect(result.registeredAt).toBeInstanceOf(Date);
    expect(tx.acceptances.map((a) => [a.document, a.version])).toEqual([
      [LegalDocument.TermsOfService, 2],
      [LegalDocument.PersonalDataPolicy, 1],
    ]);
    expect(tx.acceptances.every((a) => a.acceptedAt === result.registeredAt)).toBe(true);
  });

  it.each([
    ['terminos viejos', versions(1, 1)],
    ['politica de datos distinta', versions(2, 9)],
  ])('rechaza versiones que no son las vigentes (%s) y no guarda nada', async (_label, accepted) => {
    const { tx, useCase } = setup(citizen());
    const err = await useCase.execute({ requester: citizen(), accepted }).catch((e) => e);
    expect(err).toBeInstanceOf(UnprocessableError);
    expect(err.details).toEqual({
      code: 'LEGAL_VERSION_MISMATCH',
      currentVersions: { termsOfService: 2, personalDataPolicy: 1 },
    });
    expect(tx.acceptances).toHaveLength(0);
    expect(tx.user.registeredAt).toBeNull();
  });

  it('es idempotente: si ya estaba registrada no crea nuevas aceptaciones', async () => {
    const at = new Date('2026-12-01');
    const { tx, useCase } = setup(citizen(at));
    const result = await useCase.execute({ requester: citizen(at), accepted: versions(2, 1) });
    expect(result.registeredAt).toBe(at);
    expect(tx.acceptances).toHaveLength(0);
  });

  it.each([Role.Reviewer, Role.Admin])('un %s no usa este registro', async (role) => {
    const { tx, useCase } = setup({ ...citizen(), role });
    await expect(
      useCase.execute({ requester: { ...citizen(), role }, accepted: versions(2, 1) }),
    ).rejects.toBeInstanceOf(ForbiddenError);
    expect(tx.acceptances).toHaveLength(0);
  });
});
