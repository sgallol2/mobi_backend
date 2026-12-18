import { Role } from '../value-objects/role.vo';

/** Perfil de aplicacion de una persona (la identidad y credenciales viven en Cognito). */
export interface User {
  readonly userId: string;
  /** Identificador estable e inmutable en Cognito. */
  readonly cognitoSub: string;
  readonly role: Role;
  readonly language: string;
  readonly roleUpdatedAt: Date | null;
  /** user_id interno de quien cambio el rol; null si lo asigno el script de arranque. */
  readonly roleUpdatedBy: string | null;
  /** Cuando acepto terminos y politica de datos; null = registro incompleto. */
  readonly registeredAt: Date | null;
  readonly createdAt: Date;
}

/**
 * Una persona ciudadana sin registro completo solo puede consultar su perfil y registrarse.
 * El personal (reviewer, admin) no pasa por este registro: sus cuentas las crea el equipo.
 */
export function needsRegistration(user: User): boolean {
  return user.role === Role.Citizen && user.registeredAt === null;
}
