import { User } from '../../domain/entities/user.entity';

/** Puerto de salida: persistencia de usuarios. */
export interface UserRepository {
  /**
   * Devuelve el usuario con ese sub, creandolo (rol citizen) si no existe.
   * Debe ser seguro ante llamadas simultaneas con el mismo sub.
   */
  findOrCreateBySub(cognitoSub: string): Promise<User>;

  updateLanguage(userId: string, language: string): Promise<User>;
}

export const USER_REPOSITORY = Symbol('USER_REPOSITORY');
