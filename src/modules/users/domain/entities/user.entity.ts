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
  readonly createdAt: Date;
}
