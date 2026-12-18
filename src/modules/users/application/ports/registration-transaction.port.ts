import { LegalAcceptance } from '../../domain/entities/legal-acceptance.entity';
import { User } from '../../domain/entities/user.entity';

/** Operaciones disponibles dentro de la transaccion de registro de una persona. */
export interface RegistrationScope {
  /** Lee al usuario reservando su fila: dos registros simultaneos de la misma persona se serializan. */
  findByIdForUpdate(userId: string): Promise<User | null>;
  saveAcceptances(acceptances: LegalAcceptance[]): Promise<void>;
  markRegistered(userId: string, at: Date): Promise<User>;
}

/** Puerto de salida: ejecuta el registro de forma atomica (aceptaciones y marca, o nada). */
export interface RegistrationTransaction {
  run<T>(work: (scope: RegistrationScope) => Promise<T>): Promise<T>;
}

export const REGISTRATION_TRANSACTION = Symbol('REGISTRATION_TRANSACTION');
