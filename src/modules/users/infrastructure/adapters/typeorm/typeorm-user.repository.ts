import { Injectable } from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { Repository } from 'typeorm';
import { UserRepository } from '../../../application/ports/user.repository';
import { User } from '../../../domain/entities/user.entity';
import { toUser } from './user.mapper';
import { UserProfileOrmEntity } from './user-profile.orm-entity';

@Injectable()
export class TypeOrmUserRepository implements UserRepository {
  constructor(@InjectRepository(UserProfileOrmEntity) private readonly repo: Repository<UserProfileOrmEntity>) {}

  /** INSERT ... ON CONFLICT DO NOTHING: seguro ante peticiones simultaneas del mismo sub. */
  async findOrCreateBySub(cognitoSub: string): Promise<User> {
    const existing = await this.repo.findOneBy({ cognitoSub });
    if (existing) return toUser(existing);
    await this.repo
      .createQueryBuilder()
      .insert()
      .into(UserProfileOrmEntity)
      .values({ cognitoSub })
      .orIgnore()
      .execute();
    return toUser(await this.repo.findOneByOrFail({ cognitoSub }));
  }

  async updateLanguage(userId: string, language: string): Promise<User> {
    await this.repo.update({ userId }, { language });
    return toUser(await this.repo.findOneByOrFail({ userId }));
  }
}
