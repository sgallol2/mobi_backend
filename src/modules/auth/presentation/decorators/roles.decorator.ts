import { SetMetadata } from '@nestjs/common';
import { Role } from '../../../users/domain/value-objects/role.vo';

export const ROLES_KEY = 'roles';
/** Restringe la ruta a los roles indicados. Sin este decorador basta con estar autenticado. */
export const Roles = (...roles: Role[]) => SetMetadata(ROLES_KEY, roles);
