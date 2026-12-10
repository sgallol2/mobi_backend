import { Injectable } from '@nestjs/common';
import { DataSource, EntityManager } from 'typeorm';
import {
  RoleChangeScope,
  RoleChangeTransaction,
} from '../../../application/ports/role-change-transaction.port';
import { Role } from '../../../domain/value-objects/role.vo';
import { User } from '../../../domain/entities/user.entity';
import { toUser } from './user.mapper';
import { UserProfileOrmEntity } from './user-profile.orm-entity';

/** Espacio de nombres del candado de transaccion de PostgreSQL para cambios de rol. */
const ROLE_CHANGE_LOCK_NAMESPACE = 1002;

class TypeOrmRoleChangeScope implements RoleChangeScope {
  constructor(private readonly m: EntityManager) {}

  async lockRoleChanges(): Promise<void> {
    await this.m.query('SELECT pg_advisory_xact_lock($1, $2)', [ROLE_CHANGE_LOCK_NAMESPACE, 1]);
  }

  async findById(userId: string): Promise<User | null> {
    const e = await this.m.findOneBy(UserProfileOrmEntity, { userId });
    return e ? toUser(e) : null;
  }

  async findByIdForUpdate(userId: string): Promise<User | null> {
    const e = await this.m.findOne(UserProfileOrmEntity, {
      where: { userId },
      lock: { mode: 'pessimistic_write' },
    });
    return e ? toUser(e) : null;
  }

  countAdmins(): Promise<number> {
    return this.m.count(UserProfileOrmEntity, { where: { role: Role.Admin } });
  }

  async save(user: User): Promise<User> {
    await this.m.update(
      UserProfileOrmEntity,
      { userId: user.userId },
      { role: user.role, roleUpdatedAt: user.roleUpdatedAt, roleUpdatedBy: user.roleUpdatedBy },
    );
    return toUser(await this.m.findOneByOrFail(UserProfileOrmEntity, { userId: user.userId }));
  }
}

@Injectable()
export class TypeOrmRoleChangeTransaction implements RoleChangeTransaction {
  constructor(private readonly dataSource: DataSource) {}

  run<T>(work: (scope: RoleChangeScope) => Promise<T>): Promise<T> {
    return this.dataSource.transaction((m) => work(new TypeOrmRoleChangeScope(m)));
  }
}
