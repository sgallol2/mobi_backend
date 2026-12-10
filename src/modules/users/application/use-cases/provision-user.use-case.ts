import { Inject, Injectable } from '@nestjs/common';
import { User } from '../../domain/entities/user.entity';
import { USER_REPOSITORY, UserRepository } from '../ports/user.repository';

/** Aprovisionamiento perezoso: la primera peticion autenticada crea el perfil. */
@Injectable()
export class ProvisionUserUseCase {
  constructor(@Inject(USER_REPOSITORY) private readonly users: UserRepository) {}

  execute(cognitoSub: string): Promise<User> {
    return this.users.findOrCreateBySub(cognitoSub);
  }
}
