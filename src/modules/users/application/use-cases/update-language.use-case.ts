import { Inject, Injectable } from '@nestjs/common';
import { User } from '../../domain/entities/user.entity';
import { USER_REPOSITORY, UserRepository } from '../ports/user.repository';

@Injectable()
export class UpdateLanguageUseCase {
  constructor(@Inject(USER_REPOSITORY) private readonly users: UserRepository) {}

  execute(user: User, language: string): Promise<User> {
    return this.users.updateLanguage(user.userId, language);
  }
}
