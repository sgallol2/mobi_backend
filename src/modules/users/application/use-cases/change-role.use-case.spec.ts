import { ConflictError, ForbiddenError, NotFoundError } from '../../../../shared/domain/domain-error';
import { Role } from '../../domain/value-objects/role.vo';
import { User } from '../../domain/entities/user.entity';
import { ChangeRoleUseCase } from './change-role.use-case';
import { RoleChangeScope, RoleChangeTransaction } from '../ports/role-change-transaction.port';

const user = (id: string, role: Role): User => ({
  userId: id,
  cognitoSub: `sub-${id}`,
  role,
  language: 'es',
  roleUpdatedAt: null,
  roleUpdatedBy: null,
  registeredAt: null,
  createdAt: new Date('2026-01-01'),
});

/** Fake en memoria del puerto: la atomicidad real es del adaptador y la cubre el e2e. */
class InMemoryRoleChange implements RoleChangeTransaction {
  events: string[] = [];
  constructor(readonly users: Map<string, User>) {}
  run<T>(work: (scope: RoleChangeScope) => Promise<T>): Promise<T> {
    const scope: RoleChangeScope = {
      lockRoleChanges: async () => void this.events.push('lock'),
      findById: async (id) => this.users.get(id) ?? null,
      findByIdForUpdate: async (id) => this.users.get(id) ?? null,
      countAdmins: async () => [...this.users.values()].filter((u) => u.role === Role.Admin).length,
      save: async (u) => {
        this.events.push('save');
        this.users.set(u.userId, u);
        return u;
      },
    };
    return work(scope);
  }
}

function setup(...users: User[]) {
  const tx = new InMemoryRoleChange(new Map(users.map((u) => [u.userId, u])));
  return { tx, useCase: new ChangeRoleUseCase(tx) };
}

describe('ChangeRoleUseCase', () => {
  it('toma primero el candado que serializa los cambios de rol', async () => {
    const { tx, useCase } = setup(user('a', Role.Admin), user('c', Role.Citizen));
    await useCase.execute({ actorId: 'a', targetUserId: 'c', newRole: Role.Reviewer });
    expect(tx.events).toEqual(['lock', 'save']);
  });

  it('un admin cambia el rol y queda rastro de quien y cuando', async () => {
    const { useCase } = setup(user('a', Role.Admin), user('c', Role.Citizen));
    const result = await useCase.execute({ actorId: 'a', targetUserId: 'c', newRole: Role.Reviewer });
    expect(result.role).toBe(Role.Reviewer);
    expect(result.roleUpdatedBy).toBe('a');
    expect(result.roleUpdatedAt).toBeInstanceOf(Date);
  });

  it.each([Role.Citizen, Role.Reviewer])('un %s no puede cambiar roles', async (role) => {
    const { tx, useCase } = setup(user('x', role), user('c', Role.Citizen));
    await expect(useCase.execute({ actorId: 'x', targetUserId: 'c', newRole: Role.Admin })).rejects.toBeInstanceOf(
      ForbiddenError,
    );
    expect(tx.events).not.toContain('save');
  });

  it('si el actor ya no existe, se rechaza', async () => {
    const { useCase } = setup(user('c', Role.Citizen));
    await expect(
      useCase.execute({ actorId: 'fantasma', targetUserId: 'c', newRole: Role.Admin }),
    ).rejects.toBeInstanceOf(ForbiddenError);
  });

  it('usuario inexistente -> NotFoundError', async () => {
    const { useCase } = setup(user('a', Role.Admin));
    await expect(useCase.execute({ actorId: 'a', targetUserId: 'nadie', newRole: Role.Citizen })).rejects.toBeInstanceOf(
      NotFoundError,
    );
  });

  it('mismo rol: no guarda ni altera el rastro', async () => {
    const { tx, useCase } = setup(user('a', Role.Admin), user('c', Role.Citizen));
    const result = await useCase.execute({ actorId: 'a', targetUserId: 'c', newRole: Role.Citizen });
    expect(result.roleUpdatedBy).toBeNull();
    expect(tx.events).not.toContain('save');
  });

  it('no se puede quitar el rol al ultimo admin (ni a uno mismo)', async () => {
    const { tx, useCase } = setup(user('a', Role.Admin));
    await expect(useCase.execute({ actorId: 'a', targetUserId: 'a', newRole: Role.Citizen })).rejects.toBeInstanceOf(
      ConflictError,
    );
    expect(tx.users.get('a')!.role).toBe(Role.Admin);
  });

  it('con dos admins se puede degradar a uno, pero no al que queda', async () => {
    const { useCase } = setup(user('a', Role.Admin), user('b', Role.Admin));
    await useCase.execute({ actorId: 'a', targetUserId: 'b', newRole: Role.Citizen });
    await expect(useCase.execute({ actorId: 'a', targetUserId: 'a', newRole: Role.Citizen })).rejects.toBeInstanceOf(
      ConflictError,
    );
  });
});
