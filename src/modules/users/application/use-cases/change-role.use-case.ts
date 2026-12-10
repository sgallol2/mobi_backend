import { Inject, Injectable } from '@nestjs/common';
import { User } from '../../domain/entities/user.entity';
import { applyRoleChange } from '../../domain/services/role-change';
import { Role } from '../../domain/value-objects/role.vo';
import { ROLE_CHANGE_TRANSACTION, RoleChangeTransaction } from '../ports/role-change-transaction.port';

@Injectable()
export class ChangeRoleUseCase {
  constructor(@Inject(ROLE_CHANGE_TRANSACTION) private readonly transaction: RoleChangeTransaction) {}

  execute(input: { actorId: string; targetUserId: string; newRole: Role }): Promise<User> {
    return this.transaction.run(async (scope) => {
      await scope.lockRoleChanges();

      // El guard ya valido al actor, pero pudo perder el rol antes de entrar aqui: se relee dentro del candado.
      const actor = await scope.findById(input.actorId);
      const target = await scope.findByIdForUpdate(input.targetUserId);
      const adminCount = await scope.countAdmins();

      const { user, changed } = applyRoleChange({
        actor,
        target,
        newRole: input.newRole,
        adminCount,
        now: new Date(),
      });
      return changed ? scope.save(user) : user;
    });
  }
}
