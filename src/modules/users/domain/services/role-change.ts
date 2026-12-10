import { ConflictError, ForbiddenError, NotFoundError } from '../../../../shared/domain/domain-error';
import { Role } from '../value-objects/role.vo';
import { User } from '../entities/user.entity';

export interface RoleChangeInput {
  actor: User | null;
  target: User | null;
  newRole: Role;
  /** Cantidad de administradores en el momento de la decision. */
  adminCount: number;
  now: Date;
}

/**
 * Regla de negocio del cambio de rol (pura, sin I/O):
 * solo un admin cambia roles, nunca se queda el sistema sin administradores,
 * y queda rastro de quien lo cambio y cuando.
 */
export function applyRoleChange(input: RoleChangeInput): { user: User; changed: boolean } {
  const { actor, target, newRole, adminCount, now } = input;

  if (!actor || actor.role !== Role.Admin) throw new ForbiddenError('Forbidden');
  if (!target) throw new NotFoundError('Usuario no encontrado');
  if (target.role === newRole) return { user: target, changed: false };

  if (target.role === Role.Admin && newRole !== Role.Admin && adminCount <= 1) {
    throw new ConflictError('No se puede quitar el rol al ultimo administrador');
  }

  return {
    user: { ...target, role: newRole, roleUpdatedAt: now, roleUpdatedBy: actor.userId },
    changed: true,
  };
}
