import { Injectable } from '@nestjs/common';
import { DataSource, EntityManager } from 'typeorm';
import { RegistrationScope, RegistrationTransaction } from '../../../application/ports/registration-transaction.port';
import { LegalAcceptance } from '../../../domain/entities/legal-acceptance.entity';
import { User } from '../../../domain/entities/user.entity';
import { LegalAcceptanceOrmEntity } from './legal-acceptance.orm-entity';
import { toUser } from './user.mapper';
import { UserProfileOrmEntity } from './user-profile.orm-entity';

class TypeOrmRegistrationScope implements RegistrationScope {
  constructor(private readonly m: EntityManager) {}

  async findByIdForUpdate(userId: string): Promise<User | null> {
    const e = await this.m.findOne(UserProfileOrmEntity, {
      where: { userId },
      lock: { mode: 'pessimistic_write' },
    });
    return e ? toUser(e) : null;
  }

  async saveAcceptances(acceptances: LegalAcceptance[]): Promise<void> {
    await this.m.insert(LegalAcceptanceOrmEntity, acceptances);
  }

  async markRegistered(userId: string, at: Date): Promise<User> {
    await this.m.update(UserProfileOrmEntity, { userId }, { registeredAt: at });
    return toUser(await this.m.findOneByOrFail(UserProfileOrmEntity, { userId }));
  }
}

@Injectable()
export class TypeOrmRegistrationTransaction implements RegistrationTransaction {
  constructor(private readonly dataSource: DataSource) {}

  run<T>(work: (scope: RegistrationScope) => Promise<T>): Promise<T> {
    return this.dataSource.transaction((m) => work(new TypeOrmRegistrationScope(m)));
  }
}
