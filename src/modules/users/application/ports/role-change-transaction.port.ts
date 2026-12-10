import { User } from '../../domain/entities/user.entity';

/**
 * Operaciones disponibles dentro de la transaccion de cambio de rol. El caso de uso
 * dice QUE necesita; como se logra (bloqueos, SQL) es asunto del adaptador.
 */
export interface RoleChangeScope {
  /** Serializa los cambios de rol: dos cambios no se ejecutan a la vez. */
  lockRoleChanges(): Promise<void>;
  findById(userId: string): Promise<User | null>;
  /** Igual que findById, reservando la fila hasta el fin de la transaccion. */
  findByIdForUpdate(userId: string): Promise<User | null>;
  countAdmins(): Promise<number>;
  save(user: User): Promise<User>;
}

/** Puerto de salida: ejecuta el trabajo de forma atomica. */
export interface RoleChangeTransaction {
  run<T>(work: (scope: RoleChangeScope) => Promise<T>): Promise<T>;
}

export const ROLE_CHANGE_TRANSACTION = Symbol('ROLE_CHANGE_TRANSACTION');
